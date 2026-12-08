from django.db.models import Q
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.access import assigned_students_qs
from accounts.permissions import IsStudent
from campusiq.utils import get_int

from . import services
from .models import Certification, Internship, Skill, StudentProject, StudentSkill, VerificationStatus
from .permissions import IsFacultyOrAdmin
from .serializers import (
    CertificationSerializer, InternshipSerializer, ProjectSerializer, SkillSerializer, StudentSkillSerializer, VerifySerializer,
)


class SkillViewSet(viewsets.ModelViewSet):
    queryset = Skill.objects.all()
    serializer_class = SkillSerializer

    def get_permissions(self):
        return [IsAuthenticated()] if self.action in ("list", "retrieve") else [IsFacultyOrAdmin()]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.user.role == "STUDENT":
            qs = qs.filter(is_active=True)
        s = self.request.query_params.get("search", "").strip()
        return qs.filter(name__icontains=s) if s else qs


class StudentOwnedViewSet(viewsets.ModelViewSet):
    """Students: full CRUD on own rows. Faculty/admin: read-only, limited to assigned students (server-side)."""
    model = None
    page_size = None

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated()]
        if self.action == "verify":
            return [IsFacultyOrAdmin()]
        return [IsStudent()]

    def get_queryset(self):
        qs = self.model.objects.filter(student__in=assigned_students_qs(self.request.user).values("pk")).select_related("student__user")
        sid = get_int(self.request, "student")
        if sid is not None and self.request.user.role != "STUDENT":
            qs = qs.filter(student_id=sid)
        st = self.request.query_params.get("status")
        if st and hasattr(self.model, "verification_status"):
            if st not in VerificationStatus.values:
                raise ValidationError({"status": "Invalid status."})
            qs = qs.filter(verification_status=st)
        return qs

    def perform_create(self, serializer):
        serializer.save(student=self.request.user.student_profile)


class MySkillViewSet(StudentOwnedViewSet):
    model = StudentSkill
    serializer_class = StudentSkillSerializer

    def get_queryset(self):
        return super().get_queryset().select_related("skill").order_by("-level", "skill__name")


class ProjectViewSet(StudentOwnedViewSet):
    model = StudentProject
    serializer_class = ProjectSerializer


class _VerifiableViewSet(StudentOwnedViewSet):
    kind = ""

    @action(detail=True, methods=["post"], url_path="verify")
    def verify(self, request, pk=None):
        item = self.get_object()  # scoped queryset => faculty can only verify assigned students
        ser = VerifySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.verify_item(request.user, item, self.kind, ser.validated_data["decision"], ser.validated_data["note"])
        return Response(self.get_serializer(item).data)


class CertificationViewSet(_VerifiableViewSet):
    model, serializer_class, kind = Certification, CertificationSerializer, "certification"


class InternshipViewSet(_VerifiableViewSet):
    model, serializer_class, kind = Internship, InternshipSerializer, "internship"


def profile_payload(student):
    return {
        "score": services.growth_score(student),
        "skills": StudentSkillSerializer(student.skills.select_related("skill").order_by("-level"), many=True, context={"request": None}).data,
        "projects": ProjectSerializer(student.projects.all(), many=True).data,
        "certifications": CertificationSerializer(student.certifications.all(), many=True).data,
        "internships": InternshipSerializer(student.internships.all(), many=True).data,
    }


class MyProfileView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(profile_payload(request.user.student_profile))


class MyScoreView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(services.growth_score(request.user.student_profile))


class StudentProfileView(APIView):
    permission_classes = [IsFacultyOrAdmin]

    def get(self, request, pk):
        return Response(profile_payload(get_object_or_404(assigned_students_qs(request.user), pk=pk)))


class StudentScoreView(APIView):
    permission_classes = [IsFacultyOrAdmin]

    def get(self, request, pk):
        return Response(services.growth_score(get_object_or_404(assigned_students_qs(request.user), pk=pk)))


class VerificationQueueView(APIView):
    permission_classes = [IsFacultyOrAdmin]

    def get(self, request):
        st = request.query_params.get("status", VerificationStatus.PENDING)
        if st not in VerificationStatus.values:
            raise ValidationError({"status": "Invalid status."})
        scope = assigned_students_qs(request.user).values("pk")
        out = []
        for c in Certification.objects.filter(student__in=scope, verification_status=st).select_related("student__user")[:200]:
            out.append({"type": "certification", "id": c.id, "enrollment_no": c.student.enrollment_no, "student_name": c.student.full_name,
                        "title": c.title, "organisation": c.issuer, "date": c.issued_on, "url": c.credential_url, "status": c.verification_status})
        for i in Internship.objects.filter(student__in=scope, verification_status=st).select_related("student__user")[:200]:
            out.append({"type": "internship", "id": i.id, "enrollment_no": i.student.enrollment_no, "student_name": i.student.full_name,
                        "title": i.role, "organisation": i.company_name, "date": i.start_date, "url": i.certificate_url, "status": i.verification_status})
        return Response(sorted(out, key=lambda x: str(x["date"])))
