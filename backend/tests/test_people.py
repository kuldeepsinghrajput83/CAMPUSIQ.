from accounts.models import Student, User

from .base import PASSWORD, BaseAPITest, make_student


class PeopleCrudTests(BaseAPITest):
    def payload(self, **kw):
        d = {"enrollment_no": "EN7001", "first_name": "Neha", "last_name": "Rao", "email": "neha@example.com",
             "department": self.w.dept.id, "branch": self.w.cse.id, "course": self.w.course.id, "batch": self.w.batch.id,
             "admission_year": 2024, "academic_year": "2025-26", "current_semester": 2, "password": PASSWORD}
        d.update(kw)
        return d

    def test_student_crud_lifecycle(self):
        c = self.admin_c
        r = c.post("/api/v1/students/", self.payload(), format="json")
        self.assertEqual(r.status_code, 201, r.content)
        sid = r.data["id"]
        self.assertNotIn("password", r.data)
        self.assertEqual(c.patch(f"/api/v1/students/{sid}/", {"current_semester": 3}, format="json").data["current_semester"], 3)
        self.assertEqual(c.get("/api/v1/students/?search=neha").data["count"], 1)
        self.assertEqual(c.get("/api/v1/students/?branch=abc").status_code, 400)
        self.assertEqual(c.delete(f"/api/v1/students/{sid}/").status_code, 204)
        s = Student.objects.get(pk=sid)
        self.assertEqual(s.status, "DROPPED")
        self.assertFalse(s.user.is_active)

    def test_student_validation(self):
        c = self.admin_c
        self.assertEqual(c.post("/api/v1/students/", self.payload(branch=self.w.ece.id), format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/students/", self.payload(admission_year=2020), format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/students/", self.payload(current_semester=9), format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/students/", self.payload(password="123"), format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/students/", self.payload(), format="json").status_code, 201)
        self.assertEqual(c.post("/api/v1/students/", self.payload(email="other@example.com"), format="json").status_code, 400)  # dup enrollment
        self.assertEqual(c.post("/api/v1/students/", self.payload(enrollment_no="EN7002"), format="json").status_code, 400)  # dup email

    def test_student_me_and_faculty_crud(self):
        s = make_student(self.w, 1)
        self.assertEqual(self.as_user(s.user).get("/api/v1/students/me/").data["enrollment_no"], "EN0001")
        c = self.admin_c
        body = {"employee_id": "EMP900", "first_name": "Raj", "email": "raj@example.com", "department": self.w.dept.id}
        r = c.post("/api/v1/faculty/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        u = User.objects.get(username="EMP900")
        self.assertTrue(u.must_change_password and u.has_usable_password())
        fid = r.data["id"]
        self.assertEqual(c.delete(f"/api/v1/faculty/{fid}/").status_code, 204)
        u.refresh_from_db()
        self.assertFalse(u.is_active)
        self.assertEqual(self.faculty_c.get("/api/v1/faculty/me/").data["employee_id"], "EMP001")
        self.assertEqual(self.faculty_c.get("/api/v1/faculty/me/students/").data["count"], 1)

    def test_reference_data_admin_write_only_and_protected_delete(self):
        make_student(self.w, 1)
        self.assertEqual(self.faculty_c.get("/api/v1/academics/subjects/").status_code, 200)
        self.assertEqual(self.faculty_c.post("/api/v1/academics/departments/", {"name": "X", "code": "X"}, format="json").status_code, 403)
        self.assertEqual(self.admin_c.delete(f"/api/v1/academics/departments/{self.w.dept.id}/").status_code, 409)
        bad = {"name": "Bad", "bands": [{"min_percent": 50}], "course": self.w.course.id, "is_active": False}
        self.assertEqual(self.admin_c.post("/api/v1/academics/grading-rules/", bad, format="json").status_code, 400)
        notifs = self.as_user(self.w.faculty.user).get("/api/v1/notifications/")
        self.assertEqual((notifs.status_code, notifs.data["unread_count"]), (200, 0))
