from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("departments", views.DepartmentViewSet, basename="department")
router.register("branches", views.BranchViewSet, basename="branch")
router.register("courses", views.CourseViewSet, basename="course")
router.register("batches", views.BatchViewSet, basename="batch")
router.register("semesters", views.SemesterViewSet, basename="semester")
router.register("subjects", views.SubjectViewSet, basename="subject")
router.register("grading-rules", views.GradingRuleViewSet, basename="grading-rule")
router.register("assignments", views.FacultyAssignmentViewSet, basename="assignment")
router.register("enrollments", views.EnrollmentViewSet, basename="enrollment")
router.register("assessments", views.AssessmentViewSet, basename="assessment")

urlpatterns = [
    path("results/bulk/", views.BulkResultView.as_view(), name="results-bulk"),
    path("me/results/", views.MyResultsView.as_view(), name="my-results"),
    path("me/backlogs/", views.MyBacklogsView.as_view(), name="my-backlogs"),
    path("students/<int:pk>/transcript/", views.StudentTranscriptView.as_view(), name="student-transcript"),
    path("backlogs/", views.BacklogListView.as_view(), name="backlogs"),
    path("semester-results/compute/", views.ComputeSemesterResultsView.as_view(), name="semester-compute"),
] + router.urls
