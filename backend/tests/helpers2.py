from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from academics.models import Backlog, Branch, Batch, Course, Department, Semester, SemesterResult, Subject
from accounts.models import Faculty, Role, Student, User
from growth.models import Certification, Internship, Skill, StudentProject, StudentSkill
from placements.models import ApplicationStatus, Company, PlacementApplication, PlacementDrive

from .base import PASSWORD, YEAR, make_student


def result(student, semester, sgpa, cgpa=None, outcome="PASS", backlog_count=0):
    cgpa = sgpa if cgpa is None else cgpa
    return SemesterResult.objects.create(
        student=student, semester=semester, academic_year=YEAR, sgpa=Decimal(str(sgpa)), cgpa=Decimal(str(cgpa)),
        total_credits=Decimal("10"), earned_credits=Decimal("10"), credit_points=Decimal("80"), outcome=outcome, backlog_count=backlog_count)


def add_backlog(student, subject, n=1):
    return Backlog.objects.create(student=student, subject=subject, semester=subject.semester, failed_academic_year=YEAR)


def company(name="Acme Corp"):
    return Company.objects.get_or_create(name=name)[0]


def drive(w, **kw):
    d = dict(company=company(), title="SDE", package_lpa=Decimal("8"), min_cgpa=Decimal("7"), max_backlogs=1, academic_year=YEAR,
             deadline=timezone.now() + timedelta(days=7), status="OPEN")
    d.update(kw)
    branches = d.pop("branches", [])
    obj = PlacementDrive.objects.create(**d)
    obj.allowed_branches.set(branches)
    return obj


def select(student, d, status=ApplicationStatus.SELECTED):
    return PlacementApplication.objects.create(drive=d, student=student, status=status)


def second_department(n_start=500, count=3):
    dept = Department.objects.create(name="Management", code="MGT")
    br = Branch.objects.create(department=dept, name="Finance", code="FIN")
    course = Course.objects.create(department=dept, name="MBA", code="MBA", duration_semesters=4)
    batch = Batch.objects.create(course=course, branch=br, admission_year=2024, name="FIN-2024")
    sem = Semester.objects.create(course=course, number=1, name="Sem 1")
    studs = []
    for i in range(count):
        n = n_start + i
        u = User.objects.create_user(username=f"MB{n}", password=PASSWORD, role=Role.STUDENT, email=f"mb{n}@example.com", first_name="M", last_name=str(n))
        studs.append(Student.objects.create(user=u, enrollment_no=f"MB{n}", department=dept, branch=br, course=course, batch=batch,
                                            admission_year=2024, academic_year=YEAR, current_semester=1))
    return dept, sem, studs


def add_growth(student, skills=(3, 3, 3), projects=3, internships=("VERIFIED", "PENDING"), certs=("VERIFIED",) * 3):
    for i, lvl in enumerate(skills):
        StudentSkill.objects.create(student=student, skill=Skill.objects.get_or_create(name=f"Skill{i}")[0], level=lvl)
    for i in range(projects):
        StudentProject.objects.create(student=student, title=f"P{i}")
    today = timezone.localdate()
    for i, st in enumerate(internships):
        Internship.objects.create(student=student, company_name=f"Co{i}", role="Intern", start_date=today - timedelta(days=90), verification_status=st)
    for i, st in enumerate(certs):
        Certification.objects.create(student=student, title=f"C{i}", issuer="Org", issued_on=today - timedelta(days=30), verification_status=st)
