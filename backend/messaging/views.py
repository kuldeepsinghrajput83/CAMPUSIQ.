from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Count
from rest_framework.exceptions import ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdmin
from audit.services import log_action

from .models import EmailOutbox, EmailStatus


class OutboxListView(ListAPIView):
    permission_classes = [IsAdmin]

    def get_queryset(self):
        qs = EmailOutbox.objects.all()
        st = self.request.query_params.get("status")
        if st:
            if st not in EmailStatus.values:
                raise ValidationError({"status": "Invalid status."})
            qs = qs.filter(status=st)
        return qs

    def list(self, request, *a, **kw):
        page = self.paginate_queryset(self.get_queryset())
        data = [{"id": e.id, "to": e.to_email, "kind": e.kind, "subject": e.subject, "status": e.status, "attempts": e.attempts,
                 "last_error": e.last_error, "created_at": e.created_at, "sent_at": e.sent_at} for e in page]
        resp = self.get_paginated_response(data)
        resp.data["counts"] = dict(EmailOutbox.objects.values_list("status").annotate(n=Count("id")))
        return resp


class RetryFailedView(APIView):
    permission_classes = [IsAdmin]

    def post(self, request):
        n = EmailOutbox.objects.filter(status=EmailStatus.FAILED).update(status=EmailStatus.PENDING, attempts=0, last_error="")
        log_action(request.user, "EMAIL_RETRY_FAILED", "EmailOutbox", "", {"count": n}, request)
        return Response({"requeued": n})


class TestEmailView(APIView):
    """Sends one message to the admin's own address to verify SMTP settings."""
    permission_classes = [IsAdmin]

    def post(self, request):
        if not request.user.email:
            raise ValidationError({"detail": "Your account has no email address."})
        try:
            send_mail("[CampusIQ] Test email", "Email delivery is configured correctly.", settings.DEFAULT_FROM_EMAIL, [request.user.email], fail_silently=False)
        except Exception as e:
            raise ValidationError({"detail": f"Sending failed: {type(e).__name__}"})
        return Response({"sent_to": request.user.email, "backend": settings.EMAIL_BACKEND.rsplit(".", 2)[-2]})
