from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("sessions", views.SessionViewSet, basename="session")
router.register("corrections", views.CorrectionViewSet, basename="correction")

urlpatterns = [
    path("me/summary/", views.MyAttendanceSummaryView.as_view(), name="my-attendance-summary"),
    path("me/monthly/", views.MyAttendanceMonthlyView.as_view(), name="my-attendance-monthly"),
    path("me/daily/", views.MyAttendanceDailyView.as_view(), name="my-attendance-daily"),
    path("me/records/", views.MyAttendanceRecordsView.as_view(), name="my-attendance-records"),
    path("reports/subject/", views.SubjectReportView.as_view(), name="report-subject"),
    path("reports/student/<int:pk>/", views.StudentReportView.as_view(), name="report-student"),
    path("reports/overview/", views.OverviewReportView.as_view(), name="report-overview"),
] + router.urls
