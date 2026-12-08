"""Scoring, persistence and automated alerts for at-risk students."""
from datetime import timedelta

from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from accounts.access import faculty_assignments  # noqa: F401  (re-exported for callers)
from accounts.models import Role, Student, User
from audit.services import log_action, notify

from . import ml, risk
from .features import FeatureTable
from .models import RiskAssessment, RiskLevel, TrainedModel

ALERT_TITLE = "At-risk alert"


def _recipients(student):
    from academics.models import FacultyAssignment

    faculty = User.objects.filter(is_active=True, faculty_profile__assignments__batch_id=student.batch_id,
                                  faculty_profile__assignments__is_active=True).distinct()
    admins = User.objects.filter(is_active=True, role=Role.ADMIN)
    return list({u.pk: u for u in [*faculty, *admins]}.values())


def _alert(student, result):
    msgs = "; ".join(f["message"] for f in result["factors"]) or "Multiple risk signals."
    for user in _recipients(student):  # one create() per recipient so notification signals (email) fire
        notify(user, f"{ALERT_TITLE}: {student.enrollment_no} is now HIGH risk",
               f"{student.full_name} — {msgs}. Probability {result['probability']:.0%}.", "ALERT")


def latest_by_student(student_ids):
    out = {}
    for a in RiskAssessment.objects.filter(student_id__in=list(student_ids)).order_by("computed_at", "id"):
        out[a.student_id] = a
    return out


@transaction.atomic
def assess_students(students, model_pair=None):
    """Score students, store a new RiskAssessment each, alert faculty/admin on a transition into HIGH."""
    students = list(students)
    if not students:
        return []
    pair = model_pair if model_pair is not None else ml.get_active(TrainedModel.Name.RISK)
    pair = pair if pair[0] is not None else None
    table = FeatureTable([s.id for s in students])
    prev = latest_by_student([s.id for s in students])
    created = []
    for s in students:
        feats = table.features(s.id, s.current_semester, current=True)
        res = risk.assess_features(feats, pair)
        obj = RiskAssessment.objects.create(
            student=s, level=res["level"], probability=res["probability"], rule_probability=res["rule_probability"],
            ml_probability=res["ml_probability"], factors=res["factors"], features=feats, model_id=res["model_id"])
        before = prev.get(s.id)
        if res["level"] == RiskLevel.HIGH and (before is None or before.level != RiskLevel.HIGH):
            _alert(s, res)
        created.append(obj)
    return created


def ensure_fresh(student_qs, max_age_hours=24):
    """Assess any scoped student with no recent assessment (keeps dashboards current without a scheduler)."""
    ids = list(student_qs.values_list("pk", flat=True)[:1000])
    cutoff = timezone.now() - timedelta(hours=max_age_hours)
    fresh = set(RiskAssessment.objects.filter(student_id__in=ids, computed_at__gte=cutoff).values_list("student_id", flat=True))
    stale = list(Student.objects.filter(pk__in=[i for i in ids if i not in fresh], status="ACTIVE").select_related("batch", "user"))
    return assess_students(stale)


def latest_assessments_qs(student_qs):
    newest = RiskAssessment.objects.filter(student=OuterRef("student")).order_by("-computed_at", "-id").values("id")[:1]
    return (RiskAssessment.objects.filter(student__in=student_qs.values("pk"), id=Subquery(newest))
            .select_related("student__user", "student__branch"))


def scan_all(actor=None):
    students = Student.objects.filter(status="ACTIVE").select_related("batch", "user")
    before = {a.student_id: a.level for a in latest_by_student(students.values_list("pk", flat=True)).values()}
    created = assess_students(students)
    counts = {lvl: sum(1 for a in created if a.level == lvl) for lvl in RiskLevel.values}
    new_high = sum(1 for a in created if a.level == RiskLevel.HIGH and before.get(a.student_id) != RiskLevel.HIGH)
    log_action(actor, "RISK_SCAN", "RiskAssessment", "", {"students": len(created), **counts, "new_high": new_high})
    return {"students": len(created), "counts": counts, "new_high_alerts": new_high}


def student_latest(student, max_age_minutes=60):
    last = latest_by_student([student.id]).get(student.id)
    if last and last.computed_at >= timezone.now() - timedelta(minutes=max_age_minutes):
        return last
    return assess_students([student])[0]
