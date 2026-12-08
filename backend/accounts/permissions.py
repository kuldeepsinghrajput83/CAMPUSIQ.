from rest_framework.permissions import BasePermission

from .access import faculty_assigned_to
from .models import Role, Student


class _RolePermission(BasePermission):
    role = None

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_active and u.role == self.role)


class IsStudent(_RolePermission):
    role = Role.STUDENT


class IsFaculty(_RolePermission):
    role = Role.FACULTY


class IsAdmin(_RolePermission):
    role = Role.ADMIN


def _subject_batch(obj):
    if isinstance(obj, Student):
        return None, obj.batch_id
    if hasattr(obj, "enrollment"):  # Result
        return obj.enrollment.subject_id, obj.enrollment.student.batch_id
    if hasattr(obj, "record"):  # AttendanceCorrection
        s = obj.record.session
        return s.subject_id, s.batch_id
    if hasattr(obj, "session"):  # AttendanceRecord
        return obj.session.subject_id, obj.session.batch_id
    return getattr(obj, "subject_id", None), getattr(obj, "batch_id", None)


class IsAssignedFaculty(BasePermission):
    """Admin: always. Faculty: only objects whose subject/batch they are actively assigned to. Others: denied."""

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_active and u.role in (Role.FACULTY, Role.ADMIN))

    def has_object_permission(self, request, view, obj):
        u = request.user
        if u.role == Role.ADMIN:
            return True
        if u.role != Role.FACULTY:
            return False
        subject_id, batch_id = _subject_batch(obj)
        if subject_id is None and batch_id is None:
            return False
        return faculty_assigned_to(u, subject_id, batch_id)
