from django.db import models
from django.db.models import Q


class RiskLevel(models.TextChoices):
    LOW = "LOW", "Low"
    MEDIUM = "MEDIUM", "Medium"
    HIGH = "HIGH", "High"


class TrainedModel(models.Model):
    """scikit-learn pipeline trained by this application and stored as a joblib blob (trusted source: our own trainer)."""

    class Name(models.TextChoices):
        RISK = "RISK", "At-risk predictor"
        READINESS = "READINESS", "Placement readiness"

    name = models.CharField(max_length=12, choices=Name.choices)
    algorithm = models.CharField(max_length=12)
    version = models.PositiveIntegerField()
    feature_names = models.JSONField(default=list)
    n_samples = models.PositiveIntegerField()
    n_positive = models.PositiveIntegerField()
    metrics = models.JSONField(default=dict)
    blob = models.BinaryField()
    is_active = models.BooleanField(default=True)
    trained_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-trained_at"]
        constraints = [
            models.UniqueConstraint(fields=["name", "version"], name="uniq_model_version"),
            models.UniqueConstraint(fields=["name"], condition=Q(is_active=True), name="uniq_active_model_per_name"),
        ]


class RiskAssessment(models.Model):
    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="risk_assessments")
    level = models.CharField(max_length=6, choices=RiskLevel.choices)
    probability = models.DecimalField(max_digits=5, decimal_places=4)
    rule_probability = models.DecimalField(max_digits=5, decimal_places=4)
    ml_probability = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    factors = models.JSONField(default=list)
    features = models.JSONField(default=dict)
    model = models.ForeignKey(TrainedModel, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    computed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-computed_at", "-id"]
        indexes = [models.Index(fields=["student", "-computed_at"]), models.Index(fields=["level", "-computed_at"])]


class AdvisorPlan(models.Model):
    class Source(models.TextChoices):
        LLM = "LLM", "LLM"
        FALLBACK = "FALLBACK", "Rule-based"

    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="advisor_plans")
    source = models.CharField(max_length=8, choices=Source.choices)
    plan = models.JSONField()
    fallback_reason = models.CharField(max_length=200, blank=True)
    llm_model = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["student", "-created_at"])]
