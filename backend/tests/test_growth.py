from datetime import date, timedelta

from django.test import override_settings
from django.utils import timezone

from growth import services
from growth.models import Certification, Internship, Skill, StudentSkill

from .base import BaseAPITest, make_student
from .helpers2 import add_growth, result


class GrowthScoreTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.s = make_student(self.w, 1)

    def comp(self, data, key):
        return next(c for c in data["components"] if c["key"] == key)

    def test_empty_profile_scores_zero(self):
        d = services.growth_score(self.s)
        self.assertEqual(d["score"], 0.0)
        self.assertEqual(d["band"], "Getting started")
        self.assertTrue(d["next_steps"])

    def test_weighted_score_matches_hand_calculation(self):
        result(self.s, self.w.sem1, 7.0, 7.0)
        result(self.s, self.w.sem2, 8.0, 7.5)
        add_growth(self.s)  # skills 9pts/12, 3 projects, internships 1.5/2, certs 3/3
        d = services.growth_score(self.s)
        self.assertEqual(self.comp(d, "cgpa_trend")["score"], 75.0)  # 0.7*75 + 0.3*75
        self.assertEqual(self.comp(d, "skills")["score"], 75.0)
        self.assertEqual(self.comp(d, "projects")["score"], 100.0)
        self.assertEqual(self.comp(d, "internships")["score"], 75.0)
        self.assertEqual(self.comp(d, "certifications")["score"], 100.0)
        self.assertEqual(d["score"], 82.5)
        self.assertEqual(d["band"], "Excellent")

    def test_pending_counts_half_and_rejected_counts_zero(self):
        add_growth(self.s, skills=(), projects=0, internships=(), certs=("VERIFIED", "PENDING", "REJECTED"))
        self.assertEqual(self.comp(services.growth_score(self.s), "certifications")["detail"]["credited"], 1.5)

    def test_improving_trend_beats_declining_trend(self):
        result(self.s, self.w.sem1, 6.0, 6.0)
        result(self.s, self.w.sem2, 8.0, 7.0)
        up = self.comp(services.growth_score(self.s), "cgpa_trend")["score"]
        other = make_student(self.w, 2)
        result(other, self.w.sem1, 8.0, 8.0)
        result(other, self.w.sem2, 6.0, 7.0)
        down = self.comp(services.growth_score(other), "cgpa_trend")["score"]
        self.assertGreater(up, down)

    def test_weights_are_configurable(self):
        add_growth(self.s)
        with override_settings(GROWTH_SCORE_WEIGHTS={"cgpa_trend": 0, "skills": 1, "projects": 0, "internships": 0, "certifications": 0}):
            self.assertEqual(services.growth_score(self.s)["score"], 75.0)

    def test_score_is_bounded(self):
        add_growth(self.s, skills=(4,) * 10, projects=20, internships=("VERIFIED",) * 9, certs=("VERIFIED",) * 9)
        result(self.s, self.w.sem1, 10, 10)
        self.assertLessEqual(services.growth_score(self.s)["score"], 100.0)


class GrowthApiTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.a, self.b = make_student(self.w, 1), make_student(self.w, 2)
        self.ece = make_student(self.w, 3, batch=self.w.batch_ece)
        self.py = Skill.objects.create(name="Python")
        self.ca, self.cb = self.as_user(self.a.user), self.as_user(self.b.user)

    def cert(self, **kw):
        d = {"title": "AWS CCP", "issuer": "Amazon", "issued_on": str(date.today() - timedelta(days=10))}
        d.update(kw)
        return d

    def test_student_skill_crud_and_isolation(self):
        r = self.ca.post("/api/v1/growth/my-skills/", {"skill": self.py.id, "level": 3}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(self.ca.post("/api/v1/growth/my-skills/", {"skill": self.py.id, "level": 2}, format="json").status_code, 400)
        self.assertEqual(self.ca.patch(f"/api/v1/growth/my-skills/{r.data['id']}/", {"level": 4}, format="json").data["level"], 4)
        self.assertEqual(self.ca.post("/api/v1/growth/my-skills/", {"skill": self.py.id, "level": 9}, format="json").status_code, 400)
        self.assertEqual(self.cb.get("/api/v1/growth/my-skills/").data["count"], 0)
        self.assertEqual(self.cb.patch(f"/api/v1/growth/my-skills/{r.data['id']}/", {"level": 1}, format="json").status_code, 404)
        self.assertEqual(self.ca.delete(f"/api/v1/growth/my-skills/{r.data['id']}/").status_code, 204)

    def test_only_staff_manage_skill_catalog(self):
        self.assertEqual(self.ca.post("/api/v1/growth/skills/", {"name": "Go"}, format="json").status_code, 403)
        self.assertEqual(self.faculty_c.post("/api/v1/growth/skills/", {"name": "Go"}, format="json").status_code, 201)
        self.assertEqual(self.faculty_c.post("/api/v1/growth/skills/", {"name": "go"}, format="json").status_code, 400)
        self.assertEqual(self.ca.get("/api/v1/growth/skills/").status_code, 200)

    def test_project_internship_certification_validation(self):
        self.assertEqual(self.ca.post("/api/v1/growth/projects/", {"title": "X", "started_on": "2025-02-01", "completed_on": "2025-01-01"}, format="json").status_code, 400)
        self.assertEqual(self.ca.post("/api/v1/growth/internships/", {"company_name": "A", "role": "B", "start_date": "2025-02-01", "end_date": "2025-01-01"}, format="json").status_code, 400)
        self.assertEqual(self.ca.post("/api/v1/growth/certifications/", self.cert(expires_on="2001-01-01"), format="json").status_code, 400)
        self.assertEqual(self.ca.post("/api/v1/growth/certifications/", self.cert(credential_url="not a url"), format="json").status_code, 400)
        self.assertEqual(self.ca.post("/api/v1/growth/certifications/", self.cert(verification_status="VERIFIED"), format="json").data["verification_status"], "PENDING")  # cannot self-verify

    def test_verification_flow_and_reset_on_edit(self):
        cid = self.ca.post("/api/v1/growth/certifications/", self.cert(), format="json").data["id"]
        self.assertEqual(self.ca.post(f"/api/v1/growth/certifications/{cid}/verify/", {"decision": "VERIFY"}, format="json").status_code, 403)
        self.assertEqual(self.as_user(self.w.faculty2.user).post(f"/api/v1/growth/certifications/{cid}/verify/", {"decision": "VERIFY"}, format="json").status_code, 404)
        q = self.faculty_c.get("/api/v1/growth/verifications/").data
        self.assertEqual([x["id"] for x in q], [cid])
        r = self.faculty_c.post(f"/api/v1/growth/certifications/{cid}/verify/", {"decision": "VERIFY", "note": "ok"}, format="json")
        self.assertEqual(r.data["verification_status"], "VERIFIED")
        self.assertEqual(self.faculty_c.get("/api/v1/growth/verifications/").data, [])
        self.assertEqual(self.ca.patch(f"/api/v1/growth/certifications/{cid}/", {"title": "Changed"}, format="json").data["verification_status"], "PENDING")
        self.assertEqual(self.ca.patch(f"/api/v1/growth/certifications/{cid}/", {"review_note": "x"}, format="json").status_code, 200)
        self.assertTrue(self.ca.get("/api/v1/notifications/").data["results"])

    def test_internship_verification_and_unassigned_batch_blocked(self):
        iid = self.as_user(self.ece.user).post("/api/v1/growth/internships/", {"company_name": "A", "role": "B", "start_date": "2025-01-01"}, format="json").data["id"]
        self.assertEqual(self.faculty_c.post(f"/api/v1/growth/internships/{iid}/verify/", {"decision": "VERIFY"}, format="json").status_code, 404)  # ECE batch not assigned
        self.assertEqual(self.admin_c.post(f"/api/v1/growth/internships/{iid}/verify/", {"decision": "REJECT", "note": "no proof"}, format="json").data["verification_status"], "REJECTED")

    def test_profile_and_score_endpoints_are_scoped(self):
        add_growth(self.a)
        p = self.ca.get("/api/v1/growth/profile/").data
        self.assertEqual((len(p["skills"]), len(p["projects"])), (3, 3))
        self.assertGreater(self.ca.get("/api/v1/growth/score/").data["score"], 0)
        self.assertEqual(self.ca.get(f"/api/v1/growth/students/{self.b.id}/score/").status_code, 403)
        self.assertEqual(self.faculty_c.get(f"/api/v1/growth/students/{self.a.id}/score/").status_code, 200)
        self.assertEqual(self.faculty_c.get(f"/api/v1/growth/students/{self.ece.id}/score/").status_code, 404)
        self.assertEqual(self.faculty_c.get("/api/v1/growth/profile/").status_code, 403)
        self.assertEqual(self.faculty_c.get("/api/v1/growth/projects/").data["count"], 3)
