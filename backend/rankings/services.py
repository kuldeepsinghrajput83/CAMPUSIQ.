from collections import Counter, defaultdict

from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import ValidationError

from academics.models import SemesterResult
from academics.services import q
from accounts.models import Student
from audit.services import log_action

from .models import RankHistory, RankingRun, RankScope

ALL_SCOPES = [s for s, _ in RankScope.choices]


def latest_results_by_student():
    out = {}
    qs = (SemesterResult.objects.filter(student__status="ACTIVE").select_related("semester", "student")
          .order_by("semester__number"))
    for sr in qs:
        out[sr.student_id] = sr  # ascending order -> last write = latest semester
    return out


def rank_group(items):
    """items: [(student_id, Decimal score)] -> rows with competition ranking (1,2,2,4) and percentile."""
    ordered = sorted(items, key=lambda x: (-x[1], x[0]))
    n = len(ordered)
    counts = Counter(score for _, score in ordered)
    avg = sum((s for _, s in ordered), 0) / n
    rows, prev, rank = [], None, 0
    for pos, (sid, score) in enumerate(ordered, start=1):
        if score != prev:
            rank, prev = pos, score
        below = n - (rank - 1) - counts[score]
        rows.append({
            "student_id": sid, "rank": rank, "group_size": n, "score": score, "group_avg": q(avg, 4),
            "percentile": q(below * 100 / n, 2), "is_tied": counts[score] > 1,
        })
    return rows


@transaction.atomic
def recompute_rankings(triggered_by=None, scopes=None):
    scopes = list(scopes or ALL_SCOPES)
    bad = [s for s in scopes if s not in ALL_SCOPES]
    if bad:
        raise ValidationError({"scopes": f"Unknown scopes: {bad}. Valid: {ALL_SCOPES}"})
    run = RankingRun.objects.create(triggered_by=triggered_by, scopes=scopes)
    latest = latest_results_by_student()
    rows = []

    def emit(scope, key, semester_id, items):
        for r in rank_group(items):
            rows.append(RankHistory(run=run, scope=scope, scope_key=str(key), semester_id=semester_id, **r))

    if RankScope.COLLEGE in scopes:
        emit(RankScope.COLLEGE, "all", None, [(sid, sr.cgpa) for sid, sr in latest.items()])
    if RankScope.BRANCH in scopes:
        groups = defaultdict(list)
        for sid, sr in latest.items():
            groups[sr.student.branch_id].append((sid, sr.cgpa))
        for key, items in groups.items():
            emit(RankScope.BRANCH, key, None, items)
    if RankScope.YEAR in scopes:
        groups = defaultdict(list)
        for sid, sr in latest.items():
            groups[(sr.student.current_semester + 1) // 2].append((sid, sr.cgpa))
        for key, items in groups.items():
            emit(RankScope.YEAR, key, None, items)
    if RankScope.SEMESTER in scopes:
        groups = defaultdict(list)
        for sr in SemesterResult.objects.filter(student__status="ACTIVE"):
            groups[sr.semester_id].append((sr.student_id, sr.sgpa))
        for key, items in groups.items():
            emit(RankScope.SEMESTER, key, key, items)

    RankHistory.objects.filter(scope__in=scopes, is_current=True).update(is_current=False)
    RankHistory.objects.bulk_create(rows, batch_size=1000)
    run.student_count = len({r.student_id for r in rows})
    run.save(update_fields=["student_count"])
    log_action(triggered_by, "RANKING_RECOMPUTE", "RankingRun", run.id, {"scopes": scopes, "rows": len(rows)})
    return run


def _label(row):
    if row.scope == RankScope.COLLEGE:
        return "College"
    if row.scope == RankScope.BRANCH:
        return f"Branch: {row.student.branch.name}"
    if row.scope == RankScope.YEAR:
        return f"Year {row.scope_key}"
    return f"Semester {row.semester.number}" if row.semester else "Semester"


def my_rankings(student):
    """PRIVACY: returns only this student's own rank/score + aggregate benchmarks (never other students' data)."""
    min_size = settings.RANKING_MIN_GROUP_SIZE
    rows = (RankHistory.objects.filter(student=student, is_current=True)
            .select_related("student__branch", "semester").order_by("scope", "scope_key"))
    out = []
    for r in rows:
        benchmark = None
        if r.group_size >= min_size:  # k-anonymity: hide aggregates for tiny cohorts
            benchmark = {"group_average": float(q(r.group_avg, 2)), "difference_from_average": float(q(r.score - r.group_avg, 2))}
        out.append({
            "scope": r.scope, "label": _label(r), "rank": r.rank, "group_size": r.group_size, "percentile": float(r.percentile),
            "score": float(r.score), "is_tied": r.is_tied, "benchmark": benchmark, "computed_at": r.computed_at,
        })
    return out


def my_rank_history(student, scope=None):
    qs = RankHistory.objects.filter(student=student).select_related("student__branch", "semester", "run").order_by("-computed_at")
    if scope:
        qs = qs.filter(scope=scope)
    return [{"scope": r.scope, "label": _label(r), "rank": r.rank, "group_size": r.group_size, "percentile": float(r.percentile),
             "score": float(r.score), "is_current": r.is_current, "computed_at": r.computed_at} for r in qs[:200]]
