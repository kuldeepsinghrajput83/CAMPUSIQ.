from django.db.models import Exists, OuterRef
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.access import assigned_students_qs, faculty_assigned_to, faculty_assignments
from accounts.models import Student
from accounts.permissions import IsAdmin, IsAssignedFaculty, IsFaculty, IsStudent
from audit.services import log_action
from campusiq.utils import get_int

from . import services
from .models import (
    Assessment, Backlog, Batch, Branch, Course, Department, FacultyAssignment, GradingRule, Result, Semester,
    StudentEnrollment, Subject,
)
from .serializers import (
    AssessmentSerializer, BatchSerializer, BranchSerializer, BulkEnrollSerializer, BulkResultSerializer,
    ComputeSerializer, CourseSerializer, DepartmentSerializer, EnrollmentSerializer, FacultyAssignmentSerializer,
    GradingRuleSerializer, SemesterSerializer, SubjectSerializer,
)


class ReferenceViewSet(viewsets.ModelViewSet):
    """Read: any authenticated user. Write: admin only."""

    def get_permissions(self):
        return [IsAuthenticated()] if self.action in ("list", "retrieve") else [IsAdmin()]

    def get_queryset(self):
        qs = super().get_queryset()
        for f in self.filter_fields:
            v = get_int(self.request, f)
            if v is not None:
                qs = qs.filter(**{f: v})
        return qs

    filter_fields = ()

    def perform_create(self, serializer):
        obj = serializer.save()
        log_action(self.request.user, f"{obj.__class__.__name__.upper()}_CREATE", obj.__class__.__name__, obj.pk, request=self.request)

    def perform_update(self, serializer):
        obj = serializer.save()
        log_action(self.request.user, f"{obj.__class__.__name__.upper()}_UPDATE", obj.__class__.__name__, obj.pk, request=self.request)


class DepartmentViewSet(ReferenceViewSet):
    queryset = Department.objects.order_by("code")
    serializer_class = DepartmentSerializer


class BranchViewSet(ReferenceViewSet):
    queryset = Branch.objects.order_by("department_id", "code")
    serializer_class = BranchSerializer
    filter_fields = ("department",)


class CourseViewSet(ReferenceViewSet):
    queryset = Course.objects.order_by("code")
    serializer_class = CourseSerializer
    filter_fields = ("department",)


class BatchViewSet(ReferenceViewSet):
    queryset = Batch.objects.order_by("-admission_year", "name")
    serializer_class = BatchSerializer
    filter_fields = ("course", "branch", "admission_year")


class SemesterViewSet(ReferenceViewSet):
    queryset = Semester.objects.order_by("course_id", "number")
    serializer_class = SemesterSerializer
    filter_fields = ("course", "number")


class SubjectViewSet(ReferenceViewSet):
    queryset = Subject.objects.order_by("semester_id", "code")
    serializer_class = SubjectSerializer
    filter_fields = ("semester", "branch")


class GradingRuleViewSet(ReferenceViewSet):
    queryset = GradingRule.objects.order_by("name")
    serializer_class = GradingRuleSerializer
    filter_fields = ("course",)


class FacultyAssignmentViewSet(viewsets.ModelViewSet):
    serializer_class = FacultyAssignmentSerializer

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAssignedFaculty()]
        if self.action == "students":
            return [IsAssignedFaculty()]
        return [IsAdmin()]

    def get_queryset(self):
        qs = FacultyAssignment.objects.select_related("faculty__user", "subject", "batch").order_by("-academic_year", "subject__code")
        if self.request.user.role == "FACULTY":
            qs = qs.filter(faculty__user=self.request.user)
        for f in ("faculty", "subject", "batch"):
            v = get_int(self.request, f)
            if v is not None:
                qs = qs.filter(**{f: v})
        if self.request.query_params.get("active") == "true":
            qs = qs.filter(is_active=True)
        return qs

    @action(detail=True, methods=["get"], url_path="students")
    def students(self, request, pk=None):
        a = self.get_object()
        if request.user.role == "FACULTY" and not a.is_active:
            raise PermissionDenied("Assignment is inactive.")
        assessment = None
        aid = get_int(request, "assessment")
        if aid is not None:
            assessment = get_object_or_404(Assessment, pk=aid, subject_id=a.subject_id, batch_id=a.batch_id)
        marks = {}
        if assessment:
            marks = {r.enrollment_id: r for r in Result.objects.filter(assessment=assessment)}
        out = []
        for e in services.roster(a.subject_id, a.batch_id, a.academic_year):
            r = marks.get(e.id)
            out.append({
                "student_id": e.student_id, "enrollment_id": e.id, "enrollment_no": e.student.enrollment_no,
                "name": e.student.full_name, "marks_obtained": float(r.marks_obtained) if r else None,
                "is_absent": r.is_absent if r else False,
            })
        return Response({"assignment": a.id, "subject": a.subject.code, "batch": a.batch.name,
                         "academic_year": a.academic_year, "students": out})


class EnrollmentViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = EnrollmentSerializer
    permission_classes = [IsAdmin]

    def get_queryset(self):
        qs = StudentEnrollment.objects.select_related("student", "subject").order_by("-id")
        for f in ("student", "subject"):
            v = get_int(self.request, f)
            if v is not None:
                qs = qs.filter(**{f: v})
        return qs

    @action(detail=False, methods=["post"], url_path="bulk")
    def bulk(self, request):
        ser = BulkEnrollSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        created = services.enroll_batch(d["batch"], d["subject"], d["academic_year"], request.user)
        return Response({"created": created}, status=201 if created else 200)


class AssessmentViewSet(viewsets.ModelViewSet):
    serializer_class = AssessmentSerializer
    permission_classes = [IsAssignedFaculty]

    def get_queryset(self):
        qs = Assessment.objects.select_related("subject").order_by("-academic_year", "subject__code", "name")
        u = self.request.user
        if u.role == "FACULTY":
            assigned = faculty_assignments(u).filter(subject_id=OuterRef("subject_id"), batch_id=OuterRef("batch_id"))
            qs = qs.filter(Exists(assigned))
        for f in ("subject", "batch"):
            v = get_int(self.request, f)
            if v is not None:
                qs = qs.filter(**{f: v})
        return qs

    def perform_create(self, serializer):
        u = self.request.user
        d = serializer.validated_data
        if u.role == "FACULTY" and not faculty_assigned_to(u, d["subject"].id, d["batch"].id):
            raise PermissionDenied("You are not assigned to this subject/batch.")
        obj = serializer.save(created_by=u)
        log_action(u, "ASSESSMENT_CREATE", "Assessment", obj.pk, request=self.request)

    def perform_update(self, serializer):
        u = self.request.user
        d = serializer.validated_data
        if u.role == "FACULTY" and not faculty_assigned_to(
            u, d.get("subject", serializer.instance.subject).id, d.get("batch", serializer.instance.batch).id
        ):
            raise PermissionDenied("You are not assigned to this subject/batch.")
        serializer.save()

    def perform_destroy(self, instance):
        if instance.results.exists():
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"detail": "Cannot delete an assessment that already has marks."})
        instance.delete()


class BulkResultView(APIView):
    permission_classes = [IsAssignedFaculty]

    def post(self, request):
        ser = BulkResultSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        entries = [dict(e) for e in d["entries"]]
        return Response(services.bulk_enter_results(request.user, d["assessment"], entries))


class MyResultsView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(services.transcript(request.user.student_profile))


class MyBacklogsView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        data = services.transcript(request.user.student_profile)
        return Response({"active": data["active_backlogs"], "backlogs": data["backlogs"]})


class StudentTranscriptView(APIView):
    permission_classes = [IsAssignedFaculty]

    def get(self, request, pk):
        student = get_object_or_404(assigned_students_qs(request.user), pk=pk)
        return Response(services.transcript(student))


class BacklogListView(APIView):
    permission_classes = [IsAssignedFaculty]

    def get(self, request):
        qs = Backlog.objects.filter(student__in=assigned_students_qs(request.user).values("pk"))
        st = request.query_params.get("status", "ACTIVE")
        qs = qs.filter(status=st).select_related("student__user", "subject", "semester").order_by("student__enrollment_no")[:500]
        return Response([
            {"student_id": b.student_id, "enrollment_no": b.student.enrollment_no, "name": b.student.full_name,
             "subject_code": b.subject.code, "semester": b.semester.number, "status": b.status,
             "failed_academic_year": b.failed_academic_year} for b in qs
        ])


class ComputeSemesterResultsView(APIView):
    permission_classes = [IsAdmin]

    def post(self, request):
        ser = ComputeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        students = Student.objects.filter(status="ACTIVE").select_related("course", "user")
        students = students.filter(pk=d["student"].pk) if d.get("student") else students.filter(batch=d["batch"])
        computed, incomplete = 0, []
        for s in students:
            res = services.compute_semester_result(s, d["semester"])
            if res.get("complete"):
                computed += 1
            else:
                incomplete.append({"enrollment_no": s.enrollment_no, **{k: v for k, v in res.items() if k != "complete"}})
        log_action(request.user, "SEMESTER_RESULT_COMPUTE", "Semester", d["semester"].pk, {"computed": computed}, request)
        return Response({"computed": computed, "incomplete": incomplete})
