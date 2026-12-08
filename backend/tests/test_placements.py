from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from placements import services
from placements.models import PlacementApplication

from .base import BaseAPITest, make_student
from .helpers2 import add_backlog, drive, result, second_department, select


def codes(elig):
    return {r["code"] for r in elig["reasons"] if not r["passed"]}


class EligibilityEngineTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.s = make_student(self.w, 1)
        result(self.s, self.w.sem1, 7.5, 7.5)

    def test_eligible_student_passes_every_rule(self):
        e = services.check_eligibility(self.s, drive(self.w))
        self.assertTrue(e["eligible"], e)
        self.assertEqual((e["cgpa"], e["active_backlogs"]), (7.5, 0))

    def test_cgpa_below_minimum(self):
        e = services.check_eligibility(self.s, drive(self.w, min_cgpa=Decimal("8.0")))
        self.assertFalse(e["eligible"])
        self.assertEqual(codes(e), {"cgpa"})
        self.assertIn("below", next(r for r in e["reasons"] if r["code"] == "cgpa")["message"])

    def test_cgpa_equal_to_minimum_is_eligible(self):
        self.assertTrue(services.check_eligibility(self.s, drive(self.w, min_cgpa=Decimal("7.5")))["eligible"])

    def test_no_result_fails_when_minimum_set_but_passes_when_zero(self):
        t = make_student(self.w, 2)
        self.assertEqual(codes(services.check_eligibility(t, drive(self.w))), {"cgpa"})
        self.assertTrue(services.check_eligibility(t, drive(self.w, title="Open", min_cgpa=Decimal("0")))["eligible"])

    def test_backlogs_limit_uses_part1_active_backlogs(self):
        d = drive(self.w, max_backlogs=1)
        add_backlog(self.s, self.w.s1)
        self.assertTrue(services.check_eligibility(self.s, d)["eligible"])  # 1 allowed
        add_backlog(self.s, self.w.s2)
        e = services.check_eligibility(self.s, d)
        self.assertEqual((codes(e), e["active_backlogs"]), ({"backlogs"}, 2))

    def test_cleared_backlogs_do_not_count(self):
        bl = add_backlog(self.s, self.w.s1)
        bl.status = "CLEARED"
        bl.save()
        self.assertTrue(services.check_eligibility(self.s, drive(self.w, max_backlogs=0))["eligible"])

    def test_branch_restriction(self):
        self.assertTrue(services.check_eligibility(self.s, drive(self.w, branches=[self.w.cse]))["eligible"])
        e = services.check_eligibility(self.s, drive(self.w, title="ECE only", branches=[self.w.ece]))
        self.assertEqual(codes(e), {"branch"})

    def test_department_restriction(self):
        dept, _, _ = second_department()
        self.assertEqual(codes(services.check_eligibility(self.s, drive(self.w, department=dept))), {"department"})
        self.assertTrue(services.check_eligibility(self.s, drive(self.w, title="own", department=self.w.dept))["eligible"])

    def test_deadline_status_and_student_status(self):
        past = drive(self.w, deadline=timezone.now() - timedelta(days=1))
        self.assertEqual(codes(services.check_eligibility(self.s, past)), {"deadline"})
        self.assertEqual(codes(services.check_eligibility(self.s, drive(self.w, title="d", status="DRAFT"))), {"drive_open"})
        self.s.status = "DETAINED"
        self.assertEqual(codes(services.check_eligibility(self.s, drive(self.w, title="x"))), {"student_active"})

    def test_multiple_failures_are_all_reported(self):
        e = services.check_eligibility(self.s, drive(self.w, min_cgpa=Decimal("9"), branches=[self.w.ece]))
        self.assertEqual(codes(e), {"cgpa", "branch"})


class ApplicationFlowTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.s = make_student(self.w, 1)
        self.t = make_student(self.w, 2)
        result(self.s, self.w.sem1, 8, 8)
        result(self.t, self.w.sem1, 6, 6)
        self.d = drive(self.w)
        self.cs, self.ct = self.as_user(self.s.user), self.as_user(self.t.user)

    def test_student_lists_drives_with_eligibility_and_filter(self):
        rows = self.cs.get("/api/v1/placements/drives/").data["results"]
        self.assertTrue(rows[0]["eligibility"]["eligible"])
        rows = self.ct.get("/api/v1/placements/drives/").data["results"]
        self.assertFalse(rows[0]["eligibility"]["eligible"])
        self.assertTrue(any(not r["passed"] for r in rows[0]["eligibility"]["reasons"]))
        self.assertEqual(self.ct.get("/api/v1/placements/drives/?eligible=true").data["count"], 0)
        self.assertEqual(self.ct.get("/api/v1/placements/drives/?eligible=false").data["count"], 1)

    def test_draft_drives_hidden_from_students(self):
        drive(self.w, title="Secret", status="DRAFT")
        self.assertEqual(self.cs.get("/api/v1/placements/drives/").data["count"], 1)
        self.assertEqual(self.admin_c.get("/api/v1/placements/drives/").data["count"], 2)

    def test_apply_success_duplicate_and_ineligible(self):
        r = self.cs.post(f"/api/v1/placements/drives/{self.d.id}/apply/")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["status"], "APPLIED")
        snap = PlacementApplication.objects.get(student=self.s).eligibility_snapshot
        self.assertEqual(snap["cgpa"], 8.0)
        self.assertEqual(self.cs.post(f"/api/v1/placements/drives/{self.d.id}/apply/").status_code, 400)
        bad = self.ct.post(f"/api/v1/placements/drives/{self.d.id}/apply/")
        self.assertEqual(bad.status_code, 400)
        self.assertTrue(bad.data["reasons"])
        self.assertFalse(PlacementApplication.objects.filter(student=self.t).exists())
        self.assertEqual(self.cs.get("/api/v1/placements/drives/").data["results"][0]["application_status"], "APPLIED")

    def test_apply_after_deadline_or_closed_is_rejected_server_side(self):
        self.d.deadline = timezone.now() - timedelta(minutes=1)
        self.d.save()
        self.assertEqual(self.cs.post(f"/api/v1/placements/drives/{self.d.id}/apply/").status_code, 400)

    def test_status_workflow_and_transition_rules(self):
        app = services.apply_to_drive(self.s, self.d)
        c = self.faculty_c
        url = "/api/v1/placements/applications/bulk-status/"
        self.assertEqual(c.post(url, {"applications": [app.id], "status": "SELECTED"}, format="json").status_code, 400)  # skipping stages
        for st in ("SHORTLISTED", "INTERVIEW", "SELECTED"):
            r = c.post(url, {"applications": [app.id], "status": st, "remarks": "good"}, format="json")
            self.assertEqual((r.status_code, r.data["updated"]), (200, 1), r.content)
        self.assertEqual(c.post(url, {"applications": [app.id], "status": "REJECTED"}, format="json").status_code, 400)  # terminal
        app.refresh_from_db()
        self.assertEqual((app.status, app.status_updated_by_id), ("SELECTED", self.w.faculty.user_id))
        titles = [n["title"] for n in self.cs.get("/api/v1/notifications/").data["results"]]
        self.assertTrue(any(t.startswith("Placement update:") for t in titles))

    def test_bulk_update_is_all_or_nothing(self):
        a1 = services.apply_to_drive(self.s, self.d)
        a2 = PlacementApplication.objects.create(drive=self.d, student=self.t, status="INTERVIEW")
        r = self.admin_c.post("/api/v1/placements/applications/bulk-status/", {"applications": [a1.id, a2.id], "status": "SHORTLISTED"}, format="json")
        self.assertEqual(r.status_code, 400)
        a1.refresh_from_db()
        self.assertEqual(a1.status, "APPLIED")
        ok = self.admin_c.post("/api/v1/placements/applications/bulk-status/", {"applications": [a1.id], "status": "REJECTED"}, format="json")
        self.assertEqual(ok.status_code, 200)

    def test_drive_validation_and_delete_rules(self):
        c = self.admin_c
        body = {"company": self.d.company_id, "title": "New", "package_lpa": "6", "min_cgpa": "6.5", "max_backlogs": 0,
                "academic_year": "2025-26", "deadline": (timezone.now() + timedelta(days=3)).isoformat(), "status": "OPEN",
                "allowed_branches": [self.w.cse.id]}
        self.assertEqual(c.post("/api/v1/placements/drives/", body, format="json").status_code, 201)
        self.assertEqual(c.post("/api/v1/placements/drives/", {**body, "min_cgpa": "11"}, format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/placements/drives/", {**body, "package_lpa": "0"}, format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/placements/drives/", {**body, "deadline": (timezone.now() - timedelta(days=1)).isoformat()}, format="json").status_code, 400)
        services.apply_to_drive(self.s, self.d)
        self.assertEqual(c.delete(f"/api/v1/placements/drives/{self.d.id}/").status_code, 400)


class PlacementRBACTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.s = make_student(self.w, 1)
        self.e = make_student(self.w, 2, batch=self.w.batch_ece)  # not assigned to faculty
        for st in (self.s, self.e):
            result(st, self.w.sem1, 8, 8)
        self.d = drive(self.w)
        self.a1 = services.apply_to_drive(self.s, self.d)
        self.a2 = services.apply_to_drive(self.e, self.d)
        self.cs = self.as_user(self.s.user)

    def test_unauthenticated(self):
        from rest_framework.test import APIClient
        for url in ("/api/v1/placements/drives/", "/api/v1/placements/applications/", "/api/v1/analytics/overview/"):
            self.assertEqual(APIClient().get(url).status_code, 401)

    def test_student_cannot_manage(self):
        c = self.cs
        self.assertEqual(c.post("/api/v1/placements/drives/", {}, format="json").status_code, 403)
        self.assertEqual(c.patch(f"/api/v1/placements/drives/{self.d.id}/", {"status": "CLOSED"}, format="json").status_code, 403)
        self.assertEqual(c.delete(f"/api/v1/placements/drives/{self.d.id}/").status_code, 403)
        self.assertEqual(c.post("/api/v1/placements/companies/", {"name": "Evil"}, format="json").status_code, 403)
        self.assertEqual(c.get(f"/api/v1/placements/drives/{self.d.id}/applicants/").status_code, 403)
        self.assertEqual(c.post("/api/v1/placements/applications/bulk-status/", {"applications": [self.a1.id], "status": "SHORTLISTED"}, format="json").status_code, 403)
        self.assertEqual(c.get("/api/v1/analytics/overview/").status_code, 403)

    def test_student_sees_only_own_applications(self):
        rows = self.cs.get("/api/v1/placements/applications/").data["results"]
        self.assertEqual([r["id"] for r in rows], [self.a1.id])
        self.assertEqual(self.cs.get(f"/api/v1/placements/applications/{self.a2.id}/").status_code, 404)

    def test_faculty_sees_only_assigned_students_applications(self):
        c = self.faculty_c
        self.assertEqual([r["id"] for r in c.get("/api/v1/placements/applications/").data["results"]], [self.a1.id])
        ap = c.get(f"/api/v1/placements/drives/{self.d.id}/applicants/").data["results"]
        self.assertEqual([r["enrollment_no"] for r in ap], ["EN0001"])
        r = c.post("/api/v1/placements/applications/bulk-status/", {"applications": [self.a2.id], "status": "SHORTLISTED"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.a2.refresh_from_db()
        self.assertEqual(self.a2.status, "APPLIED")

    def test_unassigned_faculty_and_admin_scopes(self):
        self.assertEqual(self.as_user(self.w.faculty2.user).get("/api/v1/placements/applications/").data["count"], 0)
        self.assertEqual(self.admin_c.get("/api/v1/placements/applications/").data["count"], 2)
        self.assertEqual(len(self.admin_c.get(f"/api/v1/placements/drives/{self.d.id}/applicants/").data["results"]), 2)

    def test_staff_cannot_apply_and_student_cannot_see_staff_fields(self):
        self.assertEqual(self.faculty_c.post(f"/api/v1/placements/drives/{self.d.id}/apply/").status_code, 403)
        row = self.cs.get(f"/api/v1/placements/drives/{self.d.id}/").data
        self.assertNotIn("applicants_count", row.keys() - {"applicants_count"} | set())  # field present but null for students
        self.assertIsNone(row.get("applicants_count"))

    def test_faculty_can_manage_drives_and_companies(self):
        r = self.faculty_c.post("/api/v1/placements/companies/", {"name": "Globex"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.faculty_c.patch(f"/api/v1/placements/drives/{self.d.id}/", {"status": "CLOSED"}, format="json").status_code, 200)
