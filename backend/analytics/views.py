from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import Department
from campusiq.utils import get_int
from growth.permissions import IsFacultyOrAdmin

from . import services


def scoped_department(request):
    """Faculty are pinned to their own department; admins may optionally filter by ?department=<id>."""
    if request.user.role == "FACULTY":
        return request.user.faculty_profile.department_id
    dept = get_int(request, "department")
    if dept is not None and not Department.objects.filter(pk=dept).exists():
        raise ValidationError({"department": "Unknown department."})
    return dept


def make_view(fn):
    class _View(APIView):
        permission_classes = [IsFacultyOrAdmin]

        def get(self, request):
            return Response(fn(scoped_department(request)))

    _View.__name__ = f"{fn.__name__.title().replace('_', '')}View"
    return _View


OverviewView = make_view(services.overview)
DepartmentStatsView = make_view(services.department_stats)
BranchStatsView = make_view(services.branch_stats)
PackageDistributionView = make_view(services.package_distribution)
CgpaVsPlacementView = make_view(services.cgpa_vs_placement)
AttendanceVsCgpaView = make_view(services.attendance_vs_cgpa)
SemesterTrendsView = make_view(services.semester_trends)
