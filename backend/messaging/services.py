import re
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from audit.models import Notification
from audit.services import notify

from .models import EmailKind, EmailOutbox, EmailStatus

RULES = [
    (re.compile(r"^Semester \d+ result published"), EmailKind.RESULT),
    (re.compile(r"^Placement update:"), EmailKind.PLACEMENT),
    (re.compile(r"^Low attendance alert"), EmailKind.LOW_ATTENDANCE),
    (re.compile(r"^At-risk alert"), EmailKind.RISK),
]


def classify(title):
    return next((kind for rx, kind in RULES if rx.match(title or "")), None)


def enabled_kinds():
    return {k.strip().upper() for k in getattr(settings, "EMAIL_NOTIFY_KINDS", [])}


def queue_for_notification(n):
    kind = classify(n.title)
    user = n.recipient
    if not kind or kind not in enabled_kinds() or not user.is_active or not user.email:
        return None
    name = user.first_name or user.username
    body = (f"Hello {name},\n\n{n.message}\n\nOpen CampusIQ: {settings.SITE_URL}\n\n"
            "— CampusIQ (automated message, please do not reply)")
    return EmailOutbox.objects.create(recipient=user, to_email=user.email, subject=f"[CampusIQ] {n.title}"[:200], body=body, kind=kind, notification=n)


def _deliver(row):
    send_mail(row.subject, row.body, settings.DEFAULT_FROM_EMAIL, [row.to_email], fail_silently=False)


def send_pending(limit=50):
    """Deliver due messages. Failures back off exponentially (2, 4, 8… minutes) and end as FAILED after EMAIL_MAX_ATTEMPTS."""
    sent = failed = 0
    max_attempts = int(getattr(settings, "EMAIL_MAX_ATTEMPTS", 5))
    with transaction.atomic():
        rows = list(EmailOutbox.objects.select_for_update(skip_locked=True)
                    .filter(status=EmailStatus.PENDING, next_attempt_at__lte=timezone.now()).order_by("id")[:limit])
        for row in rows:
            try:
                _deliver(row)
                row.status, row.sent_at, row.last_error = EmailStatus.SENT, timezone.now(), ""
                sent += 1
            except Exception as e:  # any transport error must never crash the worker
                row.attempts += 1
                row.last_error = f"{type(e).__name__}: {e}"[:300]
                if row.attempts >= max_attempts:
                    row.status = EmailStatus.FAILED
                    failed += 1
                else:
                    row.next_attempt_at = timezone.now() + timedelta(minutes=2 ** row.attempts)
            row.save(update_fields=["status", "sent_at", "last_error", "attempts", "next_attempt_at"])
    return {"sent": sent, "failed": failed, "attempted": len(rows)}


def send_sync_safely(row_id):
    try:
        row = EmailOutbox.objects.filter(pk=row_id, status=EmailStatus.PENDING).first()
        if row:
            send_pending(limit=1)
    except Exception:  # pragma: no cover - sync mode must never break the request
        pass


def queue_low_attendance_alerts(now=None):
    """Notify students whose subject attendance fell under the threshold (once per cooldown per subject)."""
    from attendance.models import AttendanceRecord
    from attendance.services import percentage

    now = now or timezone.now()
    cutoff = now - timedelta(days=int(getattr(settings, "LOW_ATTENDANCE_ALERT_COOLDOWN_DAYS", 7)))
    min_sessions = int(getattr(settings, "LOW_ATTENDANCE_MIN_SESSIONS", 4))
    rows = (AttendanceRecord.objects.filter(student__status="ACTIVE")
            .values("student__user_id", "session__subject__code", "session__subject__name")
            .annotate(total=Count("id"), p=Count("id", filter=Q(status="PRESENT")), a=Count("id", filter=Q(status="ABSENT")), l=Count("id", filter=Q(status="APPROVED_LEAVE"))))
    created = 0
    from accounts.models import User
    users = {u.pk: u for u in User.objects.filter(pk__in={r["student__user_id"] for r in rows})}
    for r in rows:
        pct = percentage(r["p"], r["a"], r["l"])
        if pct is None or r["total"] < min_sessions or pct >= settings.ATTENDANCE_LOW_THRESHOLD:
            continue
        title = f"Low attendance alert: {r['session__subject__code']}"
        if Notification.objects.filter(recipient_id=r["student__user_id"], title=title, created_at__gte=cutoff).exists():
            continue
        notify(users[r["student__user_id"]], title,
               f"Your attendance in {r['session__subject__name']} is {pct:.0f}%, below the required {settings.ATTENDANCE_LOW_THRESHOLD:.0f}%. "
               "Please attend upcoming classes or contact your faculty.", "WARNING")
        created += 1
    return created
