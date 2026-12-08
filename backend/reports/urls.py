from django.urls import path

from .views import MyReportView, StudentReportView

urlpatterns = [
    path("me/transcript/", MyReportView.as_view(kind="transcript"), name="report-my-transcript"),
    path("me/resume/", MyReportView.as_view(kind="resume"), name="report-my-resume"),
    path("students/<int:pk>/transcript/", StudentReportView.as_view(kind="transcript"), name="report-student-transcript"),
    path("students/<int:pk>/resume/", StudentReportView.as_view(kind="resume"), name="report-student-resume"),
]
