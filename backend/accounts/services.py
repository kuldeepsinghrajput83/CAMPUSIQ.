import csv
import io

from django.db import transaction
from rest_framework.exceptions import ValidationError

from academics.models import Batch, Branch, Course, Department
from audit.services import log_action

from .models import Role, Student, User
from .serializers import check_student_structure, generate_temp_password

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
REQUIRED = [
    "enrollment_no", "first_name", "email", "department_code", "branch_code", "course_code", "admission_year",
    "academic_year", "current_semester",
]
OPTIONAL = ["last_name", "phone", "password", "status"]


def import_students_csv(upload, actor, dry_run=False):
    if upload.size > MAX_BYTES:
        raise ValidationError({"file": "File too large (max 2 MB)."})
    try:
        text = upload.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValidationError({"file": "File must be UTF-8 encoded CSV."})
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        raise ValidationError({"file": f"Missing required columns: {', '.join(missing)}"})
    reader.fieldnames = headers

    from .serializers import StudentWriteSerializer  # local import: avoid cycles at module load

    depts = {d.code.lower(): d for d in Department.objects.all()}
    branches = {(b.department_id, b.code.lower()): b for b in Branch.objects.all()}
    courses = {c.code.lower(): c for c in Course.objects.all()}
    batches = {(b.course_id, b.branch_id, b.admission_year): b for b in Batch.objects.all()}

    seen_enroll, seen_email = set(), set()
    errors, created = [], []
    total = 0
    for idx, raw in enumerate(reader, start=2):  # row 1 = header
        total += 1
        if total > MAX_ROWS:
            raise ValidationError({"file": f"Too many rows (max {MAX_ROWS})."})
        row = {k: (v or "").strip() for k, v in raw.items() if k}
        errs = {}

        dept = depts.get(row["department_code"].lower())
        course = courses.get(row["course_code"].lower())
        branch = branches.get((dept.id, row["branch_code"].lower())) if dept else None
        if not dept:
            errs["department_code"] = ["Unknown department code."]
        if not course:
            errs["course_code"] = ["Unknown course code."]
        if dept and not branch:
            errs["branch_code"] = ["Unknown branch code for this department."]
        try:
            year = int(row["admission_year"])
            sem = int(row["current_semester"])
        except ValueError:
            errs["admission_year/current_semester"] = ["Must be integers."]
            year = sem = None
        batch = batches.get((course.id, branch.id, year)) if course and branch and year else None
        if course and branch and year and not batch:
            errs["admission_year"] = ["No batch exists for this course, branch and admission year."]

        key = row["enrollment_no"].lower()
        if key in seen_enroll:
            errs["enrollment_no"] = ["Duplicate enrollment_no within the file."]
        email_key = row["email"].lower()
        if email_key in seen_email:
            errs["email"] = ["Duplicate email within the file."]

        if not errs and dept and branch and course and batch:
            structural = check_student_structure(dept, branch, course, batch, year, sem)
            errs.update({k: [v] for k, v in structural.items()})

        if not errs:
            ser = StudentWriteSerializer(data={
                "enrollment_no": row["enrollment_no"], "first_name": row["first_name"],
                "last_name": row.get("last_name", ""), "email": row["email"], "phone": row.get("phone", ""),
                "department": dept.id, "branch": branch.id, "course": course.id, "batch": batch.id,
                "admission_year": year, "academic_year": row["academic_year"], "current_semester": sem,
                "status": row.get("status") or "ACTIVE",
                **({"password": row["password"]} if row.get("password") else {}),
            })
            if not ser.is_valid():
                errs.update({k: [str(e) for e in v] for k, v in ser.errors.items()})

        if errs:
            errors.append({"row": idx, "enrollment_no": row["enrollment_no"], "errors": errs})
            continue

        seen_enroll.add(key)
        seen_email.add(email_key)
        if dry_run:
            created.append({"row": idx, "enrollment_no": row["enrollment_no"]})
            continue
        temp = None if row.get("password") else generate_temp_password()
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    username=row["enrollment_no"], email=row["email"].lower(),
                    password=row.get("password") or temp, role=Role.STUDENT, first_name=row["first_name"],
                    last_name=row.get("last_name", ""), phone=row.get("phone", ""), must_change_password=bool(temp),
                )
                Student.objects.create(
                    user=user, enrollment_no=row["enrollment_no"], department=dept, branch=branch, course=course,
                    batch=batch, admission_year=year, academic_year=row["academic_year"], current_semester=sem,
                    status=row.get("status") or "ACTIVE",
                )
        except Exception:  # row-level isolation; never abort the whole file on one DB failure
            errors.append({"row": idx, "enrollment_no": row["enrollment_no"], "errors": {"__all__": ["Database rejected this row."]}})
            continue
        created.append({"row": idx, "enrollment_no": row["enrollment_no"], **({"temp_password": temp} if temp else {})})

    if not dry_run:
        log_action(actor, "STUDENT_BULK_IMPORT", "Student", "", {"rows": total, "created": len(created), "failed": len(errors)})
    return {"dry_run": dry_run, "total_rows": total, "created": len(created), "failed": len(errors),
            "created_students": created, "errors": errors}
