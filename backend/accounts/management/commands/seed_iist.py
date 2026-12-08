"""Bulk-seed all IIST 2024-2028 (V Sem) & 2025-2029 (II Sem) students into CAMPUSIQ in seconds."""
import json
from datetime import time, timedelta
from decimal import Decimal
from pathlib import Path

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from academics.models import (
    Assessment,
    AssessmentType,
    Batch,
    Branch,
    Course,
    Department,
    FacultyAssignment,
    GradingRule,
    Result,
    Semester,
    StudentEnrollment,
    Subject,
)
from academics.services import compute_semester_result
from accounts.models import Faculty, Role, Student, StudentStatus, User
from ai_engine.services import assess_students
from attendance.models import AttendanceRecord, AttendanceStatus, ClassSession
from growth.models import (
    Certification,
    Internship,
    Skill,
    SkillCategory,
    SkillLevel,
    StudentProject,
    StudentSkill,
    VerificationStatus,
)
from placements.models import (
    ApplicationStatus,
    Company,
    DriveStatus,
    PlacementApplication,
    PlacementDrive,
)
from rankings.services import recompute_rankings

DEFAULT_PASSWORD = "Campus@123"

BRANCH_MAP = {
    "CSE": "Computer Science & Engineering",
    "IT": "Information Technology",
    "AIML": "Artificial Intelligence & Machine Learning",
    "DS": "Data Science",
    "EC": "Electronics & Communication Engineering",
    "ECS": "Electronics & Computer Science",
    "RAI": "Robotics & Artificial Intelligence",
    "ME": "Mechanical Engineering",
    "CE": "Civil Engineering",
}

DEFAULT_BANDS = [
    {"min_percent": 90, "grade": "O", "points": 10},
    {"min_percent": 80, "grade": "A+", "points": 9},
    {"min_percent": 70, "grade": "A", "points": 8},
    {"min_percent": 60, "grade": "B+", "points": 7},
    {"min_percent": 50, "grade": "B", "points": 6},
    {"min_percent": 40, "grade": "C", "points": 5},
]


