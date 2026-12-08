from rest_framework.test import APIClient

from accounts.models import Student
from accounts.permissions import IsAssignedFaculty

from .base import BaseAPITest, assessments, enroll, make_student


class RBACTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.s_a = make_student(self.w, 1)
        self.s_b = make_student(self.w, 2)
        self.s_ece = make_student(self.w, 3, batch=self.w.batch_ece)
        for s in (self.s_a, self.s_b):
            enroll(s, self.w.s1)
        self.i, self.e = assessments(self.w, self.w.s1)

    def test_unauthenticated_gets_401(self):
        c = APIClient()
        for url in ("/api/v1/students/", "/api/v1/dashboard/admin/", "/api/v1/rankings/me/", "/api/v1/attendance/me/summary/"):
            self.assertEqual(c.get(url).status_code, 401, url)

    def test_student_blocked_from_admin_and_faculty_routes(self):
        c = self.as_user(self.s_a.user)
        for url in ("/api/v1/students/", "/api/v1/faculty/", "/api/v1/dashboard/admin/", "/api/v1/dashboard/faculty/",
                    "/api/v1/rankings/leaderboard/?scope=COLLEGE", "/api/v1/audit/logs/", "/api/v1/academics/assignments/",
                    "/api/v1/academics/backlogs/", f"/api/v1/academics/students/{self.s_b.id}/transcript/",
                    f"/api/v1/attendance/reports/student/{self.s_b.id}/"):
            self.assertEqual(c.get(url).status_code, 403, url)
        self.assertEqual(c.post("/api/v1/students/", {}, format="json").status_code, 403)
        self.assertEqual(c.post("/api/v1/rankings/recompute/", {}, format="json").status_code, 403)
        self.assertEqual(c.post("/api/v1/academics/results/bulk/", {}, format="json").status_code, 403)
        self.assertEqual(c.post("/api/v1/attendance/sessions/", {}, format="json").status_code, 403)
        self.assertEqual(c.post("/api/v1/academics/departments/", {"name": "x", "code": "x"}, format="json").status_code, 403)

    def test_student_cannot_read_another_students_marks_or_rank(self):
        c = self.as_user(self.s_a.user)
        r = c.get("/api/v1/academics/me/results/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["enrollment_no"], "EN0001")
        self.assertNotIn("EN0002", r.content.decode())
        self.assertEqual(c.get(f"/api/v1/students/{self.s_b.id}/").status_code, 403)

    def test_faculty_blocked_from_admin_routes(self):
        c = self.faculty_c
        for url in ("/api/v1/faculty/", "/api/v1/dashboard/admin/", "/api/v1/rankings/leaderboard/?scope=COLLEGE",
                    "/api/v1/audit/logs/", "/api/v1/dashboard/student/", "/api/v1/rankings/me/"):
            self.assertEqual(c.get(url).status_code, 403, url)
        self.assertEqual(c.post("/api/v1/students/", {}, format="json").status_code, 403)
        self.assertEqual(c.post("/api/v1/rankings/recompute/", {}, format="json").status_code, 403)

    def test_faculty_only_sees_assigned_students(self):
        c = self.faculty_c
        ids = {s["id"] for s in c.get("/api/v1/students/").data["results"]}
        self.assertEqual(ids, {self.s_a.id, self.s_b.id})
        self.assertEqual(c.get(f"/api/v1/students/{self.s_ece.id}/").status_code, 404)
        self.assertEqual(c.get(f"/api/v1/academics/students/{self.s_ece.id}/transcript/").status_code, 404)
        self.assertEqual(c.get(f"/api/v1/attendance/reports/student/{self.s_ece.id}/").status_code, 404)
        self.assertEqual(c.get(f"/api/v1/students/{self.s_a.id}/").status_code, 200)

    def test_unassigned_faculty_sees_nothing(self):
        c = self.as_user(self.w.faculty2.user)
        self.assertEqual(c.get("/api/v1/students/").data["count"], 0)
        self.assertEqual(c.get(f"/api/v1/students/{self.s_a.id}/").status_code, 404)

    def test_unassigned_faculty_cannot_enter_marks_or_create_assessments(self):
        c = self.as_user(self.w.faculty2.user)
        body = {"assessment": self.i.id, "entries": [{"student": self.s_a.id, "marks_obtained": "10"}]}
        self.assertEqual(c.post("/api/v1/academics/results/bulk/", body, format="json").status_code, 403)
        new = {"subject": self.w.s1.id, "batch": self.w.batch.id, "name": "Quiz", "assessment_type": "INTERNAL",
               "max_marks": "10", "academic_year": "2025-26"}
        self.assertEqual(c.post("/api/v1/academics/assessments/", new, format="json").status_code, 403)

    def test_assigned_faculty_can_enter_marks(self):
        body = {"assessment": self.i.id, "entries": [{"student": self.s_a.id, "marks_obtained": "10"}]}
        self.assertEqual(self.faculty_c.post("/api/v1/academics/results/bulk/", body, format="json").status_code, 200)

    def test_admin_only_writes_students(self):
        self.assertEqual(self.admin_c.get("/api/v1/students/").data["count"], 3)

    def test_is_assigned_faculty_object_permission(self):
        perm = IsAssignedFaculty()

        class R:  # minimal request stub
            def __init__(self, u):
                self.user = u

        self.assertTrue(perm.has_object_permission(R(self.w.faculty.user), None, self.s_a))
        self.assertFalse(perm.has_object_permission(R(self.w.faculty.user), None, self.s_ece))
        self.assertFalse(perm.has_object_permission(R(self.w.faculty2.user), None, self.s_a))
        self.assertTrue(perm.has_object_permission(R(self.w.admin), None, self.s_ece))
        self.assertFalse(perm.has_object_permission(R(self.s_a.user), None, self.s_a))
