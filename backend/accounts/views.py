from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from audit.services import log_action
from campusiq.utils import get_bool, get_int

from .access import assigned_students_qs
from .models import Faculty, Role, StudentStatus
from .permissions import IsAdmin, IsAssignedFaculty, IsFaculty, IsStudent
from .serializers import (
    FacultySerializer, FacultyWriteSerializer, LoginSerializer, LogoutSerializer, PasswordChangeSerializer,
    ProfileUpdateSerializer, StudentSerializer, StudentWriteSerializer, UserBriefSerializer,
)
from .services import import_students_csv


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


def _profile_payload(user):
    data = UserBriefSerializer(user).data
    if user.role == Role.STUDENT and hasattr(user, "student_profile"):
        data["profile"] = StudentSerializer(user.student_profile).data
    elif user.role == Role.FACULTY and hasattr(user, "faculty_profile"):
        data["profile"] = FacultySerializer(user.faculty_profile).data
    else:
        data["profile"] = None
    return data


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_profile_payload(request.user))

    def patch(self, request):
        ser = ProfileUpdateSerializer(request.user, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        log_action(request.user, "PROFILE_UPDATE", "User", request.user.pk, request=request)
        return Response(_profile_payload(request.user))


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ser = LogoutSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            token = RefreshToken(ser.validated_data["refresh"])
        except TokenError:
            raise ValidationError({"refresh": "Invalid, expired or already revoked token."})
        if str(token.get("user_id")) != str(request.user.pk):
            raise PermissionDenied("Token does not belong to the authenticated user.")
        token.blacklist()
        log_action(request.user, "LOGOUT", "User", request.user.pk, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ser = PasswordChangeSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        user = request.user
        user.set_password(ser.validated_data["new_password"])
        user.must_change_password = False
        user.save(update_fields=["password", "must_change_password"])
        for t in OutstandingToken.objects.filter(user=user):  # revoke every refresh token
            BlacklistedToken.objects.get_or_create(token=t)
        log_action(user, "PASSWORD_CHANGE", "User", user.pk, request=request)
        return Response({"detail": "Password changed. Please log in again."})


class StudentViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAssignedFaculty()]
        if self.action == "me":
            return [IsStudent()]
        return [IsAdmin()]

    def get_serializer_class(self):
        return StudentWriteSerializer if self.action in ("create", "update", "partial_update") else StudentSerializer

    def get_queryset(self):
        qs = assigned_students_qs(self.request.user)
        p = self.request.query_params
        search = p.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(enrollment_no__icontains=search) | Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search) | Q(user__email__icontains=search)
            )
        for f in ("branch", "batch", "department", "course", "current_semester", "admission_year"):
            v = get_int(self.request, f)
            if v is not None:
                qs = qs.filter(**{f: v})
        st = p.get("status")
        if st:
            if st not in StudentStatus.values:
                raise ValidationError({"status": "Invalid status."})
            qs = qs.filter(status=st)
        return qs.order_by("enrollment_no")

    def _write(self, request, instance=None, partial=False):
        ser = StudentWriteSerializer(instance, data=request.data, partial=partial)
        ser.is_valid(raise_exception=True)
        obj = ser.save()
        return obj

    def create(self, request, *a, **kw):
        obj = self._write(request)
        log_action(request.user, "STUDENT_CREATE", "Student", obj.pk, request=request)
        return Response(StudentSerializer(obj).data, status=201)

    def update(self, request, *a, **kw):
        partial = kw.pop("partial", False)
        obj = self._write(request, self.get_object(), partial)
        log_action(request.user, "STUDENT_UPDATE", "Student", obj.pk, request=request)
        return Response(StudentSerializer(obj).data)

    def perform_destroy(self, instance):  # soft delete: keep academic history intact
        instance.status = StudentStatus.DROPPED
        instance.save(update_fields=["status", "updated_at"])
        instance.user.is_active = False
        instance.user.save(update_fields=["is_active"])
        log_action(self.request.user, "STUDENT_DEACTIVATE", "Student", instance.pk, request=self.request)

    @action(detail=False, methods=["get"], url_path="me")
    def me(self, request):
        return Response(StudentSerializer(request.user.student_profile).data)

    @action(detail=False, methods=["post"], url_path="import", parser_classes=[MultiPartParser])
    def import_csv(self, request):
        upload = request.FILES.get("file")
        if not upload:
            raise ValidationError({"file": "CSV file is required."})
        if not upload.name.lower().endswith(".csv"):
            raise ValidationError({"file": "Only .csv files are accepted."})
        dry = get_bool(request.data.get("dry_run", "false"))
        report = import_students_csv(upload, request.user, dry_run=dry)
        return Response(report, status=201 if report["created"] and not dry else 200)


class FacultyViewSet(viewsets.ModelViewSet):
    queryset = Faculty.objects.select_related("user", "department").order_by("employee_id")
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def get_permissions(self):
        if self.action in ("me", "my_students"):
            return [IsFaculty()]
        return [IsAdmin()]

    def get_serializer_class(self):
        return FacultyWriteSerializer if self.action in ("create", "update", "partial_update") else FacultySerializer

    def get_queryset(self):
        qs = super().get_queryset()
        search = self.request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(employee_id__icontains=search) | Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search)
            )
        dept = get_int(self.request, "department")
        return qs.filter(department_id=dept) if dept is not None else qs

    def create(self, request, *a, **kw):
        ser = FacultyWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = ser.save()
        log_action(request.user, "FACULTY_CREATE", "Faculty", obj.pk, request=request)
        return Response(FacultySerializer(obj).data, status=201)

    def update(self, request, *a, **kw):
        partial = kw.pop("partial", False)
        ser = FacultyWriteSerializer(self.get_object(), data=request.data, partial=partial)
        ser.is_valid(raise_exception=True)
        obj = ser.save()
        log_action(request.user, "FACULTY_UPDATE", "Faculty", obj.pk, request=request)
        return Response(FacultySerializer(obj).data)

    def perform_destroy(self, instance):  # soft delete
        instance.user.is_active = False
        instance.user.save(update_fields=["is_active"])
        instance.assignments.update(is_active=False)
        log_action(self.request.user, "FACULTY_DEACTIVATE", "Faculty", instance.pk, request=self.request)

    @action(detail=False, methods=["get"], url_path="me")
    def me(self, request):
        return Response(FacultySerializer(request.user.faculty_profile).data)

    @action(detail=False, methods=["get"], url_path="me/students")
    def my_students(self, request):
        qs = assigned_students_qs(request.user).order_by("enrollment_no")
        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(Q(enrollment_no__icontains=search) | Q(user__first_name__icontains=search)
                           | Q(user__last_name__icontains=search))
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(StudentSerializer(page, many=True).data)
