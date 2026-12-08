from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from accounts.models import ACADEMIC_YEAR_VALIDATOR


class Department(models.Model):
    name = models.CharField(max_length=120, unique=True)
    code = models.CharField(max_length=10, unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.code


class Branch(models.Model):
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="branches")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=10)

    class Meta:
        verbose_name_plural = "branches"
        constraints = [
            models.UniqueConstraint(fields=["department", "code"], name="uniq_branch_code_per_dept"),
            models.UniqueConstraint(fields=["department", "name"], name="uniq_branch_name_per_dept"),
        ]

    def __str__(self):
        return self.code


class Course(models.Model):
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="courses")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=10, unique=True)
    duration_semesters = models.PositiveSmallIntegerField(default=8, validators=[MinValueValidator(1), MaxValueValidator(12)])

    def __str__(self):
        return self.code


class Batch(models.Model):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="batches")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="batches")
    admission_year = models.PositiveSmallIntegerField(validators=[MinValueValidator(1990), MaxValueValidator(2100)])
    name = models.CharField(max_length=60)

    class Meta:
        verbose_name_plural = "batches"
        constraints = [models.UniqueConstraint(fields=["course", "branch", "admission_year"], name="uniq_batch")]

    def __str__(self):
        return self.name


class Semester(models.Model):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="semesters")
    number = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    name = models.CharField(max_length=40)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["course", "number"], name="uniq_semester_per_course")]
        ordering = ["course_id", "number"]

    def __str__(self):
        return f"{self.course_id}-S{self.number}"


class Subject(models.Model):
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=150)
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT, related_name="subjects")
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.PROTECT, related_name="subjects")  # null = common
    credits = models.DecimalField(max_digits=4, decimal_places=1, validators=[MinValueValidator(Decimal("0.5"))])
    internal_max_marks = models.PositiveSmallIntegerField(default=0)
    external_max_marks = models.PositiveSmallIntegerField(default=0)
    internal_pass_marks = models.PositiveSmallIntegerField(default=0)
    external_pass_marks = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["code", "semester"], name="uniq_subject_code_per_semester"),
            models.CheckConstraint(condition=Q(internal_pass_marks__lte=F("internal_max_marks")), name="subj_internal_pass_le_max"),
            models.CheckConstraint(condition=Q(external_pass_marks__lte=F("external_max_marks")), name="subj_external_pass_le_max"),
            models.CheckConstraint(condition=Q(internal_max_marks__gt=0) | Q(external_max_marks__gt=0), name="subj_has_marks"),
        ]
        indexes = [models.Index(fields=["semester", "is_active"])]

    def __str__(self):
        return self.code


def validate_bands(value):
    if not isinstance(value, list) or not value:
        raise ValidationError("bands must be a non-empty list.")
    seen = set()
    for b in value:
        if not isinstance(b, dict) or set(b) != {"min_percent", "grade", "points"}:
            raise ValidationError("Each band needs exactly: min_percent, grade, points.")
        try:
            mp, pts = Decimal(str(b["min_percent"])), Decimal(str(b["points"]))
        except InvalidOperation:
            raise ValidationError("min_percent and points must be numbers.")
        if not (0 <= mp <= 100) or pts < 0:
            raise ValidationError("min_percent must be 0-100 and points >= 0.")
        if not isinstance(b["grade"], str) or not b["grade"].strip():
            raise ValidationError("grade must be a non-empty string.")
        if mp in seen:
            raise ValidationError("Duplicate min_percent in bands.")
        seen.add(mp)


class GradingRule(models.Model):
    class CgpaMethod(models.TextChoices):
        CREDIT_WEIGHTED = "CREDIT_WEIGHTED", "Credit weighted across all subjects"
        AVERAGE_OF_SGPA = "AVERAGE_OF_SGPA", "Simple average of semester SGPAs"

    name = models.CharField(max_length=100, unique=True)
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.CASCADE, related_name="grading_rules")  # null = global
    is_active = models.BooleanField(default=True)
    scale_max = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("10"))
    pass_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("35"),
                                          validators=[MinValueValidator(0), MaxValueValidator(100)])
    fail_grade = models.CharField(max_length=4, default="F")
    fail_grade_points = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(0)])
    bands = models.JSONField(default=list, validators=[validate_bands])
    cgpa_method = models.CharField(max_length=20, choices=CgpaMethod.choices, default=CgpaMethod.CREDIT_WEIGHTED)
    decimal_places = models.PositiveSmallIntegerField(default=2, validators=[MinValueValidator(1), MaxValueValidator(4)])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["course"], condition=Q(is_active=True), name="uniq_active_rule_per_course"),
            models.UniqueConstraint(fields=["is_active"], condition=Q(is_active=True, course__isnull=True), name="uniq_active_global_rule"),
        ]

    def __str__(self):
        return self.name


