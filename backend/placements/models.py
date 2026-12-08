from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from accounts.models import ACADEMIC_YEAR_VALIDATOR


class Company(models.Model):
    name = models.CharField(max_length=120)
    website = models.URLField(blank=True)
    industry = models.CharField(max_length=80, blank=True)
    description = models.TextField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "companies"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Lower("name"), name="uniq_company_name_ci")]

    def __str__(self):
        return self.name


class DriveStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    OPEN = "OPEN", "Open"
    CLOSED = "CLOSED", "Closed"


class PlacementDrive(models.Model):
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="drives")
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=2000, blank=True)
    package_lpa = models.DecimalField(max_digits=6, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    min_cgpa = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(0), MaxValueValidator(10)])
    max_backlogs = models.PositiveSmallIntegerField(default=0)
    allowed_branches = models.ManyToManyField("academics.Branch", blank=True, related_name="placement_drives")  # empty = all
    department = models.ForeignKey("academics.Department", null=True, blank=True, on_delete=models.PROTECT, related_name="placement_drives")
    academic_year = models.CharField(max_length=7, validators=[ACADEMIC_YEAR_VALIDATOR])
    deadline = models.DateTimeField()
    status = models.CharField(max_length=8, choices=DriveStatus.choices, default=DriveStatus.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-deadline"]
        constraints = [models.CheckConstraint(condition=Q(package_lpa__gt=0), name="drive_package_positive")]
        indexes = [models.Index(fields=["status", "deadline"]), models.Index(fields=["academic_year"])]

    def __str__(self):
        return f"{self.company_id}:{self.title}"


class ApplicationStatus(models.TextChoices):
    APPLIED = "APPLIED", "Applied"
    SHORTLISTED = "SHORTLISTED", "Shortlisted"
    INTERVIEW = "INTERVIEW", "Interview"
    SELECTED = "SELECTED", "Selected"
    REJECTED = "REJECTED", "Rejected"


class PlacementApplication(models.Model):
    drive = models.ForeignKey(PlacementDrive, on_delete=models.CASCADE, related_name="applications")
    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="placement_applications")
    status = models.CharField(max_length=12, choices=ApplicationStatus.choices, default=ApplicationStatus.APPLIED)
    remarks = models.CharField(max_length=300, blank=True)
    eligibility_snapshot = models.JSONField(default=dict, blank=True)
    status_updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    applied_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["drive", "student"], name="uniq_application")]
        indexes = [models.Index(fields=["student", "status"]), models.Index(fields=["drive", "status"])]
