import io
from decimal import Decimal

from django.test import override_settings
from rest_framework.test import APIClient

from academics import services as acad
from growth.models import Certification, Internship, Skill, StudentProject, StudentSkill

from .base import BaseAPITest, assessments, enroll, make_student, past
from .helpers2 import result


def text_of(resp):
    from pypdf import PdfReader
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(resp.content)).pages)


class ReportTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.s = make_student(self.w, 1)
        self.other = make_student(self.w, 2)
        self.ece = make_student(self.w, 3, batch=self.w.batch_ece)
        for sub, (i, e) in {self.w.s1: (25, 60), self.w.s2: (20, 45)}.items():
            enroll(self.s, sub)
            ai, ae = assessments(self.w, sub)
            for ass, m in ((ai, i), (ae, e)):
                acad.bulk_enter_results(self.w.faculty.user, ass, [{"student": self.s.id, "marks_obtained": Decimal(m), "is_absent": False}])
        self.c = self.as_user(self.s.user)

    def test_transcript_pdf_contains_real_data(self):
        r = self.c.get("/api/v1/reports/me/transcript/")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertIn("transcript_EN0001.pdf", r["Content-Disposition"])
        self.assertEqual(r["Cache-Control"], "no-store")
        t = text_of(r)
        for expected in ("EN0001", "MA101", "PH101", "SGPA 8.14", "CGPA 8.14", "Semester 1", "A+", "Computer Science"):
            self.assertIn(expected, t)
        self.assertNotIn("EN0002", t)

    def test_transcript_with_no_results_still_renders(self):
        t = text_of(self.as_user(self.other.user).get("/api/v1/reports/me/transcript/"))
        self.assertIn("No published semester results yet", t)

    def test_resume_pdf_lists_growth_data_and_verification(self):
        StudentSkill.objects.create(student=self.s, skill=Skill.objects.create(name="Python"), level=3)
        StudentProject.objects.create(student=self.s, title="Chat <b>App</b> & API", tech_stack="Django", repo_url="https://example.com/r")
        Internship.objects.create(student=self.s, company_name="Acme", role="Intern", start_date=past(100), end_date=past(40), verification_status="VERIFIED")
        Certification.objects.create(student=self.s, title="AWS CCP", issuer="Amazon", issued_on=past(20), verification_status="PENDING")
        r = self.c.get("/api/v1/reports/me/resume/")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))
        t = text_of(r)
        for expected in ("Python (Advanced)", "Chat <b>App</b> & API", "Intern, Acme", "[Verified]", "AWS CCP", "[Pending verification]", "growth score", "s1@example.com"):
            self.assertIn(expected, t)

    def test_isolation_and_rbac(self):
        self.assertEqual(self.c.get(f"/api/v1/reports/students/{self.other.id}/transcript/").status_code, 403)
        self.assertEqual(self.faculty_c.get("/api/v1/reports/me/transcript/").status_code, 403)
        self.assertEqual(self.faculty_c.get(f"/api/v1/reports/students/{self.s.id}/transcript/").status_code, 200)
        self.assertEqual(self.faculty_c.get(f"/api/v1/reports/students/{self.ece.id}/resume/").status_code, 404)  # unassigned batch
        self.assertEqual(self.as_user(self.w.faculty2.user).get(f"/api/v1/reports/students/{self.s.id}/resume/").status_code, 404)
        self.assertEqual(self.admin_c.get(f"/api/v1/reports/students/{self.ece.id}/resume/").status_code, 200)
        self.assertEqual(APIClient().get("/api/v1/reports/me/resume/").status_code, 401)

    def test_exports_are_audited(self):
        self.c.get("/api/v1/reports/me/transcript/")
        self.assertEqual(self.admin_c.get("/api/v1/audit/logs/?action=REPORT_TRANSCRIPT").data["count"], 1)

    def test_missing_grading_rule_is_a_clean_error(self):
        from academics.models import GradingRule
        GradingRule.objects.all().update(is_active=False)
        self.assertEqual(self.c.get("/api/v1/reports/me/transcript/").status_code, 400)

    @override_settings(REPORTS_COMPRESS=False)
    def test_uncompressed_mode(self):
        self.assertTrue(self.c.get("/api/v1/reports/me/resume/").content.startswith(b"%PDF"))
