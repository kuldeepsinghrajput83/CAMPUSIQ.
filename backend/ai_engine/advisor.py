"""AI study & career advisor. Real LLM when configured via env; otherwise a deterministic, data-driven plan."""
import json
import re
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from academics.services import semester_subject_outcomes
from attendance.services import student_overall, student_subject_wise
from growth.services import growth_score
from placements.services import bulk_student_metrics

from . import readiness as rd
from . import services as ai
from .models import AdvisorPlan
from .openai_harness import LLMError, OpenAIConfig, request_openai_plan

DEFAULTS = {"anthropic": ("https://api.anthropic.com", "claude-sonnet-5-5"), "openai": ("https://api.openai.com/v1", "gpt-4o-mini")}


def llm_config():
    provider = str(getattr(settings, "AI_LLM_PROVIDER", "anthropic")).lower()
    base, model = DEFAULTS.get(provider, DEFAULTS["openai"])
    return {
        "provider": provider,
        "key": getattr(settings, "AI_LLM_API_KEY", "") or "",
        "base_url": (getattr(settings, "AI_LLM_BASE_URL", "") or base).rstrip("/"),
        "model": getattr(settings, "AI_LLM_MODEL", "") or model,
        "timeout": int(getattr(settings, "AI_LLM_TIMEOUT", 25)),
        "max_tokens": int(getattr(settings, "AI_LLM_MAX_TOKENS", 1400)),
        "temperature": float(getattr(settings, "AI_LLM_TEMPERATURE", 0.2)),
        "max_retries": int(getattr(settings, "AI_LLM_MAX_RETRIES", 2)),
        "retry_backoff": float(getattr(settings, "AI_LLM_RETRY_BACKOFF", 0.0 if getattr(settings, "TESTING", False) else 0.5)),
        "json_mode": str(getattr(settings, "AI_OPENAI_JSON_MODE", "json_schema")).lower(),
    }


def build_context(student):
    """De-identified facts only: no name, enrollment number, email or phone ever leaves the server."""
    metrics = bulk_student_metrics([student.id])[student.id]
    sems = list(student.semester_results.order_by("semester__number").select_related("semester"))
    weak = []
    if sems:
        try:
            weak = sorted((o for o in semester_subject_outcomes(student, sems[-1].semester) if o["complete"]), key=lambda o: o["percent"])[:3]
        except Exception:
            weak = []
    cur = student.course.semesters.filter(number=student.current_semester).first()
    current_marks = []
    if cur:
        try:
            current_marks = [o for o in semester_subject_outcomes(student, cur) if o["internal_max"] and o["internal_marks"] is not None]
        except Exception:
            current_marks = []
    last_risk = ai.student_latest(student)
    ready = rd.readiness(student, metrics)
    overall = student_overall(student)
    subjects = student_subject_wise(student)
    return {
        "current_semester": student.current_semester, "cgpa": metrics["cgpa"], "sgpa_history": [float(s.sgpa) for s in sems][-6:],
        "active_backlogs": metrics["backlogs"], "attendance_overall_pct": overall["percentage"], "attendance_requirement_pct": settings.ATTENDANCE_LOW_THRESHOLD,
        "attendance_by_subject": [{"subject": s["subject_code"], "name": s["subject_name"], "pct": s["percentage"], "present": s["present"], "absent": s["absent"], "leave": s["leave"]} for s in subjects],
        "weak_subjects_last_result": [{"subject": o["subject_code"], "name": o["subject_name"], "percent": o["percent"], "grade": o["grade"]} for o in weak],
        "current_internal_marks": [{"subject": o["subject_code"], "name": o["subject_name"], "internal": f'{o["internal_marks"]}/{o["internal_max"]}'} for o in current_marks],
        "risk": {"level": last_risk.level, "factors": [f["message"] for f in last_risk.factors]},
        "placement_readiness": {"pct": ready["readiness_pct"], "label": ready["label"], "gaps": [g["recommendation"] for g in ready["gaps"]]},
        "growth_score": growth_score(student)["score"],
    }


