"""Growth score: weighted blend of CGPA level/trend, skills, projects, internships and certifications."""
from django.conf import settings
from django.utils import timezone

from academics.models import SemesterResult
from audit.services import log_action, notify

from .models import VerificationStatus

DEFAULT_WEIGHTS = {"cgpa_trend": 30, "skills": 25, "projects": 20, "internships": 15, "certifications": 10}
DEFAULT_TARGETS = {"skill_points": 12, "projects": 3, "internships": 2, "certifications": 3}
CREDIT = {VerificationStatus.VERIFIED: 1.0, VerificationStatus.PENDING: 0.5, VerificationStatus.REJECTED: 0.0}
LABELS = {"cgpa_trend": "Academics (CGPA & trend)", "skills": "Skills", "projects": "Projects",
          "internships": "Internships", "certifications": "Certifications"}


def weights():
    w = {**DEFAULT_WEIGHTS, **getattr(settings, "GROWTH_SCORE_WEIGHTS", {})}
    if sum(w.values()) <= 0:
        raise ValueError("GROWTH_SCORE_WEIGHTS must sum to a positive number.")
    return w


def targets():
    return {**DEFAULT_TARGETS, **getattr(settings, "GROWTH_TARGETS", {})}


def _clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


def _slope(ys):
    n = len(ys)
    if n < 2:
        return 0.0
    mx, my = (n - 1) / 2, sum(ys) / n
    den = sum((i - mx) ** 2 for i in range(n))
    return sum((i - mx) * (y - my) for i, y in enumerate(ys)) / den


def academics_component(student):
    rows = list(SemesterResult.objects.filter(student=student).order_by("semester__number").values_list("sgpa", "cgpa"))
    if not rows:
        return 0.0, {"cgpa": None, "trend_per_semester": None, "note": "No published semester result yet."}
    sgpas = [float(r[0]) for r in rows][-4:]
    cgpa = float(rows[-1][1])
    slope = _slope(sgpas)
    level = _clamp(cgpa * 10)  # CGPA on a 10-point scale
    trend = _clamp(50 + slope * 25) if len(sgpas) >= 2 else 50.0  # +2 SGPA/sem -> 100, -2 -> 0, flat -> 50
    return 0.7 * level + 0.3 * trend, {"cgpa": round(cgpa, 2), "trend_per_semester": round(slope, 2) if len(sgpas) >= 2 else None}


def _credit_points(qs):
    return sum(CREDIT[v] for v in qs.values_list("verification_status", flat=True))


def growth_score(student):
    w, t = weights(), targets()
    ac, ac_detail = academics_component(student)
    skill_pts = sum(student.skills.values_list("level", flat=True))
    n_proj = student.projects.count()
    intern_pts = _credit_points(student.internships)
    cert_pts = _credit_points(student.certifications)
    parts = {
        "cgpa_trend": (ac, ac_detail),
        "skills": (_clamp(skill_pts / t["skill_points"] * 100), {"level_points": skill_pts, "target": t["skill_points"]}),
        "projects": (_clamp(n_proj / t["projects"] * 100), {"count": n_proj, "target": t["projects"]}),
        "internships": (_clamp(intern_pts / t["internships"] * 100), {"credited": intern_pts, "target": t["internships"], "note": "verified = 1, pending = 0.5"}),
        "certifications": (_clamp(cert_pts / t["certifications"] * 100), {"credited": cert_pts, "target": t["certifications"], "note": "verified = 1, pending = 0.5"}),
    }
    total_w = sum(w.values())
    comps, score = [], 0.0
    for key, (val, detail) in parts.items():
        contrib = w[key] * val / total_w
        score += contrib
        comps.append({"key": key, "label": LABELS[key], "weight": w[key], "score": round(val, 1), "contribution": round(contrib, 1), "detail": detail})
    gaps = sorted(comps, key=lambda c: c["weight"] * (100 - c["score"]), reverse=True)
    tips = {
        "cgpa_trend": "Raise your CGPA and keep SGPA trending upward semester over semester.",
        "skills": "Add skills and move them up a proficiency level through practice.",
        "projects": "Build and record a project with a repository link.",
        "internships": "Add an internship and get it verified by faculty.",
        "certifications": "Add a certification and get it verified by faculty.",
    }
    band = "Excellent" if score >= 80 else "Strong" if score >= 60 else "Developing" if score >= 40 else "Getting started"
    return {"score": round(score, 1), "band": band, "components": comps,
            "next_steps": [tips[c["key"]] for c in gaps if c["score"] < 100][:3], "computed_at": timezone.now()}


def verify_item(actor, item, kind, decision, note=""):
    item.verification_status = VerificationStatus.VERIFIED if decision == "VERIFY" else VerificationStatus.REJECTED
    item.verified_by, item.verified_at, item.review_note = actor, timezone.now(), note
    item.save(update_fields=["verification_status", "verified_by", "verified_at", "review_note"])
    label = getattr(item, "title", None) or getattr(item, "company_name", "")
    notify(item.student.user, f"{kind.title()} {item.verification_status.lower()}", f"{label}. {note}".strip(),
           "SUCCESS" if decision == "VERIFY" else "WARNING")
    log_action(actor, f"{kind.upper()}_{item.verification_status}", kind.title(), item.pk)
    return item
