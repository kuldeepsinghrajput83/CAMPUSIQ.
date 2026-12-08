from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("companies", views.CompanyViewSet, basename="company")
router.register("drives", views.DriveViewSet, basename="drive")
router.register("applications", views.ApplicationViewSet, basename="application")
urlpatterns = router.urls
