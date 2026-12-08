from django.conf import settings
from django.db import models
from django.db.models import Q


class AttendanceStatus(models.TextChoices):
    PRESENT = "PRESENT", "Present"
    ABSENT = "ABSENT", "Absent"
    APPROVED_LEAVE = "APPROVED_LEAVE", "Approved leave"


class CorrectionStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"


class ClassSession(models.Model):
    subject = models.ForeignKey("academics.Subject", on_delete=models.PROTECT, related_name="sessions")
    batch = models.ForeignKey("academics.Batch", on_delete=models.PROTECT, related_name="sessions")
    faculty = models.ForeignKey("accounts.Faculty", on_delete=models.PROTECT, related_name="sessions")
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField(null=True, blank=True)
    topic = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["subject", "batch", "date", "start_time"], name="uniq_class_session")]
        indexes = [models.Index(fields=["batch", "subject", "date"]), models.Index(fields=["faculty", "date"])]


class AttendanceRecord(models.Model):
    session = models.ForeignKey(ClassSession, on_delete=models.CASCADE, related_name="records")
    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="attendance_records")
    status = models.CharField(max_length=14, choices=AttendanceStatus.choices)
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["session", "student"], name="uniq_attendance_record")]
        indexes = [models.Index(fields=["student", "status"]), models.Index(fields=["student", "session"])]


class AttendanceCorrection(models.Model):
    record = models.ForeignKey(AttendanceRecord, on_delete=models.CASCADE, related_name="corrections")
    requested_by = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="attendance_corrections")
    requested_status = models.CharField(max_length=14, choices=AttendanceStatus.choices)
    reason = models.CharField(max_length=500)
    status = models.CharField(max_length=10, choices=CorrectionStatus.choices, default=CorrectionStatus.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["record"], condition=Q(status="PENDING"), name="uniq_pending_correction_per_record"),
        ]
        indexes = [models.Index(fields=["status", "-created_at"]), models.Index(fields=["requested_by", "status"])]
        ordering = ["-created_at"]
