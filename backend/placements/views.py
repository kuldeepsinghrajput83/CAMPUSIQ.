from django.db.models import Count, Q
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.permissions import IsStudent
from audit.services import log_action
from campusiq.utils import get_bool, get_int
from growth.permissions import IsFacultyOrAdmin
from rest_framework.permissions import IsAuthenticated

from . import services
from .models import ApplicationStatus, Company, DriveStatus, PlacementDrive
from .serializers import ApplicationSerializer, BulkStatusSerializer, CompanySerializer, DriveSerializer


class CompanyViewSet(viewsets.ModelViewSet):
    queryset = Company.objects.all()
    serializer_class = CompanySerializer

    def get_permissions(self):
        return [IsAuthenticated()] if self.action in ("list", "retrieve") else [IsFacultyOrAdmin()]


class DriveViewSet(viewsets.ModelViewSet):
    serializer_class = DriveSerializer

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated()]
        if self.action in ("apply", "eligibility"):
            return [IsStudent()]
        return [IsFacultyOrAdmin()]

    def get_queryset(self):
        u = self.request.user
        qs = PlacementDrive.objects.select_related("company").prefetch_related("allowed_branches")
        if u.role == "STUDENT":
            qs = qs.filter(Q(status=DriveStatus.OPEN) | Q(applications__student__user=u)).distinct()
        else:
            qs = qs.annotate(applicants_count=Count("applications", distinct=True))
            st = self.request.query_params.get("status")
            if st:
                if st not in DriveStatus.values:
                    raise ValidationError({"status": "Invalid status."})
                qs = qs.filter(status=st)
        c = get_int(self.request, "company")
        qs = qs.filter(company_id=c) if c is not None else qs
        return qs.order_by("-deadline", "-id")

    def _student_row(self, drive, student, metrics, applied):
        data = DriveSerializer(drive).data
        data["eligibility"] = services.check_eligibility(student, drive, metrics)
        data["application_status"] = applied.get(drive.id)
        return data

    def _student_rows(self, drives):
        student = self.request.user.student_profile
        metrics = services.bulk_student_metrics([student.id])[student.id]
        applied = dict(student.placement_applications.values_list("drive_id", "status"))
        return [self._student_row(d, student, metrics, applied) for d in drives]

    def list(self, request, *a, **kw):
        qs = self.get_queryset()
        if request.user.role != "STUDENT":
            return super().list(request, *a, **kw)
        rows = self._student_rows(qs)
        flag = request.query_params.get("eligible")
        if flag is not None:
            want = get_bool(flag)
            rows = [r for r in rows if r["eligibility"]["eligible"] == want]
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(page)

    def retrieve(self, request, *a, **kw):
        drive = self.get_object()
        if request.user.role != "STUDENT":
            return Response(DriveSerializer(drive).data)
        return Response(self._student_rows([drive])[0])

    def perform_create(self, serializer):
        d = serializer.save(created_by=self.request.user)
        log_action(self.request.user, "DRIVE_CREATE", "PlacementDrive", d.pk, request=self.request)

    def perform_update(self, serializer):
        d = serializer.save()
        log_action(self.request.user, "DRIVE_UPDATE", "PlacementDrive", d.pk, request=self.request)

    def perform_destroy(self, instance):
        if instance.applications.exists():
            raise ValidationError({"detail": "This drive has applications. Close it instead of deleting."})
        instance.delete()

    @action(detail=True, methods=["get"], url_path="eligibility")
    def eligibility(self, request, pk=None):
        return Response(services.check_eligibility(request.user.student_profile, self.get_object()))

    @action(detail=True, methods=["post"], url_path="apply")
    def apply(self, request, pk=None):
        app = services.apply_to_drive(request.user.student_profile, self.get_object())
        return Response(ApplicationSerializer(app).data, status=201)

    @action(detail=True, methods=["get"], url_path="applicants")
    def applicants(self, request, pk=None):
        drive = self.get_object()
        qs = services.applications_scope(request.user).filter(drive=drive).order_by("student__enrollment_no")
        st = request.query_params.get("status")
        if st:
            if st not in ApplicationStatus.values:
                raise ValidationError({"status": "Invalid status."})
            qs = qs.filter(status=st)
        page = self.paginate_queryset(qs)
        metrics = services.bulk_student_metrics([a.student_id for a in page])
        rows = [{
            "id": a.id, "status": a.status, "remarks": a.remarks, "applied_at": a.applied_at, "student_id": a.student_id,
            "enrollment_no": a.student.enrollment_no, "name": a.student.full_name, "branch": a.student.branch.name,
            "cgpa": metrics[a.student_id]["cgpa"], "active_backlogs": metrics[a.student_id]["backlogs"],
        } for a in page]
        return self.get_paginated_response(rows)


class ApplicationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = ApplicationSerializer

    def get_permissions(self):
        return [IsFacultyOrAdmin()] if self.action == "bulk_status" else [IsAuthenticated()]

    def get_queryset(self):
        qs = services.applications_scope(self.request.user).order_by("-applied_at")
        for f in ("drive",):
            v = get_int(self.request, f)
            if v is not None:
                qs = qs.filter(**{f: v})
        st = self.request.query_params.get("status")
        if st:
            if st not in ApplicationStatus.values:
                raise ValidationError({"status": "Invalid status."})
            qs = qs.filter(status=st)
        return qs

    @action(detail=False, methods=["post"], url_path="bulk-status")
    def bulk_status(self, request):
        ser = BulkStatusSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        n = services.bulk_update_status(request.user, d["applications"], d["status"], d["remarks"], d.get("drive"))
        return Response({"updated": n, "status": d["status"]})
