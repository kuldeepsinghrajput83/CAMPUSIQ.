from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("skills", views.SkillViewSet, basename="skill")
router.register("my-skills", views.MySkillViewSet, basename="my-skill")
router.register("projects", views.ProjectViewSet, basename="project")
router.register("certifications", views.CertificationViewSet, basename="certification")
router.register("internships", views.InternshipViewSet, basename="internship")

urlpatterns = [
    path("profile/", views.MyProfileView.as_view(), name="growth-profile"),
    path("score/", views.MyScoreView.as_view(), name="growth-score"),
    path("students/<int:pk>/profile/", views.StudentProfileView.as_view(), name="growth-student-profile"),
    path("students/<int:pk>/score/", views.StudentScoreView.as_view(), name="growth-student-score"),
    path("verifications/", views.VerificationQueueView.as_view(), name="growth-verifications"),
] + router.urls