def classes_needed(present, absent, leave, target):
    p = present + (leave if settings.ATTENDANCE_LEAVE_COUNTS_AS_PRESENT else 0)
    t = target / 100
    if t >= 1 or (p + absent) == 0 or p / (p + absent) >= t:
        return 0
    return int(-(-(t * (p + absent) - p) // (1 - t)))  # ceil


def fallback_plan(ctx):
    """Deterministic plan built only from the context numbers."""
    pri, subj_focus = [], []
    req = ctx["attendance_requirement_pct"]
    low_att = sorted((s for s in ctx["attendance_by_subject"] if s["pct"] is not None and s["pct"] < req), key=lambda s: s["pct"])
    for s in low_att[:3]:
        n = classes_needed(s["present"], s["absent"], s["leave"], req)
        pri.append({"area": "Attendance", "action": f"Attend every {s['subject']} class; about {n} consecutive present classes are needed to reach {req:.0f}%.",
                    "why": f"{s['subject']} attendance is {s['pct']:.0f}%, below the {req:.0f}% requirement.", "timeframe": "Next 3–4 weeks"})
    if ctx["active_backlogs"]:
        pri.append({"area": "Backlogs", "action": f"Schedule a fixed weekly slot to clear your {ctx['active_backlogs']} active backlog(s) and register for the earliest re-exam.",
                    "why": "Backlogs lower your CGPA and block many placement drives.", "timeframe": "Before the next exam cycle"})
    for w in ctx["weak_subjects_last_result"]:
        if w["percent"] < 60:
            subj_focus.append({"subject": f"{w['subject']} — {w['name']}", "action": f"Re-do the previous papers and fix concept gaps (last result {w['percent']:.0f}%, grade {w['grade']})."})
    weak_int = sorted((m for m in ctx["current_internal_marks"]), key=lambda m: float(m["internal"].split("/")[0]) / float(m["internal"].split("/")[1]))[:2]
    for m in weak_int:
        a, b = (float(x) for x in m["internal"].split("/"))
        if a / b < 0.5:
            subj_focus.append({"subject": f"{m['subject']} — {m['name']}", "action": f"Internal marks are {m['internal']}; meet the faculty and target at least 60% in the next internal."})
    h = ctx["sgpa_history"]
    if len(h) >= 2 and h[-1] < h[-2]:
        pri.append({"area": "Academics", "action": f"Find what changed since SGPA fell from {h[-2]:.2f} to {h[-1]:.2f}: list subjects that dropped and review study routine with a mentor.",
                    "why": "A downward SGPA trend is an early warning for the next semester.", "timeframe": "This week"})
    career = [g for g in ctx["placement_readiness"]["gaps"][:3]]
    if not pri:
        pri.append({"area": "Momentum", "action": "Keep attendance above the requirement and revise each unit within a week of teaching.", "why": "No major academic risk detected.", "timeframe": "Ongoing"})
    level = ctx["risk"]["level"]
    summary = (f"Risk level: {level}. CGPA {ctx['cgpa']:.2f}; " if ctx["cgpa"] is not None else f"Risk level: {level}. No published CGPA yet; ") + \
              f"placement readiness {ctx['placement_readiness']['pct']:.0f}% ({ctx['placement_readiness']['label']}). " + \
              ("Main concerns: " + "; ".join(ctx["risk"]["factors"]) + "." if ctx["risk"]["factors"] else "No major risk factors right now.")
    names = [s["subject"] for s in low_att] or [w["subject"] for w in ctx["weak_subjects_last_result"]] or ["your weakest subject"]
    weekly = [
        {"week": 1, "focus": "Stabilise", "tasks": [p["action"] for p in pri[:2]] or ["Plan the semester timetable."]},
        {"week": 2, "focus": "Weak subjects", "tasks": [f"Two focused 90-minute sessions on {n}." for n in names[:2]]},
        {"week": 3, "focus": "Practice", "tasks": ["Attempt a timed past paper for your weakest subject.", "Review mistakes and update notes."]},
        {"week": 4, "focus": "Career & review", "tasks": (career[:2] or ["Update your project and skill list."]) + ["Review progress and re-check attendance."]},
    ]
    return {"summary": summary, "priorities": pri[:5], "subject_focus": subj_focus[:4], "weekly_plan": weekly,
            "career": career, "note": "Generated from your records by deterministic rules."}


SYSTEM = ("You are a careful academic advisor for a university student. Use ONLY the facts in the JSON the user sends; never invent marks, "
          "subjects or deadlines. Respond with ONLY a JSON object with keys: summary (string), priorities (list of {area, action, why, timeframe}), "
          "subject_focus (list of {subject, action}), weekly_plan (list of 4 {week, focus, tasks[]}), career (list of strings). Be specific, kind and brief.")


def _post(url, headers, body, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — URL is operator-configured
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raise LLMError(f"http_{e.code}")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise LLMError("network_error")
    except ValueError:
        raise LLMError("bad_response")


def call_llm_with_meta(ctx, cfg=None):
    cfg = cfg or llm_config()
    user = "Student facts (JSON):\n" + json.dumps(ctx, default=str)
    if cfg["provider"] == "anthropic":
        data = _post(f"{cfg['base_url']}/v1/messages", {"x-api-key": cfg["key"], "anthropic-version": "2023-06-01"},
                     {"model": cfg["model"], "max_tokens": cfg["max_tokens"], "system": SYSTEM, "messages": [{"role": "user", "content": user}]}, cfg["timeout"])
        text = "".join(b.get("text", "") for b in data.get("content", []) if isinstance(b, dict))
        return parse_plan(text), {"provider": "anthropic", "model": cfg["model"], "attempts": 1}

    defaults = llm_config()
    openai_cfg = OpenAIConfig(
        api_key=cfg.get("key", ""),
        base_url=str(cfg.get("base_url") or defaults["base_url"]).rstrip("/"),
        model=str(cfg.get("model") or defaults["model"]),
        timeout=int(cfg.get("timeout", defaults["timeout"])),
        max_tokens=int(cfg.get("max_tokens", defaults["max_tokens"])),
        temperature=float(cfg.get("temperature", defaults["temperature"])),
        max_retries=int(cfg.get("max_retries", defaults["max_retries"])),
        retry_backoff=float(cfg.get("retry_backoff", defaults["retry_backoff"])),
        json_mode=str(cfg.get("json_mode", defaults["json_mode"])),
    )
    res = request_openai_plan(
        SYSTEM,
        user,
        openai_cfg,
        parser_fn=parse_plan,
        urlopen_fn=urllib.request.urlopen,
    )
    meta = {
        "provider": cfg.get("provider", "openai"),
        "model": res.model,
        "latency_ms": res.latency_ms,
        "attempts": res.attempts,
        "response_format": res.response_format,
        "prompt_tokens": res.prompt_tokens,
        "completion_tokens": res.completion_tokens,
        "total_tokens": res.total_tokens,
        "estimated_cost_usd": res.estimated_cost_usd,
    }
    return res.plan, meta


def call_llm(ctx, cfg=None):
    plan, _ = call_llm_with_meta(ctx, cfg)
    return plan


def _s(v, n=400):
    return re.sub(r"\s+", " ", str(v)).strip()[:n]


def parse_plan(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise LLMError("no_json")
    try:
        obj = json.loads(m.group(0))
    except ValueError:
        raise LLMError("invalid_json")
    pri = [p for p in obj.get("priorities", []) if isinstance(p, dict) and p.get("action")]
    if not isinstance(obj.get("summary"), str) or not pri:
        raise LLMError("schema_mismatch")
    return {
        "summary": _s(obj["summary"], 800),
        "priorities": [{k: _s(p.get(k, ""), 300) for k in ("area", "action", "why", "timeframe")} for p in pri[:6]],
        "subject_focus": [{"subject": _s(p.get("subject", ""), 120), "action": _s(p.get("action", ""), 300)} for p in obj.get("subject_focus", []) if isinstance(p, dict)][:6],
        "weekly_plan": [{"week": int(p.get("week", i + 1)) if str(p.get("week", i + 1)).isdigit() else i + 1, "focus": _s(p.get("focus", ""), 100),
                         "tasks": [_s(t, 250) for t in p.get("tasks", []) if isinstance(t, (str, int, float))][:6]} for i, p in enumerate(obj.get("weekly_plan", [])) if isinstance(p, dict)][:6],
        "career": [_s(c, 300) for c in obj.get("career", []) if isinstance(c, str)][:6],
    }


def generate(student):
    ctx = build_context(student)
    cfg = llm_config()
    if not cfg["key"]:
        return AdvisorPlan.objects.create(student=student, source="FALLBACK", plan=fallback_plan(ctx), fallback_reason="no_api_key")
    try:
        plan = call_llm(ctx, cfg)
        return AdvisorPlan.objects.create(student=student, source="LLM", plan=plan, llm_model=cfg["model"])
    except LLMError as e:
        return AdvisorPlan.objects.create(student=student, source="FALLBACK", plan=fallback_plan(ctx), fallback_reason=f"llm_error:{e}")


def get_plan(student, refresh=False):
    """Cached for AI_ADVISOR_COOLDOWN_MINUTES (cost control); refresh only regenerates after the cooldown."""
    last = student.advisor_plans.first()
    cooldown = timedelta(minutes=int(getattr(settings, "AI_ADVISOR_COOLDOWN_MINUTES", 60)))
    if last and (not refresh or timezone.now() - last.created_at < cooldown):
        return last, False
    return generate(student), True
