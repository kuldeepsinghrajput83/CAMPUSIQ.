from datetime import date, time, timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from academics.models import (
    Assessment, Batch, Branch, Course, Department, FacultyAssignment, GradingRule, Semester, StudentEnrollment, Subject,
)
from accounts.models import Faculty, Role, Student, User

PASSWORD = "Str0ng!Passw0rd#1"
YEAR = "2025-26"
BANDS = [
    {"min_percent": 90, "grade": "O", "points": 10}, {"min_percent": 80, "grade": "A+", "points": 9},
    {"min_percent": 70, "grade": "A", "points": 8}, {"min_percent": 60, "grade": "B+", "points": 7},
    {"min_percent": 50, "grade": "B", "points": 6}, {"min_percent": 40, "grade": "C", "points": 5},
]


def make_student(w, n, batch=None, branch=None, semester=2):
    batch = batch or w.batch
    branch = branch or batch.branch
    user = User.objects.create_user(
        username=f"EN{n:04d}", password=PASSWORD, role=Role.STUDENT, first_name=f"Stu{n}", last_name="Test",
        email=f"s{n}@example.com",
    )
    return Student.objects.create(
        user=user, enrollment_no=f"EN{n:04d}", department=w.dept, branch=branch, course=w.course, batch=batch,
        admission_year=batch.admission_year, academic_year=YEAR, current_semester=semester,
    )


def make_world():
    w = SimpleNamespace()
    w.dept = Department.objects.create(name="Engineering", code="ENG")
    w.cse = Branch.objects.create(department=w.dept, name="Computer Science", code="CSE")
    w.ece = Branch.objects.create(department=w.dept, name="Electronics", code="ECE")
    w.course = Course.objects.create(department=w.dept, name="B.Tech", code="BTECH", duration_semesters=8)
    w.batch = Batch.objects.create(course=w.course, branch=w.cse, admission_year=2024, name="CSE-2024")
    w.batch_ece = Batch.objects.create(course=w.course, branch=w.ece, admission_year=2024, name="ECE-2024")
    w.sem1 = Semester.objects.create(course=w.course, number=1, name="Semester 1")
    w.sem2 = Semester.objects.create(course=w.course, number=2, name="Semester 2")
    mk = lambda code, sem, cr: Subject.objects.create(  # noqa: E731
        code=code, name=code, semester=sem, credits=Decimal(cr), internal_max_marks=30, external_max_marks=70)
    w.s1, w.s2, w.s3 = mk("MA101", w.sem1, "4"), mk("PH101", w.sem1, "3"), mk("CS201", w.sem2, "4")
    w.rule = GradingRule.objects.create(name="Default", pass_percentage=Decimal("40"), bands=BANDS)
    w.admin = User.objects.create_user(username="admin1", password=PASSWORD, role=Role.ADMIN, email="a@example.com")
    fu = User.objects.create_user(username="EMP001", password=PASSWORD, role=Role.FACULTY, email="f@example.com", first_name="Fay", last_name="Culty")
    w.faculty = Faculty.objects.create(user=fu, employee_id="EMP001", department=w.dept)
    fu2 = User.objects.create_user(username="EMP002", password=PASSWORD, role=Role.FACULTY, email="f2@example.com")
    w.faculty2 = Faculty.objects.create(user=fu2, employee_id="EMP002", department=w.dept)
    for s in (w.s1, w.s2, w.s3):
        FacultyAssignment.objects.create(faculty=w.faculty, subject=s, batch=w.batch, academic_year=YEAR)
    return w


def enroll(student, subject, attempt=1, year=YEAR):
    return StudentEnrollment.objects.create(student=student, subject=subject, academic_year=year, attempt=attempt)


def assessments(w, subject, batch=None):
    batch = batch or w.batch
    i = Assessment.objects.create(subject=subject, batch=batch, name="Mid", assessment_type="INTERNAL", max_marks=30, academic_year=YEAR)
    e = Assessment.objects.create(subject=subject, batch=batch, name="End", assessment_type="EXTERNAL", max_marks=70, academic_year=YEAR)
    return i, e


def past(days):
    return timezone.localdate() - timedelta(days=days)


class BaseAPITest(APITestCase):
    def setUp(self):
        cache.clear()  # reset login throttle between tests
        self.w = make_world()

    def as_user(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    @property
    def admin_c(self):
        return self.as_user(self.w.admin)

    @property
    def faculty_c(self):
        return self.as_user(self.w.faculty.user)
