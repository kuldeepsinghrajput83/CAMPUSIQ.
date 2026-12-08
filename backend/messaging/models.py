from django.conf import settings
from django.db import models
from django.utils import timezone


class EmailKind(models.TextChoices):
    RESULT = "RESULT", "Exam result published"
    LOW_ATTENDANCE = "LOW_ATTENDANCE", "Low attendance"
    PLACEMENT = "PLACEMENT", "Placement update"
    RISK = "RISK", "At-risk student alert"
    TEST = "TEST", "Test message"


class EmailStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    SENT = "SENT", "Sent"
    FAILED = "FAILED", "Failed"


class EmailOutbox(models.Model):
    """Durable queue: rows are written in the same DB transaction as the business event, then delivered by the worker."""
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    to_email = models.EmailField()
    subject = models.CharField(max_length=200)
    body = models.TextField()
    kind = models.CharField(max_length=16, choices=EmailKind.choices)
    status = models.CharField(max_length=8, choices=EmailStatus.choices, default=EmailStatus.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    notification = models.ForeignKey("audit.Notification", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["status", "next_attempt_at"]), models.Index(fields=["kind", "-created_at"])]
