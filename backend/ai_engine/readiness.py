"""Placement readiness %: transparent weighted score (optionally blended with a model trained on real outcomes) + gap advice."""
from django.conf import settings

from academics.models import Backlog
from academics.services import semester_subject_outcomes
from growth.models import VerificationStatus
from growth.services import CREDIT
from placements.models import ApplicationStatus, DriveStatus, PlacementApplication, PlacementDrive
from placements.services import bulk_student_metrics, check_eligibility

from . import ml
from .models import TrainedModel

NAMES = ["cgpa", "active_backlogs", "skill_points", "projects", "internship_credits"]
DEFAULT_W = {"cgpa": 30, "backlogs": 15, "skills": 20, "projects": 15, "internships": 20}
DEFAULT_T = {"cgpa": 8.0, "skill_points": 12, "projects": 3, "internships": 2}


def _w():
    return {**DEFAULT_W, **getattr(settings, "AI_READINESS_WEIGHTS", {})}


def _t():
    return {**DEFAULT_T, **getattr(settings, "AI_READINESS_TARGETS", {})}


def features(student, metrics=None):
    m = metrics or bulk_student_metrics([student.id])[student.id]
    return {
        "cgpa": m["cgpa"], "active_backlogs": m["backlogs"], "skill_points": sum(student.skills.values_list("level", flat=True)),
        "projects": student.projects.count(),
        "internship_credits": sum(CREDIT[s] for s in student.internships.values_list("verification_status", flat=True)),
    }


def components(f):
    t = _t()
    cg = 0.0 if f["cgpa"] is None else min(100.0, f["cgpa"] / t["cgpa"] * 100)
    bl = {0: 100.0, 1: 60.0, 2: 30.0}.get(f["active_backlogs"], 0.0)
    return {"cgpa": cg, "backlogs": bl, "skills": min(100.0, f["skill_points"] / t["skill_points"] * 100),
            "projects": min(100.0, f["projects"] / t["projects"] * 100), "internships": min(100.0, f["internship_credits"] / t["internships"] * 100)}


def _gaps(student, f, comps):
    t, w = _t(), _w()
    out = []
    if comps["cgpa"] < 100:
        if f["cgpa"] is None:
            msg = "No published CGPA yet — complete your semester results."
        else:
            msg = f"Raise CGPA from {f['cgpa']:.2f} towards {t['cgpa']:.1f} (+{t['cgpa'] - f['cgpa']:.2f})."
            try:
                sem = student.semester_results.order_by("-semester__number").first()
                weak = sorted(semester_subject_outcomes(student, sem.semester), key=lambda o: o["percent"])[:2] if sem else []
                if weak:
                    msg += " Weakest recent subjects: " + ", ".join(f"{o['subject_code']} ({o['percent']:.0f}%)" for o in weak) + "."
            except Exception:  # grading rule missing etc.: advice still valid without subject detail
                pass
        out.append(("cgpa", msg))
    if comps["backlogs"] < 100:
        codes = list(Backlog.objects.filter(student=student, status="ACTIVE").values_list("subject__code", flat=True))
        out.append(("backlogs", f"Clear {f['active_backlogs']} active backlog(s): {', '.join(codes)}. Most drives allow few or none."))
    if comps["skills"] < 100:
        need = t["skill_points"] - f["skill_points"]
        out.append(("skills", f"You have {f['skill_points']} skill points (Beginner=1 … Expert=4); target {t['skill_points']}. Add ~{max(1, round(need / 3))} more skill(s) at Advanced level or level up existing ones."))
    if comps["projects"] < 100:
        k = max(1, round(t["projects"] - f["projects"]))
        out.append(("projects", f"Complete {k} more project(s) ({f['projects']}/{t['projects']:g}) and publish them with a repository link."))
    if comps["internships"] < 100:
        out.append(("internships", f"Earn {t['internships'] - f['internship_credits']:.1f} more internship credit(s) ({f['internship_credits']:g}/{t['internships']:g}); have pending ones verified by faculty."))
    out.sort(key=lambda x: w[x[0]] * (100 - comps[x[0]]), reverse=True)
    return [{"priority": i + 1, "area": a, "recommendation": m} for i, (a, m) in enumerate(out)]


def _drive_gaps(student, metrics):
    applied = set(student.placement_applications.values_list("drive_id", flat=True))
    rows = []
    for d in PlacementDrive.objects.filter(status=DriveStatus.OPEN).exclude(id__in=applied).select_related("company").prefetch_related("allowed_branches"):
        e = check_eligibility(student, d, metrics)
        failing = [r for r in e["reasons"] if not r["passed"]]
        if not failing or any(r["code"] in ("branch", "department", "student_active", "drive_open", "deadline") for r in failing):
            continue  # not fixable by the student (or already eligible)
        rows.append({"drive_id": d.id, "company": d.company.name, "title": d.title, "package_lpa": float(d.package_lpa), "needs": [r["message"] for r in failing]})
    return sorted(rows, key=lambda r: (len(r["needs"]), -r["package_lpa"]))[:5]


def label_for(pct):
    return "Ready" if pct >= 75 else "Almost ready" if pct >= 50 else "Building"


def readiness(student, metrics=None, with_advice=True):
    metrics = metrics or bulk_student_metrics([student.id])[student.id]
    f = features(student, metrics)
    comps = components(f)
    w = _w()
    rule_pct = sum(w[k] * v for k, v in comps.items()) / sum(w.values())
    obj, pipe = ml.get_active(TrainedModel.Name.READINESS)
    ml_pct = None
    if pipe is not None:
        ml_pct = ml.predict(pipe, ml.to_vector(f, obj.feature_names)) * 100
    mix = float(getattr(settings, "AI_READINESS_BLEND_ML", 0.5))
    pct = rule_pct if ml_pct is None else (1 - mix) * rule_pct + mix * ml_pct
    out = {
        "readiness_pct": round(pct, 1), "label": label_for(pct), "rule_pct": round(rule_pct, 1),
        "ml_pct": None if ml_pct is None else round(ml_pct, 1),
        "components": [{"key": k, "weight": w[k], "score": round(v, 1)} for k, v in comps.items()], "inputs": f,
    }
    if with_advice:
        out["gaps"] = _gaps(student, f, comps)
        out["drive_gaps"] = _drive_gaps(student, metrics)
    return out


def train(algorithm="logistic"):
    from accounts.models import Student

    ids = list(PlacementApplication.objects.values_list("student_id", flat=True).distinct())
    placed = set(PlacementApplication.objects.filter(status=ApplicationStatus.SELECTED).values_list("student_id", flat=True))
    X, y = [], []
    for s in Student.objects.filter(id__in=ids).select_related("user"):
        X.append(ml.to_vector(features(s), NAMES))
        y.append(1 if s.id in placed else 0)
    return ml.train_and_store(TrainedModel.Name.READINESS, X, y, NAMES, algorithm, min_samples=getattr(settings, "AI_MIN_READINESS_SAMPLES", 30))
