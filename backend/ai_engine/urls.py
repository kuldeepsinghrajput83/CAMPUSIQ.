from django.urls import path

from . import views

urlpatterns = [
    path("risk/me/", views.MyRiskView.as_view(), name="ai-risk-me"),
    path("risk/students/", views.RiskStudentsView.as_view(), name="ai-risk-students"),
    path("risk/students/<int:pk>/", views.StudentRiskView.as_view(), name="ai-risk-student"),
    path("risk/summary/", views.RiskSummaryView.as_view(), name="ai-risk-summary"),
    path("risk/scan/", views.RiskScanView.as_view(), name="ai-risk-scan"),
    path("readiness/me/", views.MyReadinessView.as_view(), name="ai-readiness-me"),
    path("readiness/students/<int:pk>/", views.StudentReadinessView.as_view(), name="ai-readiness-student"),
    path("readiness/summary/", views.ReadinessSummaryView.as_view(), name="ai-readiness-summary"),
    path("advisor/me/", views.MyAdvisorView.as_view(), name="ai-advisor-me"),
    path("models/", views.ModelStatusView.as_view(), name="ai-models"),
    path("models/train/", views.TrainView.as_view(), name="ai-train"),
]
