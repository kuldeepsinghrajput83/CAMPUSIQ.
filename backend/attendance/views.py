from django.conf import settings
from django.db.models import Count, Exists, OuterRef, Q
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.access import assigned_students_qs, faculty_assigned_to, faculty_assignments
from accounts.permissions import IsAdmin, IsAssignedFaculty, IsFaculty, IsStudent
from campusiq.utils import get_date, get_int

from . import services
from .models import AttendanceRecord, AttendanceStatus, ClassSession, CorrectionStatus, AttendanceCorrection
from .serializers import (
    ClassSessionSerializer, CorrectionCreateSerializer, CorrectionReviewSerializer, CorrectionSerializer,
    SessionCreateSerializer, SessionRecordsUpdateSerializer,
)


def _session_detail(session):
    recs = session.records.select_related("student__user").order_by("student__enrollment_no")
    data = ClassSessionSerializer(session).data
    data["records"] = [
        {"id": r.id, "student": r.student_id, "enrollment_no": r.student.enrollment_no, "name": r.student.full_name,
         "status": r.status} for r in recs
    ]
    return data


class SessionViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = ClassSessionSerializer

    def get_permissions(self):
        return [IsFaculty()] if self.action == "create" else [IsAssignedFaculty()]

    def get_queryset(self):
        qs = ClassSession.objects.select_related("subject", "batch", "faculty__user").annotate(
            present_count=Count("records", filter=Q(records__status=AttendanceStatus.PRESENT)), total_count=Count("records"),
        ).order_by("-date", "-start_time")
        u = self.request.user
        if u.role == "FACULTY":
            assigned = faculty_assignments(u).filter(subject_id=OuterRef("subject_id"), batch_id=OuterRef("batch_id"))
            qs = qs.filter(Exists(assigned))
        for f in ("subject", "batch"):
            v = get_int(self.request, f)
            if v is not None:
                qs = qs.filter(**{f: v})
        d1, d2 = get_date(self.request, "date_from"), get_date(self.request, "date_to")
        if d1:
            qs = qs.filter(date__gte=d1)
        if d2:
            qs = qs.filter(date__lte=d2)
        return qs

    def create(self, request, *a, **kw):
        ser = SessionCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        d["records"] = [dict(r) for r in d["records"]]
        session = services.mark_session(request.user, **d)
        return Response(_session_detail(session), status=201)

    def retrieve(self, request, *a, **kw):
        return Response(_session_detail(self.get_object()))

    @action(detail=True, methods=["patch"], url_path="records")
    def records(self, request, pk=None):
        session = self.get_object()
        ser = SessionRecordsUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        changed = services.update_session_records(request.user, session, [dict(r) for r in ser.validated_data["records"]])
        return Response({"changed": changed, **_session_detail(session)})


class CorrectionViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = CorrectionSerializer

    def get_permissions(self):
        if self.action == "create":
            return [IsStudent()]
        if self.action == "review":
            return [IsAssignedFaculty()]
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = AttendanceCorrection.objects.select_related("record__session__subject", "requested_by__user")
        u = self.request.user
        if u.role == "STUDENT":
            qs = qs.filter(requested_by__user=u)
        elif u.role == "FACULTY":
            assigned = faculty_assignments(u).filter(
                subject_id=OuterRef("record__session__subject_id"), batch_id=OuterRef("record__session__batch_id"))
            qs = qs.filter(Exists(assigned))
        st = self.request.query_params.get("status")
        if st:
            if st not in CorrectionStatus.values:
                raise ValidationError({"status": "Invalid status."})
            qs = qs.filter(status=st)
        return qs

    def create(self, request, *a, **kw):
        ser = CorrectionCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        c = services.request_correction(request.user, d["record"], d["requested_status"], d["reason"])
        return Response(CorrectionSerializer(c).data, status=201)

    @action(detail=True, methods=["post"], url_path="review")
    def review(self, request, pk=None):
        ser = CorrectionReviewSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        c = services.review_correction(request.user, int(pk), ser.validated_data["decision"], ser.validated_data["note"])
        return Response(CorrectionSerializer(c).data)


class MyAttendanceSummaryView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        s = request.user.student_profile
        return Response({"overall": services.student_overall(s), "subjects": services.student_subject_wise(s),
                         "threshold": settings.ATTENDANCE_LOW_THRESHOLD})


class MyAttendanceMonthlyView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(services.student_monthly(request.user.student_profile, get_int(request, "year")))


class MyAttendanceDailyView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(services.student_daily(request.user.student_profile, get_date(request, "date_from"), get_date(request, "date_to")))


class MyAttendanceRecordsView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        qs = AttendanceRecord.objects.filter(student=request.user.student_profile).select_related("session__subject")
        st = request.query_params.get("status")
        if st:
            if st not in AttendanceStatus.values:
                raise ValidationError({"status": "Invalid status."})
            qs = qs.filter(status=st)
        subj = get_int(request, "subject")
        if subj is not None:
            qs = qs.filter(session__subject_id=subj)
        d1, d2 = get_date(request, "date_from"), get_date(request, "date_to")
        if d1:
            qs = qs.filter(session__date__gte=d1)
        if d2:
            qs = qs.filter(session__date__lte=d2)
        qs = qs.order_by("-session__date", "-session__start_time")[:200]
        return Response([{"id": r.id, "date": r.session.date, "subject_code": r.session.subject.code,
                          "start_time": r.session.start_time, "status": r.status} for r in qs])


class SubjectReportView(APIView):
    permission_classes = [IsAssignedFaculty]

    def get(self, request):
        subject, batch = get_int(request, "subject"), get_int(request, "batch")
        if subject is None or batch is None:
            raise ValidationError({"detail": "subject and batch are required."})
        if request.user.role == "FACULTY" and not faculty_assigned_to(request.user, subject, batch):
            raise PermissionDenied("You are not assigned to this subject/batch.")
        return Response(services.subject_report(subject, batch, get_date(request, "date_from"), get_date(request, "date_to")))


class StudentReportView(APIView):
    permission_classes = [IsAssignedFaculty]

    def get(self, request, pk):
        s = get_object_or_404(assigned_students_qs(request.user), pk=pk)
        return Response({"enrollment_no": s.enrollment_no, "overall": services.student_overall(s),
                         "subjects": services.student_subject_wise(s), "monthly": services.student_monthly(s)})


class OverviewReportView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request):
        return Response(services.branch_overview())
