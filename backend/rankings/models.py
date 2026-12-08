from django.conf import settings
from django.db import models


class RankScope(models.TextChoices):
    COLLEGE = "COLLEGE", "College"
    BRANCH = "BRANCH", "Branch"
    YEAR = "YEAR", "Year"
    SEMESTER = "SEMESTER", "Semester"


class RankingRun(models.Model):
    triggered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    scopes = models.JSONField(default=list)
    student_count = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-started_at"]


class RankHistory(models.Model):
    run = models.ForeignKey(RankingRun, on_delete=models.CASCADE, related_name="rows")
    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="rank_history")
    scope = models.CharField(max_length=10, choices=RankScope.choices)
    scope_key = models.CharField(max_length=40)  # 'all' | branch id | year of study | semester id
    semester = models.ForeignKey("academics.Semester", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    rank = models.PositiveIntegerField()
    group_size = models.PositiveIntegerField()
    score = models.DecimalField(max_digits=6, decimal_places=4)  # CGPA (or SGPA for SEMESTER scope)
    group_avg = models.DecimalField(max_digits=6, decimal_places=4)
    percentile = models.DecimalField(max_digits=5, decimal_places=2)
    is_tied = models.BooleanField(default=False)
    is_current = models.BooleanField(default=True)
    computed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "student", "scope", "scope_key"], name="uniq_rank_row")]
        indexes = [
            models.Index(fields=["student", "scope", "is_current"]),
            models.Index(fields=["scope", "scope_key", "is_current", "rank"]),
        ]
