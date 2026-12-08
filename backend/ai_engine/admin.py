from django.contrib import admin

from .models import AdvisorPlan, RiskAssessment, TrainedModel


@admin.register(TrainedModel)
class TrainedModelAdmin(admin.ModelAdmin):
    list_display = ("name", "version", "algorithm", "n_samples", "is_active", "trained_at")
    exclude = ("blob",)


admin.site.register(RiskAssessment)
admin.site.register(AdvisorPlan)
