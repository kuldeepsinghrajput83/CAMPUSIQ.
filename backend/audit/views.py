from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdmin
from campusiq.utils import get_bool, get_date, get_int

from .models import AuditLog, Notification
from .serializers import AuditLogSerializer, NotificationSerializer


class NotificationListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer

    def get_queryset(self):
        qs = Notification.objects.filter(recipient=self.request.user)
        if get_bool(self.request.query_params.get("unread", "false")):
            qs = qs.filter(is_read=False)
        return qs

    def list(self, request, *a, **kw):
        response = super().list(request, *a, **kw)
        response.data["unread_count"] = Notification.objects.filter(recipient=request.user, is_read=False).count()
        return response


class NotificationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        n = generics.get_object_or_404(Notification, pk=pk, recipient=request.user)
        if not n.is_read:
            n.is_read = True
            n.save(update_fields=["is_read"])
        return Response(NotificationSerializer(n).data)


class NotificationReadAllView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        n = Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
        return Response({"marked_read": n})


class AuditLogListView(generics.ListAPIView):
    permission_classes = [IsAdmin]
    serializer_class = AuditLogSerializer

    def get_queryset(self):
        qs = AuditLog.objects.select_related("actor")
        p = self.request.query_params
        if p.get("action"):
            qs = qs.filter(action=p["action"])
        if p.get("entity_type"):
            qs = qs.filter(entity_type=p["entity_type"])
        actor = get_int(self.request, "actor")
        if actor is not None:
            qs = qs.filter(actor_id=actor)
        d1, d2 = get_date(self.request, "date_from"), get_date(self.request, "date_to")
        if d1:
            qs = qs.filter(created_at__date__gte=d1)
        if d2:
            qs = qs.filter(created_at__date__lte=d2)
        return qs
