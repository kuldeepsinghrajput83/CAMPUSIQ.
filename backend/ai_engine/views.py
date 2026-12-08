from django.db.models import Count
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.access import assigned_students_qs
from accounts.permissions import IsAdmin, IsStudent
from audit.services import log_action
from campusiq.pagination import StandardPagination
from campusiq.utils import get_bool
from growth.permissions import IsFacultyOrAdmin

from . import advisor, ml, readiness, risk, services
from .models import RiskAssessment, RiskLevel, TrainedModel


def risk_payload(a, staff=False):
    d = {"level": a.level, "factors": a.factors, "computed_at": a.computed_at, "features": a.features,
         "model": {"used_ml": a.ml_probability is not None}}
    if staff:
        d.update(probability=float(a.probability), rule_probability=float(a.rule_probability),
                 ml_probability=None if a.ml_probability is None else float(a.ml_probability))
    return d


class MyRiskView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(risk_payload(services.student_latest(request.user.student_profile)))


class StudentRiskView(APIView):
    permission_classes = [IsFacultyOrAdmin]

    def get(self, request, pk):
        s = get_object_or_404(assigned_students_qs(request.user), pk=pk)
        return Response({"student_id": s.id, "enrollment_no": s.enrollment_no, **risk_payload(services.student_latest(s), staff=True)})


class RiskStudentsView(APIView):
    permission_classes = [IsFacultyOrAdmin]

    def get(self, request):
        scope = assigned_students_qs(request.user).filter(status="ACTIVE")
        services.ensure_fresh(scope)
        qs = services.latest_assessments_qs(scope)
        lvl = request.query_params.get("level")
        if lvl:
            if lvl not in RiskLevel.values:
                raise ValidationError({"level": "Invalid level."})
            qs = qs.filter(level=lvl)
        qs = qs.order_by("-probability", "student__enrollment_no")
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        rows = [{"student_id": a.student_id, "enrollment_no": a.student.enrollment_no, "name": a.student.full_name, "branch": a.student.branch.name,
                 **risk_payload(a, staff=True)} for a in page]
        return paginator.get_paginated_response(rows)


class RiskSummaryView(APIView):
    permission_classes = [IsFacultyOrAdmin]

    def get(self, request):
        scope = assigned_students_qs(request.user).filter(status="ACTIVE")
        services.ensure_fresh(scope)
        latest = list(services.latest_assessments_qs(scope))
        counts = {l: sum(1 for a in latest if a.level == l) for l in RiskLevel.values}
        by_branch, factors = {}, {}
        for a in latest:
            b = by_branch.setdefault(a.student.branch.name, {"branch": a.student.branch.name, **{l: 0 for l in RiskLevel.values}})
            b[a.level] += 1
            for f in a.factors:
                factors[f["label"]] = factors.get(f["label"], 0) + 1
        obj, _ = ml.get_active(TrainedModel.Name.RISK)
        return Response({"total": len(latest), "counts": counts, "by_branch": sorted(by_branch.values(), key=lambda x: x["branch"]),
                         "top_factors": [{"factor": k, "students": v} for k, v in sorted(factors.items(), key=lambda x: -x[1])],
                         "model": {"ml_active": obj is not None, "version": obj.version if obj else None}})


class RiskScanView(APIView):
    permission_classes = [IsAdmin]

    def post(self, request):
        return Response(services.scan_all(request.user), status=201)


class MyReadinessView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(readiness.readiness(request.user.student_profile))


class StudentReadinessView(APIView):
    permission_classes = [IsFacultyOrAdmin]

    def get(self, request, pk):
        s = get_object_or_404(assigned_students_qs(request.user), pk=pk)
        return Response({"student_id": s.id, "enrollment_no": s.enrollment_no, **readiness.readiness(s)})


class ReadinessSummaryView(APIView):
    """Aggregated only; groups smaller than RANKING_MIN_GROUP_SIZE are suppressed."""
    permission_classes = [IsFacultyOrAdmin]

    def get(self, request):
        from django.conf import settings

        scope = list(assigned_students_qs(request.user).filter(status="ACTIVE").select_related("branch")[:1000])
        from placements.services import bulk_student_metrics

        metrics = bulk_student_metrics([s.id for s in scope])
        by, buckets = {}, {"Ready": 0, "Almost ready": 0, "Building": 0}
        for s in scope:
            r = readiness.readiness(s, metrics[s.id], with_advice=False)
            by.setdefault(s.branch.name, []).append(r["readiness_pct"])
            buckets[r["label"]] += 1
        k = max(1, settings.RANKING_MIN_GROUP_SIZE)
        rows = [({"branch": b, "students": len(v), "suppressed": True} if len(v) < k else {"branch": b, "students": len(v), "avg_readiness": round(sum(v) / len(v), 1), "suppressed": False})
                for b, v in sorted(by.items())]
        return Response({"students": len(scope), "by_branch": rows, "distribution": buckets if len(scope) >= k else None})


class MyAdvisorView(APIView):
    permission_classes = [IsStudent]

    def _out(self, plan, generated):
        return {"source": plan.source, "plan": plan.plan, "fallback_reason": plan.fallback_reason, "llm_model": plan.llm_model,
                "created_at": plan.created_at, "generated_now": generated, "llm_configured": bool(advisor.llm_config()["key"])}

    def get(self, request):
        s = request.user.student_profile
        plan, gen = advisor.get_plan(s, refresh=get_bool(request.query_params.get("refresh", "false")))
        return Response(self._out(plan, gen))

    def post(self, request):
        s = request.user.student_profile
        plan, gen = advisor.get_plan(s, refresh=True)
        log_action(request.user, "ADVISOR_PLAN", "AdvisorPlan", plan.id, {"source": plan.source}, request)
        return Response(self._out(plan, gen), status=201 if gen else 200)


class ModelStatusView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request):
        cfg = advisor.llm_config()
        return Response({
            "models": [{"name": m.name, "algorithm": m.algorithm, "version": m.version, "active": m.is_active, "samples": m.n_samples,
                        "positives": m.n_positive, "metrics": m.metrics, "trained_at": m.trained_at} for m in TrainedModel.objects.defer("blob")[:20]],
            "llm": {"configured": bool(cfg["key"]), "provider": cfg["provider"], "model": cfg["model"]},
            "thresholds": risk.thresholds(),
        })


class TrainView(APIView):
    permission_classes = [IsAdmin]

    def post(self, request):
        name = request.data.get("name", "RISK")
        algo = request.data.get("algorithm") or None
        if name == "RISK":
            m = risk.train(algo)
        elif name == "READINESS":
            m = readiness.train(algo or "logistic")
        else:
            raise ValidationError({"name": "Use RISK or READINESS."})
        log_action(request.user, "MODEL_TRAIN", "TrainedModel", m.id, {"name": name, "samples": m.n_samples, "metrics": m.metrics}, request)
        return Response({"name": m.name, "version": m.version, "algorithm": m.algorithm, "samples": m.n_samples, "positives": m.n_positive, "metrics": m.metrics}, status=201)
