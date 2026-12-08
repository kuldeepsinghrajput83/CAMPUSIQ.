from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdmin, IsStudent

from . import services
from .models import RankHistory, RankScope, RankingRun


class MyRankingsView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(services.my_rankings(request.user.student_profile))


class MyRankHistoryView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        scope = request.query_params.get("scope")
        if scope and scope not in RankScope.values:
            raise ValidationError({"scope": "Invalid scope."})
        return Response(services.my_rank_history(request.user.student_profile, scope))


class LeaderboardView(generics.ListAPIView):
    """Admin only: individual ranks of every student."""
    permission_classes = [IsAdmin]

    def get_queryset(self):
        scope = self.request.query_params.get("scope")
        if scope not in RankScope.values:
            raise ValidationError({"scope": f"Required. One of {RankScope.values}."})
        qs = RankHistory.objects.filter(scope=scope, is_current=True).select_related("student__user", "student__branch")
        key = self.request.query_params.get("scope_key")
        if key:
            qs = qs.filter(scope_key=key)
        return qs.order_by("scope_key", "rank", "student__enrollment_no")

    def list(self, request, *a, **kw):
        page = self.paginate_queryset(self.get_queryset())
        data = [{"rank": r.rank, "enrollment_no": r.student.enrollment_no, "name": r.student.full_name,
                 "branch": r.student.branch.name, "score": float(r.score), "percentile": float(r.percentile),
                 "is_tied": r.is_tied, "scope_key": r.scope_key, "group_size": r.group_size} for r in page]
        return self.get_paginated_response(data)


class RecomputeView(APIView):
    permission_classes = [IsAdmin]

    def post(self, request):
        scopes = request.data.get("scopes")
        if scopes is not None and not isinstance(scopes, list):
            raise ValidationError({"scopes": "Must be a list."})
        run = services.recompute_rankings(request.user, scopes)
        return Response({"run_id": run.id, "scopes": run.scopes, "students_ranked": run.student_count,
                         "started_at": run.started_at}, status=201)


class RunListView(generics.ListAPIView):
    permission_classes = [IsAdmin]
    queryset = RankingRun.objects.all()

    def list(self, request, *a, **kw):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response([{"id": r.id, "scopes": r.scopes, "students_ranked": r.student_count,
                                              "started_at": r.started_at, "triggered_by": r.triggered_by_id} for r in page])
