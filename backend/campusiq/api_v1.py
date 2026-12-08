from django.urls import include, path

from .health import health

urlpatterns = [
    path("auth/", include("accounts.auth_urls")),
    path("students/", include("accounts.student_urls")),
    path("faculty/", include("accounts.faculty_urls")),
    path("academics/", include("academics.urls")),
    path("attendance/", include("attendance.urls")),
    path("rankings/", include("rankings.urls")),
    path("dashboard/", include("campusiq.dashboard")),
    path("growth/", include("growth.urls")),
    path("placements/", include("placements.urls")),
    path("analytics/", include("analytics.urls")),
    path("ai/", include("ai_engine.urls")),
    path("reports/", include("reports.urls")),
    path("messaging/", include("messaging.urls")),
    path("health/", health, name="health"),
    path("", include("audit.urls")),
]