class Command(BaseCommand):
    help = "Seed all IIST 2024-2028 & 2025-2029 students, branches, batches, faculty, admin, and starter portal data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            default=DEFAULT_PASSWORD,
            help=f"Common starting password for all accounts (default: {DEFAULT_PASSWORD})",
        )
        parser.add_argument(
            "--include-extra",
            action="store_true",
            help="Also import the 25 unnamed lateral/extra seating-plan enrollments.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        raw_password = options["password"]
        include_extra = options["include_extra"]

        data_file = Path(__file__).resolve().parents[2] / "data" / "iist_students.json"
        payload = json.loads(data_file.read_text(encoding="utf-8"))
        records = list(payload["students"])
        if include_extra:
            records.extend(payload.get("extra_enrollments", []))

        # Compute PBKDF2 hash ONCE so 1,976+ users seed in ~2 seconds instead of 15 minutes
        hashed_pw = make_password(raw_password)

        # 1. Admin Account
        admin_user, a_created = User.objects.get_or_create(
            username="admin",
            defaults={
                "email": "admin@iist.campusiq.edu",
                "first_name": "CampusIQ",
                "last_name": "Administrator",
                "role": Role.ADMIN,
                "is_staff": True,
                "is_superuser": True,
                "password": hashed_pw,
            },
        )
        if not a_created and not admin_user.is_superuser:
            admin_user.is_superuser = True
            admin_user.is_staff = True
            admin_user.role = Role.ADMIN
            admin_user.save(update_fields=["is_superuser", "is_staff", "role"])

        # 2. Department, Course, Semesters, Branches, Batches
        dept, _ = Department.objects.get_or_create(
            code="IIST",
            defaults={"name": "Indore Institute of Science & Technology"},
        )
        course, _ = Course.objects.get_or_create(
            code="BTECH",
            defaults={"department": dept, "name": "B.Tech", "duration_semesters": 8},
        )

        semesters = {}
        for sem_num in range(1, 9):
            sem, _ = Semester.objects.get_or_create(
                course=course,
                number=sem_num,
                defaults={"name": f"Semester {sem_num}"},
            )
            semesters[sem_num] = sem

        branches = {}
        for bcode, bname in BRANCH_MAP.items():
            br, _ = Branch.objects.get_or_create(
                department=dept,
                code=bcode,
                defaults={"name": bname},
            )
            branches[bcode] = br

        batches = {}
        for bcode, br in branches.items():
            for adm_year, label in ((2024, "2024-2028"), (2025, "2025-2029")):
                batch, _ = Batch.objects.get_or_create(
                    course=course,
                    branch=br,
                    admission_year=adm_year,
                    defaults={"name": f"{bcode} ({label})"},
                )
                batches[(bcode, adm_year)] = batch

        # 3. Active Grading Rule (RGPV 10-Point)
        rule = GradingRule.objects.filter(is_active=True, course__isnull=True).first()
        if not rule:
            rule, _ = GradingRule.objects.get_or_create(
                name="IIST RGPV 10-Point Grading",
                defaults={
                    "course": None,
                    "is_active": True,
                    "scale_max": Decimal("10.0"),
                    "pass_percentage": Decimal("40.00"),
                    "fail_grade": "F",
                    "fail_grade_points": Decimal("0.00"),
                    "bands": DEFAULT_BANDS,
                    "cgpa_method": GradingRule.CgpaMethod.CREDIT_WEIGHTED,
                    "decimal_places": 2,
                },
            )

        # 4. Core Subjects (Sem 1, Sem 2, Sem 5)
        subjects_spec = [
            ("BT101", "Engineering Chemistry", 1, Decimal("4.0")),
            ("BT102", "Engineering Mathematics-I", 1, Decimal("4.0")),
            ("BT201", "Engineering Physics", 2, Decimal("4.0")),
            ("BT202", "Engineering Mathematics-II", 2, Decimal("4.0")),
            ("BT205", "Basic Computer Engineering", 2, Decimal("3.0")),
            ("CS501", "Theory of Computation", 5, Decimal("4.0")),
            ("CS502", "Database Management Systems", 5, Decimal("4.0")),
            ("CS503", "Machine Learning & AI", 5, Decimal("4.0")),
        ]
        subjects = {}
        for scode, sname, snum, cr in subjects_spec:
            subj, _ = Subject.objects.get_or_create(
                code=scode,
                semester=semesters[snum],
                defaults={
                    "name": sname,
                    "credits": cr,
                    "internal_max_marks": 30,
                    "external_max_marks": 70,
                    "internal_pass_marks": 12,
                    "external_pass_marks": 28,
                },
            )
            subjects[scode] = subj

        # 5. Faculty Accounts (1 per branch + FAC001 lead faculty)
        faculties = {}
        fac_specs = [
            ("FAC001", "Dr. Rajesh", "Sharma", "Professor & HOD", ["CSE", "AIML"]),
        ] + [
            (f"FAC_{bcode}", f"Prof. {bcode}", "Coordinator", "Assistant Professor", [bcode])
            for bcode in BRANCH_MAP
        ]
        for emp_id, fn, ln, desig, assigned_branches in fac_specs:
            fuser, _ = User.objects.get_or_create(
                username=emp_id,
                defaults={
                    "email": f"{emp_id.lower()}@iist.campusiq.edu",
                    "first_name": fn,
                    "last_name": ln,
                    "role": Role.FACULTY,
                    "password": hashed_pw,
                },
            )
            fac, _ = Faculty.objects.get_or_create(
                employee_id=emp_id,
                defaults={"user": fuser, "department": dept, "designation": desig},
            )
            faculties[emp_id] = fac
            for bcode in assigned_branches:
                for adm_year, s_codes, ay in (
                    (2024, ["CS501", "CS502", "CS503"], "2026-27"),
                    (2025, ["BT201", "BT202", "BT205"], "2025-26"),
                ):
                    for sc in s_codes:
                        FacultyAssignment.objects.get_or_create(
                            faculty=fac,
                            subject=subjects[sc],
                            batch=batches[(bcode, adm_year)],
                            academic_year=ay,
                            defaults={"is_active": True},
                        )

        # 6. Bulk-create all Students (1,976 named students from 2024-2028 & 2025-2029)
        existing_usernames = set(User.objects.values_list("username", flat=True))
        existing_enrollments = set(Student.objects.values_list("enrollment_no", flat=True))

        users_to_create = []
        pending_student_rows = []
        for rec in records:
            enr = rec["enrollment_no"]
            if enr in existing_enrollments:
                continue
            if enr not in existing_usernames:
                users_to_create.append(
                    User(
                        username=enr,
                        email=f"{enr.lower()}@iist.campusiq.edu",
                        first_name=rec["first_name"],
                        last_name=rec["last_name"],
                        role=Role.STUDENT,
                        password=hashed_pw,
                        is_active=True,
                        must_change_password=False,
                    )
                )
            pending_student_rows.append(rec)

        if users_to_create:
            User.objects.bulk_create(users_to_create, batch_size=500, ignore_conflicts=True)

        user_map = dict(
            User.objects.filter(username__in=[r["enrollment_no"] for r in pending_student_rows])
            .values_list("username", "id")
        )

        students_to_create = []
        for rec in pending_student_rows:
            enr = rec["enrollment_no"]
            uid = user_map.get(enr)
            if not uid:
                continue
            br = branches[rec["branch"]]
            batch = batches[(rec["branch"], rec["admission_year"])]
            students_to_create.append(
                Student(
                    user_id=uid,
                    enrollment_no=enr,
                    department=dept,
                    branch=br,
                    course=course,
                    batch=batch,
                    admission_year=rec["admission_year"],
                    academic_year=rec["academic_year"],
                    current_semester=rec["current_semester"],
                    status=StudentStatus.ACTIVE,
                )
            )

        if students_to_create:
            Student.objects.bulk_create(students_to_create, batch_size=500, ignore_conflicts=True)

        # 7. Growth Skill Catalog & Open Placement Drives (visible to ALL 1,976 students)
        skill_objs = {}
        for sname, scat in [
            ("Python", SkillCategory.TECHNICAL),
            ("Django & DRF", SkillCategory.TECHNICAL),
            ("React & TypeScript", SkillCategory.TECHNICAL),
            ("C++ & DSA", SkillCategory.TECHNICAL),
            ("Java", SkillCategory.TECHNICAL),
            ("PostgreSQL & SQL", SkillCategory.TOOL),
            ("Machine Learning", SkillCategory.DOMAIN),
            ("Data Science", SkillCategory.DOMAIN),
            ("AWS & Cloud", SkillCategory.TOOL),
            ("Docker & Git", SkillCategory.TOOL),
            ("Communication", SkillCategory.SOFT),
        ]:
            sk, _ = Skill.objects.get_or_create(name=sname, defaults={"category": scat})
            skill_objs[sname] = sk

        companies_spec = [
            ("Infosys", "IT Services", "https://www.infosys.com", "Systems Engineer", Decimal("6.50"), Decimal("6.50"), 0, ["CSE", "IT", "AIML", "DS", "EC", "ECS"]),
            ("TCS Digital", "Consulting & IT", "https://www.tcs.com", "Digital Software Engineer", Decimal("9.00"), Decimal("7.00"), 0, ["CSE", "IT", "AIML", "DS"]),
            ("Atlassian", "Product SaaS", "https://www.atlassian.com", "Graduate SDE", Decimal("18.00"), Decimal("7.50"), 0, ["CSE", "AIML", "IT"]),
            ("Cognizant", "Technology Services", "https://www.cognizant.com", "GenC Next Developer", Decimal("7.50"), Decimal("6.00"), 1, list(BRANCH_MAP.keys())),
        ]
        drives = []
        for idx, (cname, ind, web, title, pkg, min_cgpa, max_bl, br_codes) in enumerate(companies_spec):
            comp, _ = Company.objects.get_or_create(name=cname, defaults={"industry": ind, "website": web})
            drv, _ = PlacementDrive.objects.get_or_create(
                company=comp,
                title=title,
                academic_year="2026-27",
                defaults={
                    "description": f"Campus placement opportunity at {cname} for IIST B.Tech students.",
                    "package_lpa": pkg,
                    "min_cgpa": min_cgpa,
                    "max_backlogs": max_bl,
                    "department": dept,
                    "deadline": timezone.now() + timedelta(days=30 + idx * 15),
                    "status": DriveStatus.OPEN,
                    "created_by": admin_user,
                },
            )
            drv.allowed_branches.set([branches[c] for c in br_codes])
            drives.append(drv)

        # 8. Populate Starter Academic/Attendance/Growth/AI showcase records for key students
        # (including 0818CL241105 + first 4 students of CSE & AIML in both batches so charts & rankings are live)
        showcase_enrs = [
            "0818CL241105",
            "0818CS241001", "0818CS241002", "0818CS241003", "0818CS241004", "0818CS241005",
            "0818CL241001", "0818CL241002", "0818CL241003", "0818CL241004",
            "0818IT241001", "0818IT241002", "0818IT241003",
            "0818CD241001", "0818CD241002", "0818CD241003",
            "0818CS251001", "0818CS251002", "0818CS251003", "0818CS251004",
            "0818CL251002", "0818CL251003", "0818CL251004",
        ]
        showcase_students = list(
            Student.objects.filter(enrollment_no__in=showcase_enrs).select_related("user", "branch", "batch")
        )
        today = timezone.localdate()

        for i, stu in enumerate(showcase_students):
            sem_num = stu.current_semester
            ay = stu.academic_year
            sem_subjs = [subjects["CS501"], subjects["CS502"], subjects["CS503"]] if sem_num == 5 else [subjects["BT201"], subjects["BT202"], subjects["BT205"]]

            # Varied realistic marks (one student with lower marks for High-Risk AI demonstration)
            is_risk_demo = stu.enrollment_no in {"0818CS241005"}
            im = Decimal("11") if is_risk_demo else Decimal(str(23 + (i % 6)))
            em = Decimal("22") if is_risk_demo else Decimal(str(50 + (i % 16)))

            for subj in sem_subjs:
                a_int, _ = Assessment.objects.get_or_create(
                    subject=subj, batch=stu.batch, name="MST Internal", academic_year=ay,
                    defaults={"assessment_type": AssessmentType.INTERNAL, "max_marks": Decimal("30.00"), "held_on": today - timedelta(days=30), "created_by": admin_user},
                )
                a_ext, _ = Assessment.objects.get_or_create(
                    subject=subj, batch=stu.batch, name="RGPV End-Sem", academic_year=ay,
                    defaults={"assessment_type": AssessmentType.EXTERNAL, "max_marks": Decimal("70.00"), "held_on": today - timedelta(days=10), "created_by": admin_user},
                )
                enr_obj, _ = StudentEnrollment.objects.get_or_create(
                    student=stu, subject=subj, attempt=1, defaults={"academic_year": ay}
                )
                Result.objects.get_or_create(enrollment=enr_obj, assessment=a_int, defaults={"marks_obtained": im, "entered_by": admin_user})
                Result.objects.get_or_create(enrollment=enr_obj, assessment=a_ext, defaults={"marks_obtained": em, "entered_by": admin_user})

            compute_semester_result(stu, semesters[sem_num], rule=rule)

            # Attendance (8 sessions)
            fac = faculties.get(f"FAC_{stu.branch.code}", faculties["FAC001"])
            present_target = 3 if is_risk_demo else 7
            for day_idx in range(1, 9):
                subj = sem_subjs[(day_idx - 1) % len(sem_subjs)]
                sess, _ = ClassSession.objects.get_or_create(
                    subject=subj, batch=stu.batch, date=today - timedelta(days=day_idx), start_time=time(10, 0),
                    defaults={"faculty": fac, "end_time": time(11, 0), "topic": f"Unit {day_idx} Lecture"},
                )
                AttendanceRecord.objects.get_or_create(
                    session=sess, student=stu,
                    defaults={"status": AttendanceStatus.PRESENT if day_idx <= present_target else AttendanceStatus.ABSENT, "marked_by": fac.user},
                )

            # Growth items
            for sname, lvl in [("Python", SkillLevel.ADVANCED), ("Django & DRF", SkillLevel.INTERMEDIATE), ("React & TypeScript", SkillLevel.INTERMEDIATE)]:
                StudentSkill.objects.get_or_create(student=stu, skill=skill_objs[sname], defaults={"level": lvl})
            if not stu.projects.exists():
                StudentProject.objects.create(
                    student=stu,
                    title="CampusIQ Smart Academic Platform",
                    description="Full-stack AI analytics and placement management portal.",
                    tech_stack="Python, Django, React, PostgreSQL",
                    started_on=today - timedelta(days=90),
                    completed_on=today - timedelta(days=15),
                )
            if i < 10 and not stu.certifications.exists():
                Certification.objects.create(
                    student=stu, title="AWS Certified Cloud Practitioner", issuer="Amazon Web Services",
                    issued_on=today - timedelta(days=45), verification_status=VerificationStatus.VERIFIED,
                    verified_by=fac.user, verified_at=timezone.now(),
                )
            if i < 6 and not stu.internships.exists():
                Internship.objects.create(
                    student=stu, company_name="TechNova Labs", role="Software Engineering Intern",
                    start_date=today - timedelta(days=140), end_date=today - timedelta(days=80),
                    verification_status=VerificationStatus.VERIFIED, verified_by=fac.user, verified_at=timezone.now(),
                )
            if i < 5:
                PlacementApplication.objects.get_or_create(
                    drive=drives[0], student=stu,
                    defaults={"status": ApplicationStatus.SELECTED if i < 3 else ApplicationStatus.SHORTLISTED, "status_updated_by": admin_user},
                )

        if showcase_students:
            recompute_rankings(triggered_by=admin_user)
            assess_students(showcase_students)

        total_students = Student.objects.count()
        self.stdout.write(self.style.SUCCESS(f"IIST CampusIQ seeded successfully! Total Students in DB: {total_students}"))
        self.stdout.write("")
        self.stdout.write(f"=== LOGIN CREDENTIALS (Default Password for ALL: {raw_password}) ===")
        self.stdout.write("  Student Tab -> Any Enrollment No. from 2024-2028 or 2025-2029 (e.g. 0818CL241105, 0818CS241001, 0818CS251001)")
        self.stdout.write("  Faculty Tab -> FAC001 (CSE & AIML) or FAC_CSE, FAC_AIML, FAC_IT, FAC_DS, FAC_EC, FAC_ECS, FAC_RAI, FAC_ME, FAC_CE")
        self.stdout.write("  Admin Tab   -> admin")
