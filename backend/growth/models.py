from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower


class VerificationStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    VERIFIED = "VERIFIED", "Verified"
    REJECTED = "REJECTED", "Rejected"


class SkillCategory(models.TextChoices):
    TECHNICAL = "TECHNICAL", "Technical"
    TOOL = "TOOL", "Tool / Platform"
    DOMAIN = "DOMAIN", "Domain"
    SOFT = "SOFT", "Soft skill"


class SkillLevel(models.IntegerChoices):
    BEGINNER = 1, "Beginner"
    INTERMEDIATE = 2, "Intermediate"
    ADVANCED = 3, "Advanced"
    EXPERT = 4, "Expert"


class Skill(models.Model):
    name = models.CharField(max_length=80)
    category = models.CharField(max_length=10, choices=SkillCategory.choices, default=SkillCategory.TECHNICAL)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Lower("name"), name="uniq_skill_name_ci")]

    def __str__(self):
        return self.name


class StudentSkill(models.Model):
    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="skills")
    skill = models.ForeignKey(Skill, on_delete=models.PROTECT, related_name="student_skills")
    level = models.PositiveSmallIntegerField(choices=SkillLevel.choices, default=SkillLevel.BEGINNER)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "skill"], name="uniq_student_skill")]
        indexes = [models.Index(fields=["student"]), models.Index(fields=["skill", "level"])]


class _Verifiable(models.Model):
    verification_status = models.CharField(max_length=10, choices=VerificationStatus.choices, default=VerificationStatus.PENDING)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    verified_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=300, blank=True)

    class Meta:
        abstract = True


class Certification(_Verifiable):
    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="certifications")
    title = models.CharField(max_length=150)
    issuer = models.CharField(max_length=120)
    issued_on = models.DateField()
    expires_on = models.DateField(null=True, blank=True)
    credential_id = models.CharField(max_length=80, blank=True)
    credential_url = models.URLField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-issued_on"]
        constraints = [
            models.CheckConstraint(condition=Q(expires_on__isnull=True) | Q(expires_on__gte=F("issued_on")), name="cert_expiry_after_issue"),
        ]
        indexes = [models.Index(fields=["student", "verification_status"]), models.Index(fields=["verification_status"])]


class StudentProject(models.Model):
    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="projects")
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=1000, blank=True)
    tech_stack = models.CharField(max_length=200, blank=True)
    repo_url = models.URLField(max_length=300, blank=True)
    started_on = models.DateField(null=True, blank=True)
    completed_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(started_on__isnull=True) | Q(completed_on__isnull=True) | Q(completed_on__gte=F("started_on")),
                name="project_end_after_start",
            ),
        ]
        indexes = [models.Index(fields=["student"])]


class Internship(_Verifiable):
    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="internships")
    company_name = models.CharField(max_length=120)
    role = models.CharField(max_length=120)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)  # null = ongoing
    description = models.TextField(max_length=1000, blank=True)
    certificate_url = models.URLField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.CheckConstraint(condition=Q(end_date__isnull=True) | Q(end_date__gte=F("start_date")), name="internship_end_after_start"),
        ]
        indexes = [models.Index(fields=["student", "verification_status"]), models.Index(fields=["verification_status"])]
