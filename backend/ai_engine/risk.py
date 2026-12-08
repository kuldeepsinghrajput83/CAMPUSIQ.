"""At-risk predictor: transparent rule score blended with a trained ML probability."""
from django.conf import settings

from . import ml
from .features import FEATURES, LABELS
from .models import RiskLevel, TrainedModel

DIRECTION = {"attendance_pct": -1, "internal_pct": -1, "sgpa_drop": 1, "active_backlogs": 1}


def thresholds():
    return {"high": 0.6, "medium": 0.3, **getattr(settings, "AI_RISK_THRESHOLDS", {})}


def level_for(p):
    t = thresholds()
    return RiskLevel.HIGH if p >= t["high"] else RiskLevel.MEDIUM if p >= t["medium"] else RiskLevel.LOW


def rule_points(f):
    """{feature: (points, message)} — only features that add risk."""
    out = {}
    a, i, d, b = f["attendance_pct"], f["internal_pct"], f["sgpa_drop"], f["active_backlogs"]
    if a is not None:
        pts = 0.40 if a < 50 else 0.30 if a < 60 else 0.15 if a < 75 else 0
        if pts:
            out["attendance_pct"] = (pts, f"Attendance is {a:.0f}%" + (" (critical, below 50%)" if a < 50 else " (below the 75% requirement)" if a < 75 else ""))
    if i is not None:
        pts = 0.30 if i < 35 else 0.20 if i < 50 else 0.08 if i < 60 else 0
        if pts:
            out["internal_pct"] = (pts, f"Internal marks average {i:.0f}%")
    if d and d > 0:
        pts = 0.20 if d >= 2 else 0.12 if d >= 1 else 0.05 if d >= 0.5 else 0
        if pts:
            out["sgpa_drop"] = (pts, f"SGPA dropped by {d:.2f} compared with the previous semester")
    if b:
        pts = 0.30 if b >= 3 else 0.20 if b == 2 else 0.10
        out["active_backlogs"] = (pts, f"{b} active backlog{'s' if b != 1 else ''}")
    return out


def assess_features(features, model_pair=None):
    """Hybrid score. model_pair=(TrainedModel, pipeline) from ml.get_active('RISK'); None => rules only."""
    pts = rule_points(features)
    rule_prob = min(1.0, sum(p for p, _ in pts.values()))
    obj, pipe = model_pair if model_pair else (None, None)
    ml_prob, contrib = None, {}
    if pipe is not None:
        names = obj.feature_names
        vec = ml.to_vector(features, names)
        ml_prob = ml.predict(pipe, vec)
        contrib = dict(zip(names, ml.contributions(pipe, vec, [DIRECTION[n] for n in names])))
    w = float(getattr(settings, "AI_RISK_BLEND_ML", 0.6))
    prob = rule_prob if ml_prob is None else (1 - w) * rule_prob + w * ml_prob
    level = level_for(prob)
    if rule_prob >= float(getattr(settings, "AI_RISK_RULE_OVERRIDE_HIGH", 0.75)):
        level = RiskLevel.HIGH  # hard rules can never be diluted by the model
    rule_total = sum(p for p, _ in pts.values())
    ml_total = sum(max(c, 0) for c in contrib.values())
    factors = []
    for name in FEATURES:
        p_rule = pts.get(name, (0, ""))[0]
        c = max(contrib.get(name, 0), 0)
        shares = []
        if rule_total:
            shares.append(p_rule / rule_total)
        if ml_total:
            shares.append(c / ml_total)
        score = sum(shares) / len(shares) if shares else 0
        if score <= 0:
            continue
        value = features[name]
        msg = pts[name][1] if name in pts else f"The model flags {LABELS[name].lower()} ({value if value is not None else 'n/a'}) as a risk signal"
        factors.append({"feature": name, "label": LABELS[name], "value": value, "rule_points": round(p_rule, 3),
                        "ml_contribution": round(contrib[name], 3) if name in contrib else None, "share": round(score, 3), "message": msg})
    factors.sort(key=lambda x: x["share"], reverse=True)
    return {"level": level, "probability": round(prob, 4), "rule_probability": round(rule_prob, 4),
            "ml_probability": None if ml_prob is None else round(ml_prob, 4), "factors": factors[:3],
            "model_id": obj.id if obj else None}


def train(algorithm=None):
    from .features import training_rows

    algorithm = algorithm or getattr(settings, "AI_RISK_MODEL", "logistic")
    rows, y = training_rows()
    X = [ml.to_vector(r, FEATURES) for r in rows]
    return ml.train_and_store(TrainedModel.Name.RISK, X, y, FEATURES, algorithm)
