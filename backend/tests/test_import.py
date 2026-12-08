import io

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from accounts.models import Student, User

from .base import PASSWORD, BaseAPITest, make_student

URL = "/api/v1/students/import/"
HEADER = "enrollment_no,first_name,last_name,email,phone,department_code,branch_code,course_code,admission_year,academic_year,current_semester,password\n"


def csv_file(body, name="students.csv", header=HEADER):
    return SimpleUploadedFile(name, (header + body).encode(), content_type="text/csv")


GOOD = "EN1001,Asha,Verma,asha@example.com,9876543210,ENG,CSE,BTECH,2024,2025-26,2,\n"
GOOD2 = "EN1002,Ravi,Kumar,ravi@example.com,,ENG,CSE,BTECH,2024,2025-26,2,Pr1vate!Pass#77\n"


class ImportTests(BaseAPITest):
    def post(self, body, client=None, **extra):
        return (client or self.admin_c).post(URL, {"file": csv_file(body), **extra}, format="multipart")

    def test_successful_import_hashes_passwords_and_allows_login(self):
        r = self.post(GOOD + GOOD2)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.data["total_rows"], r.data["created"], r.data["failed"]), (2, 2, 0))
        u = User.objects.get(username="EN1001")
        self.assertEqual(u.role, "STUDENT")
        self.assertTrue(u.must_change_password)
        self.assertNotEqual(u.password, "")
        temp = next(x for x in r.data["created_students"] if x["enrollment_no"] == "EN1001")["temp_password"]
        self.assertNotIn(temp, u.password)
        self.assertEqual(APIClient().post("/api/v1/auth/login/", {"username": "EN1001", "password": temp}, format="json").status_code, 200)
        u2 = User.objects.get(username="EN1002")
        self.assertFalse(u2.must_change_password)
        self.assertTrue(u2.check_password("Pr1vate!Pass#77"))
        self.assertNotIn("temp_password", next(x for x in r.data["created_students"] if x["enrollment_no"] == "EN1002"))
        self.assertEqual(Student.objects.get(enrollment_no="EN1001").batch, self.w.batch)

    def test_row_level_errors_do_not_block_valid_rows(self):
        body = (
            GOOD
            + "EN1003,Bad,Dept,b@example.com,,NOPE,CSE,BTECH,2024,2025-26,2,\n"          # unknown dept
            + "EN1004,Bad,Year,c@example.com,,ENG,CSE,BTECH,2031,2025-26,2,\n"           # no batch
            + "EN1005,Bad,Sem,d@example.com,,ENG,CSE,BTECH,2024,2025-26,9,\n"            # semester > duration
            + "EN1006,Bad,Mail,not-an-email,,ENG,CSE,BTECH,2024,2025-26,2,\n"            # bad email
            + "EN1007,Bad,Year,e@example.com,,ENG,CSE,BTECH,2024,2025/26,2,\n"           # bad academic year
            + "EN1001,Dup,File,f@example.com,,ENG,CSE,BTECH,2024,2025-26,2,\n"           # duplicate in file
            + "EN1008,Dup,Mail,asha@example.com,,ENG,CSE,BTECH,2024,2025-26,2,\n"        # duplicate email in file
            + "EN1009,Weak,Pass,w@example.com,,ENG,CSE,BTECH,2024,2025-26,2,12345678\n"  # weak password
            + "EN1010,Not,Int,x@example.com,,ENG,CSE,BTECH,abc,2025-26,2,\n"             # non-integer
        )
        r = self.post(body)
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.data["total_rows"], r.data["created"], r.data["failed"]), (10, 1, 9))
        rows = {e["row"] for e in r.data["errors"]}
        self.assertEqual(rows, set(range(3, 11)) | {11})
        by_row = {e["row"]: e["errors"] for e in r.data["errors"]}
        self.assertIn("department_code", by_row[3])
        self.assertIn("admission_year", by_row[4])
        self.assertIn("current_semester", by_row[5])
        self.assertIn("email", by_row[6])
        self.assertIn("academic_year", by_row[7])
        self.assertIn("enrollment_no", by_row[8])
        self.assertIn("password", by_row[10])
        self.assertEqual(Student.objects.count(), 1)

    def test_existing_enrollment_and_email_rejected(self):
        make_student(self.w, 1)  # EN0001 / s1@example.com
        body = "EN0001,Dup,Db,new@example.com,,ENG,CSE,BTECH,2024,2025-26,2,\nEN2000,Dup,Mail,s1@example.com,,ENG,CSE,BTECH,2024,2025-26,2,\n"
        r = self.post(body)
        self.assertEqual((r.data["created"], r.data["failed"]), (0, 2))
        self.assertEqual(r.status_code, 200)

    def test_dry_run_creates_nothing(self):
        r = self.post(GOOD, dry_run="true")
        self.assertEqual((r.status_code, r.data["created"], r.data["dry_run"]), (200, 1, True))
        self.assertFalse(User.objects.filter(username="EN1001").exists())

    def test_file_level_validation(self):
        c = self.admin_c
        no_file = c.post(URL, {}, format="multipart")
        self.assertEqual(no_file.status_code, 400)
        txt = c.post(URL, {"file": SimpleUploadedFile("a.txt", b"x")}, format="multipart")
        self.assertEqual(txt.status_code, 400)
        missing = c.post(URL, {"file": csv_file("EN1,A\n", header="enrollment_no,first_name\n")}, format="multipart")
        self.assertEqual(missing.status_code, 400)
        self.assertIn("Missing required columns", str(missing.data))
        big = SimpleUploadedFile("big.csv", b"x" * (2 * 1024 * 1024 + 1))
        self.assertEqual(c.post(URL, {"file": big}, format="multipart").status_code, 400)

    def test_non_admin_cannot_import(self):
        stu = make_student(self.w, 1)
        for client in (self.faculty_c, self.as_user(stu.user), APIClient()):
            r = client.post(URL, {"file": csv_file(GOOD)}, format="multipart")
            self.assertIn(r.status_code, (401, 403))
        self.assertFalse(User.objects.filter(username="EN1001").exists())

    def test_utf8_bom_and_header_case_tolerated(self):
        bom = SimpleUploadedFile("s.csv", b"\xef\xbb\xbf" + HEADER.upper().encode() + GOOD.encode())
        r = self.admin_c.post(URL, {"file": bom}, format="multipart")
        self.assertEqual((r.status_code, r.data["created"]), (201, 1))

    def test_import_is_audited(self):
        self.post(GOOD)
        r = self.admin_c.get("/api/v1/audit/logs/?action=STUDENT_BULK_IMPORT")
        self.assertEqual(r.data["count"], 1)
