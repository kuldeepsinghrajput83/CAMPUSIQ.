from django.urls import path

from . import views

urlpatterns = [
    path("outbox/", views.OutboxListView.as_view(), name="email-outbox"),
    path("outbox/retry-failed/", views.RetryFailedView.as_view(), name="email-retry-failed"),
    path("test-email/", views.TestEmailView.as_view(), name="email-test"),
]
