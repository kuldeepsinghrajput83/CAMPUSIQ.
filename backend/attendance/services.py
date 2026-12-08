from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from academics import services as acad
from accounts.access import faculty_assigned_to, faculty_assignments
from audit.services import log_action, notify, notify_many

from .models import AttendanceCorrection, AttendanceRecord, AttendanceStatus, ClassSession, CorrectionStatus

P, A, L = AttendanceStatus.PRESENT, AttendanceStatus.ABSENT, AttendanceStatus.APPROVED_LEAVE


def percentage(present, absent, leave):
    """Approved leave is excluded from the denominator unless ATTENDANCE_LEAVE_COUNTS_AS_PRESENT is true."""
    if settings.ATTENDANCE_LEAVE_COUNTS_AS_PRESENT:
        present += leave
    denom = present + absent
    return round(present * 100 / denom, 2) if denom else None


def _agg(qs, *group):
    base = qs.values(*group) if group else qs
    return base.annotate(
        total=Count("id"), present=Count("id", filter=Q(status=P)), absent=Count("id", filter=Q(status=A)),
        leave=Count("id", filter=Q(status=L)),
    ) if group else qs.aggregate(
        total=Count("id"), present=Count("id", filter=Q(status=P)), absent=Count("id", filter=Q(status=A)),
        leave=Count("id", filter=Q(status=L)),
    )


def _with_pct(d):
    d["percentage"] = percentage(d["present"], d["absent"], d["leave"])
    return d


def student_overall(student):
    return _with_pct(_agg(AttendanceRecord.objects.filter(student=student)))


def student_subject_wise(student):
    rows = _agg(AttendanceRecord.objects.filter(student=student), "session__subject_id", "session__subject__code", "session__subject__name")
    return [
        _with_pct({"subject_id": r["session__subject_id"], "subject_code": r["session__subject__code"],
                   "subject_name": r["session__subject__name"], **{k: r[k] for k in ("total", "present", "absent", "leave")}})
        for r in rows.order_by("session__subject__code")
    ]


def student_monthly(student, year=None):
    qs = AttendanceRecord.objects.filter(student=student)
    if year:
        qs = qs.filter(session__date__year=year)
    rows = qs.annotate(month=TruncMonth("session__date")).values("month").annotate(
        total=Count("id"), present=Count("id", filter=Q(status=P)), absent=Count("id", filter=Q(status=A)),
        leave=Count("id", filter=Q(status=L)),
    ).order_by("month")
    return [_with_pct({"month": r["month"].strftime("%Y-%m"), **{k: r[k] for k in ("total", "present", "absent", "leave")}}) for r in rows]


def student_daily(student, date_from=None, date_to=None):
    qs = AttendanceRecord.objects.filter(student=student)
    if date_from:
        qs = qs.filter(session__date__gte=date_from)
    if date_to:
        qs = qs.filter(session__date__lte=date_to)
    rows = _agg(qs, "session__date").order_by("-session__date")
    return [_with_pct({"date": r["session__date"], **{k: r[k] for k in ("total", "present", "absent", "leave")}}) for r in rows]


def subject_report(subject_id, batch_id, date_from=None, date_to=None):
    qs = AttendanceRecord.objects.filter(session__subject_id=subject_id, session__batch_id=batch_id)
    if date_from:
        qs = qs.filter(session__date__gte=date_from)
    if date_to:
        qs = qs.filter(session__date__lte=date_to)
    rows = _agg(qs, "student_id", "student__enrollment_no", "student__user__first_name", "student__user__last_name")
    out = []
    for r in rows.order_by("student__enrollment_no"):
        d = _with_pct({"student_id": r["student_id"], "enrollment_no": r["student__enrollment_no"],
                       "name": f'{r["student__user__first_name"]} {r["student__user__last_name"]}'.strip(),
                       **{k: r[k] for k in ("total", "present", "absent", "leave")}})
        d["below_threshold"] = d["percentage"] is not None and d["percentage"] < settings.ATTENDANCE_LOW_THRESHOLD
        out.append(d)
    return out


def branch_overview():
    rows = _agg(AttendanceRecord.objects.all(), "student__branch_id", "student__branch__name")
    return [_with_pct({"branch_id": r["student__branch_id"], "branch": r["student__branch__name"],
                       **{k: r[k] for k in ("total", "present", "absent", "leave")}}) for r in rows]


