from django.urls import path

from . import views

urlpatterns = [
    path("overview/", views.OverviewView.as_view(), name="analytics-overview"),
    path("departments/", views.DepartmentStatsView.as_view(), name="analytics-departments"),
    path("branches/", views.BranchStatsView.as_view(), name="analytics-branches"),
    path("package-distribution/", views.PackageDistributionView.as_view(), name="analytics-packages"),
    path("cgpa-vs-placement/", views.CgpaVsPlacementView.as_view(), name="analytics-cgpa-placement"),
    path("attendance-vs-cgpa/", views.AttendanceVsCgpaView.as_view(), name="analytics-attendance-cgpa"),
    path("semester-trends/", views.SemesterTrendsView.as_view(), name="analytics-semester-trends"),
]
