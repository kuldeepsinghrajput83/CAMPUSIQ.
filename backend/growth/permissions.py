from rest_framework.permissions import BasePermission

from accounts.models import Role


class IsFacultyOrAdmin(BasePermission):
    """Staff-level access. Data scope is still enforced per-queryset via accounts.access.assigned_students_qs."""

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_active and u.role in (Role.FACULTY, Role.ADMIN))
