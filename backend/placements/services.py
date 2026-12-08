"""Auto-eligibility engine + application workflow. CGPA and backlogs always come from Part 1 data."""
from collections import defaultdict

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from academics.models import Backlog, SemesterResult
from accounts.access import assigned_students_qs
from audit.services import log_action, notify

from .models import ApplicationStatus as S, DriveStatus, PlacementApplication

TRANSITIONS = {
    S.APPLIED: {S.SHORTLISTED, S.REJECTED},
    S.SHORTLISTED: {S.INTERVIEW, S.REJECTED},
    S.INTERVIEW: {S.SELECTED, S.REJECTED},
    S.SELECTED: set(),
    S.REJECTED: set(),
}
NOTIFY_ON = {S.SHORTLISTED: "shortlisted", S.INTERVIEW: "invited to interview", S.SELECTED: "selected", S.REJECTED: "not selected"}


def bulk_student_metrics(student_ids):
    """{student_id: {'cgpa': float|None, 'backlogs': int}} using Part 1 results/backlogs (2 queries)."""
    ids = list(student_ids)
    cg = {}
    for sid, cgpa in SemesterResult.objects.filter(student_id__in=ids).order_by("semester__number").values_list("student_id", "cgpa"):
        cg[sid] = float(cgpa)  # ascending semester => last write is latest
    bl = defaultdict(int)
    for sid in Backlog.objects.filter(student_id__in=ids, status=Backlog.Status.ACTIVE).values_list("student_id", flat=True):
        bl[sid] += 1
    return {sid: {"cgpa": cg.get(sid), "backlogs": bl.get(sid, 0)} for sid in ids}


def check_eligibility(student, drive, metrics=None, now=None):
    now = now or timezone.now()
    m = metrics or bulk_student_metrics([student.id])[student.id]
    cgpa, backlogs = m["cgpa"], m["backlogs"]
    branch_ids = [b.id for b in drive.allowed_branches.all()]
    min_cgpa = float(drive.min_cgpa)
    rules = [
        ("student_active", student.status == "ACTIVE", "Your student status is active." if student.status == "ACTIVE" else f"Student status is {student.status}."),
        ("drive_open", drive.status == DriveStatus.OPEN, "Drive is open." if drive.status == DriveStatus.OPEN else "Drive is not open for applications."),
        ("deadline", now <= drive.deadline, "Before the deadline." if now <= drive.deadline else "Application deadline has passed."),
        ("cgpa", min_cgpa <= 0 or (cgpa is not None and cgpa >= min_cgpa),
         f"CGPA {cgpa:.2f} meets the minimum {min_cgpa:.2f}." if cgpa is not None and cgpa >= min_cgpa else
         ("No published CGPA yet; minimum is %.2f." % min_cgpa if cgpa is None else f"CGPA {cgpa:.2f} is below the minimum {min_cgpa:.2f}.")),
        ("backlogs", backlogs <= drive.max_backlogs,
         f"{backlogs} active backlog(s); allowed up to {drive.max_backlogs}." if backlogs <= drive.max_backlogs else f"{backlogs} active backlog(s); at most {drive.max_backlogs} allowed."),
        ("branch", not branch_ids or student.branch_id in branch_ids,
         "Your branch is eligible." if not branch_ids or student.branch_id in branch_ids else "Your branch is not eligible for this drive."),
        ("department", drive.department_id is None or drive.department_id == student.department_id,
         "Your department is eligible." if drive.department_id in (None, student.department_id) else "Your department is not eligible for this drive."),
    ]
    return {
        "eligible": all(r[1] for r in rules),
        "cgpa": cgpa, "active_backlogs": backlogs,
        "reasons": [{"code": c, "passed": p, "message": msg} for c, p, msg in rules],
    }


@transaction.atomic
def apply_to_drive(student, drive):
    elig = check_eligibility(student, drive)
    if not elig["eligible"]:
        failed = [r["message"] for r in elig["reasons"] if not r["passed"]]
        raise ValidationError({"detail": "You are not eligible for this drive.", "reasons": failed})
    try:
        with transaction.atomic():
            app = PlacementApplication.objects.create(
                drive=drive, student=student,
                eligibility_snapshot={"cgpa": elig["cgpa"], "active_backlogs": elig["active_backlogs"], "checked_at": timezone.now().isoformat()},
            )
    except IntegrityError:
        raise ValidationError({"detail": "You have already applied to this drive."})
    notify(student.user, "Application submitted", f"{drive.company.name} — {drive.title}.", "SUCCESS")
    log_action(student.user, "PLACEMENT_APPLY", "PlacementDrive", drive.id)
    return app


def applications_scope(user):
    qs = PlacementApplication.objects.select_related("drive__company", "student__user", "student__branch")
    if user.role == "ADMIN":
        return qs
    if user.role == "FACULTY":
        return qs.filter(student__in=assigned_students_qs(user).values("pk"))
    if user.role == "STUDENT":
        return qs.filter(student__user=user)
    return qs.none()


@transaction.atomic
def bulk_update_status(actor, application_ids, new_status, remarks="", drive=None):
    if actor.role not in ("FACULTY", "ADMIN"):
        raise PermissionDenied()
    ids = list(dict.fromkeys(application_ids))
    qs = applications_scope(actor).filter(id__in=ids)
    if drive is not None:
        qs = qs.filter(drive=drive)
    apps = {a.id: a for a in qs.select_for_update(of=("self",))}
    errors = [{"application": i, "error": "Not found."} for i in ids if i not in apps]
    errors += [
        {"application": a.id, "error": f"Cannot move {a.status} → {new_status}."}
        for a in apps.values() if new_status not in TRANSITIONS[a.status]
    ]
    if errors:
        raise ValidationError({"applications": errors})
    now = timezone.now()
    for a in apps.values():
        a.status, a.remarks, a.status_updated_by, a.updated_at = new_status, remarks or a.remarks, actor, now
        a.save(update_fields=["status", "remarks", "status_updated_by", "updated_at"])
        notify(a.student.user, f"Placement update: {NOTIFY_ON[new_status]}", f"{a.drive.company.name} — {a.drive.title}. {remarks}".strip(),
               "SUCCESS" if new_status in (S.SHORTLISTED, S.INTERVIEW, S.SELECTED) else "INFO")
    log_action(actor, "PLACEMENT_STATUS_UPDATE", "PlacementApplication", ",".join(map(str, apps)), {"status": new_status, "count": len(apps)})
    return len(apps)