class FacultyAssignment(models.Model):
    faculty = models.ForeignKey("accounts.Faculty", on_delete=models.CASCADE, related_name="assignments")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="assignments")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="assignments")
    academic_year = models.CharField(max_length=7, validators=[ACADEMIC_YEAR_VALIDATOR])
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["faculty", "subject", "batch", "academic_year"], name="uniq_faculty_assignment")]
        indexes = [models.Index(fields=["batch", "is_active"]), models.Index(fields=["subject", "batch"])]


class EnrollmentStatus(models.TextChoices):
    ENROLLED = "ENROLLED", "Enrolled"
    COMPLETED = "COMPLETED", "Completed"
    DROPPED = "DROPPED", "Dropped"


class StudentEnrollment(models.Model):
    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="enrollments")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="enrollments")
    academic_year = models.CharField(max_length=7, validators=[ACADEMIC_YEAR_VALIDATOR])
    attempt = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    status = models.CharField(max_length=10, choices=EnrollmentStatus.choices, default=EnrollmentStatus.ENROLLED)
    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "subject", "attempt"], name="uniq_enrollment_attempt")]
        indexes = [models.Index(fields=["subject", "academic_year"]), models.Index(fields=["student", "status"])]


class AssessmentType(models.TextChoices):
    INTERNAL = "INTERNAL", "Internal"
    EXTERNAL = "EXTERNAL", "External"


class Assessment(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="assessments")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="assessments")
    name = models.CharField(max_length=80)
    assessment_type = models.CharField(max_length=8, choices=AssessmentType.choices)
    max_marks = models.DecimalField(max_digits=6, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    academic_year = models.CharField(max_length=7, validators=[ACADEMIC_YEAR_VALIDATOR])
    held_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["subject", "batch", "name", "academic_year"], name="uniq_assessment"),
            models.CheckConstraint(condition=Q(max_marks__gt=0), name="assessment_max_positive"),
        ]
        indexes = [models.Index(fields=["subject", "batch", "academic_year"])]


class Result(models.Model):
    enrollment = models.ForeignKey(StudentEnrollment, on_delete=models.CASCADE, related_name="results")
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="results")
    marks_obtained = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0"))
    is_absent = models.BooleanField(default=False)
    remarks = models.CharField(max_length=200, blank=True)
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "assessment"], name="uniq_result"),
            models.CheckConstraint(condition=Q(marks_obtained__gte=0), name="result_marks_nonneg"),
        ]
        indexes = [models.Index(fields=["assessment"])]


class SemesterResult(models.Model):
    class Outcome(models.TextChoices):
        PASS = "PASS"
        FAIL = "FAIL"

    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="semester_results")
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT, related_name="results")
    academic_year = models.CharField(max_length=7)
    sgpa = models.DecimalField(max_digits=6, decimal_places=4)
    cgpa = models.DecimalField(max_digits=6, decimal_places=4)  # cumulative through this semester
    total_credits = models.DecimalField(max_digits=6, decimal_places=1)
    earned_credits = models.DecimalField(max_digits=6, decimal_places=1)
    credit_points = models.DecimalField(max_digits=8, decimal_places=2)
    backlog_count = models.PositiveSmallIntegerField(default=0)
    outcome = models.CharField(max_length=4, choices=Outcome.choices)
    grading_rule = models.ForeignKey(GradingRule, null=True, on_delete=models.SET_NULL, related_name="+")
    computed_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "semester"], name="uniq_semester_result")]
        indexes = [models.Index(fields=["semester", "sgpa"]), models.Index(fields=["student"])]


class Backlog(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE"
        CLEARED = "CLEARED"

    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="backlogs")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="backlogs")
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    failed_academic_year = models.CharField(max_length=7)
    cleared_academic_year = models.CharField(max_length=7, blank=True)
    cleared_on = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "subject"], name="uniq_backlog")]
        indexes = [models.Index(fields=["student", "status"])]