@transaction.atomic
def mark_session(actor, *, subject, batch, date, start_time, end_time, topic, records):
    if actor.role != "FACULTY":
        raise PermissionDenied("Only faculty can mark attendance.")
    assignment = faculty_assignments(actor).filter(subject=subject, batch=batch).order_by("-academic_year").first()
    if not assignment:
        raise PermissionDenied("You are not assigned to this subject/batch.")
    if date > timezone.localdate():
        raise ValidationError({"date": "Cannot mark attendance for a future date."})
    roster_ids = set(acad.roster(subject.id, batch.id, assignment.academic_year).values_list("student_id", flat=True))
    if not roster_ids:
        raise ValidationError({"detail": "No enrolled students for this subject/batch."})
    submitted = {r["student"]: r["status"] for r in records}
    if len(submitted) != len(records):
        raise ValidationError({"records": "Duplicate students in request."})
    extra, missing = set(submitted) - roster_ids, roster_ids - set(submitted)
    if extra or missing:
        raise ValidationError({"records": {"not_in_roster": sorted(extra), "missing": sorted(missing)}})
    try:
        with transaction.atomic():
            session = ClassSession.objects.create(
                subject=subject, batch=batch, faculty=actor.faculty_profile, date=date, start_time=start_time,
                end_time=end_time, topic=topic,
            )
    except IntegrityError:
        raise ValidationError({"detail": "A session already exists for this subject, batch, date and start time."})
    AttendanceRecord.objects.bulk_create([
        AttendanceRecord(session=session, student_id=sid, status=st, marked_by=actor) for sid, st in submitted.items()
    ])
    from accounts.models import Student
    absentees = Student.objects.filter(id__in=[s for s, st in submitted.items() if st == A]).select_related("user")
    notify_many([s.user for s in absentees], "Marked absent", f"{subject.code} on {date:%d %b %Y}.", "WARNING")
    log_action(actor, "ATTENDANCE_MARK", "ClassSession", session.id, {"students": len(submitted)})
    return session


@transaction.atomic
def update_session_records(actor, session, records):
    if actor.role == "FACULTY" and not faculty_assigned_to(actor, session.subject_id, session.batch_id):
        raise PermissionDenied("You are not assigned to this subject/batch.")
    existing = {r.student_id: r for r in session.records.all()}
    unknown = [r["student"] for r in records if r["student"] not in existing]
    if unknown:
        raise ValidationError({"records": {"not_in_session": unknown}})
    changed = 0
    for r in records:
        rec = existing[r["student"]]
        if rec.status != r["status"]:
            rec.status, rec.marked_by = r["status"], actor
            rec.save(update_fields=["status", "marked_by", "updated_at"])
            changed += 1
    log_action(actor, "ATTENDANCE_UPDATE", "ClassSession", session.id, {"changed": changed})
    return changed


@transaction.atomic
def request_correction(student_user, record_id, requested_status, reason):
    student = student_user.student_profile
    record = (AttendanceRecord.objects.select_related("session__subject", "session__faculty__user")
              .filter(id=record_id, student=student).first())
    if not record:
        raise NotFound("Attendance record not found.")
    if requested_status == record.status:
        raise ValidationError({"requested_status": "Requested status equals the current status."})
    age = (timezone.localdate() - record.session.date).days
    if age > settings.ATTENDANCE_CORRECTION_WINDOW_DAYS:
        raise ValidationError({"detail": f"Corrections must be requested within {settings.ATTENDANCE_CORRECTION_WINDOW_DAYS} days."})
    if record.corrections.filter(status=CorrectionStatus.PENDING).exists():
        raise ValidationError({"detail": "A correction request is already pending for this record."})
    c = AttendanceCorrection.objects.create(record=record, requested_by=student, requested_status=requested_status, reason=reason)
    notify(record.session.faculty.user, "Attendance correction request",
           f"{student.enrollment_no} requests {requested_status} for {record.session.subject.code} on {record.session.date:%d %b}.", "INFO")
    log_action(student_user, "CORRECTION_REQUEST", "AttendanceCorrection", c.id)
    return c


@transaction.atomic
def review_correction(actor, correction_id, decision, note=""):
    c = (AttendanceCorrection.objects.select_for_update(of=("self",))
         .select_related("record__session__subject", "requested_by__user").filter(id=correction_id).first())
    if not c:
        raise NotFound("Correction request not found.")
    s = c.record.session
    if actor.role == "FACULTY" and not faculty_assigned_to(actor, s.subject_id, s.batch_id):
        raise PermissionDenied("You are not assigned to this subject/batch.")
    if actor.role not in ("FACULTY", "ADMIN"):
        raise PermissionDenied()
    if c.status != CorrectionStatus.PENDING:
        raise ValidationError({"detail": "This request has already been reviewed."})
    if decision == "APPROVE":
        c.record.status, c.record.marked_by = c.requested_status, actor
        c.record.save(update_fields=["status", "marked_by", "updated_at"])
        c.status = CorrectionStatus.APPROVED
    else:
        c.status = CorrectionStatus.REJECTED
    c.reviewed_by, c.reviewed_at, c.review_note = actor, timezone.now(), note
    c.save()
    notify(c.requested_by.user, f"Attendance correction {c.status.lower()}",
           f"{s.subject.code} on {s.date:%d %b %Y}. {note}".strip(), "SUCCESS" if decision == "APPROVE" else "WARNING")
    log_action(actor, f"CORRECTION_{c.status}", "AttendanceCorrection", c.id)
    return c
