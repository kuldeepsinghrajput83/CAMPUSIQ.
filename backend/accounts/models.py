from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

ACADEMIC_YEAR_VALIDATOR = RegexValidator(r"^\d{4}-\d{2}$", "Use format YYYY-YY, e.g. 2025-26.")
PHONE_VALIDATOR = RegexValidator(r"^\+?\d{7,15}$", "Enter 7-15 digits, optional leading +.")


class Role(models.TextChoices):
    STUDENT = "STUDENT", "Student"
    FACULTY = "FACULTY", "Faculty"
    ADMIN = "ADMIN", "Admin"


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra):
        extra.setdefault("role", Role.ADMIN)
        return super().create_superuser(username, email, password, **extra)


class User(AbstractUser):
    role = models.CharField(max_length=10, choices=Role.choices, db_index=True)
    phone = models.CharField(max_length=16, blank=True, validators=[PHONE_VALIDATOR])
    must_change_password = models.BooleanField(default=False)

    objects = UserManager()

    class Meta:
        indexes = [models.Index(fields=["role", "is_active"])]
        constraints = [
            models.UniqueConstraint(Lower("email"), condition=~Q(email=""), name="uniq_user_email_ci"),
        ]

    def __str__(self):
        return f"{self.username} ({self.role})"


class StudentStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    GRADUATED = "GRADUATED", "Graduated"
    DETAINED = "DETAINED", "Detained"
    DROPPED = "DROPPED", "Dropped"


class Student(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student_profile")
    enrollment_no = models.CharField(max_length=30, unique=True)
    department = models.ForeignKey("academics.Department", on_delete=models.PROTECT, related_name="students")
    branch = models.ForeignKey("academics.Branch", on_delete=models.PROTECT, related_name="students")
    course = models.ForeignKey("academics.Course", on_delete=models.PROTECT, related_name="students")
    batch = models.ForeignKey("academics.Batch", on_delete=models.PROTECT, related_name="students")
    admission_year = models.PositiveSmallIntegerField(validators=[MinValueValidator(1990), MaxValueValidator(2100)])
    academic_year = models.CharField(max_length=7, validators=[ACADEMIC_YEAR_VALIDATOR])
    current_semester = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    status = models.CharField(max_length=10, choices=StudentStatus.choices, default=StudentStatus.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["branch", "status"]),
            models.Index(fields=["batch", "status"]),
            models.Index(fields=["department", "status"]),
            models.Index(fields=["admission_year"]),
            models.Index(fields=["current_semester"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(current_semester__gte=1, current_semester__lte=12), name="student_semester_range"
            ),
        ]

    def __str__(self):
        return self.enrollment_no

    @property
    def full_name(self):
        return self.user.get_full_name() or self.user.username


class Faculty(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="faculty_profile")
    employee_id = models.CharField(max_length=30, unique=True)
    department = models.ForeignKey("academics.Department", on_delete=models.PROTECT, related_name="faculty")
    designation = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "faculty"
        indexes = [models.Index(fields=["department"])]

    def __str__(self):
        return self.employee_id

    @property
    def full_name(self):
        return self.user.get_full_name() or self.user.username
