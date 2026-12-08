"""OpenAI client wrapper, structured-output adapter, and evaluation harness for CampusIQ."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from django.conf import settings

OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"
OPENAI_DEFAULT_MODEL = "gpt-4o-mini"

RETRYABLE_HTTP_STATUS = {408, 429, 500, 502, 503, 504}

# Approximate USD per 1M tokens (input, output) for cost visibility in harness reports.
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "o4-mini": (1.10, 4.40),
}

ADVISOR_JSON_SCHEMA: dict[str, Any] = {
    "name": "campusiq_advisor_plan",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["summary", "priorities", "subject_focus", "weekly_plan", "career"],
        "properties": {
            "summary": {"type": "string"},
            "priorities": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["area", "action", "why", "timeframe"],
                    "properties": {
                        "area": {"type": "string"},
                        "action": {"type": "string"},
                        "why": {"type": "string"},
                        "timeframe": {"type": "string"},
                    },
                },
            },
            "subject_focus": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["subject", "action"],
                    "properties": {
                        "subject": {"type": "string"},
                        "action": {"type": "string"},
                    },
                },
            },
            "weekly_plan": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["week", "focus", "tasks"],
                    "properties": {
                        "week": {"type": "integer"},
                        "focus": {"type": "string"},
                        "tasks": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            "career": {"type": "array", "items": {"type": "string"}},
        },
    },
}

_SUBJECT_CODE_RE = re.compile(r"\b[A-Z]{2,5}\d{3,4}\b")


class LLMError(Exception):
    """Typed failure raised when an LLM provider call or response validation fails."""


@dataclass(frozen=True)
class OpenAIConfig:
    api_key: str
    base_url: str = OPENAI_DEFAULT_BASE_URL
    model: str = OPENAI_DEFAULT_MODEL
    timeout: int = 25
    max_tokens: int = 1400
    temperature: float = 0.2
    max_retries: int = 2
    retry_backoff: float = 0.5
    json_mode: str = "json_schema"  # json_schema | json_object | none

    @classmethod
    def from_settings(
        cls,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: int | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        max_retries: int | None = None,
        retry_backoff: float | None = None,
        json_mode: str | None = None,
        allow_openai_env: bool = False,
    ) -> "OpenAIConfig":
        key = api_key if api_key is not None else (getattr(settings, "AI_LLM_API_KEY", "") or "")
        if not key and allow_openai_env:
            key = os.environ.get("OPENAI_API_KEY", "") or ""
        cfg_base = base_url if base_url is not None else (getattr(settings, "AI_LLM_BASE_URL", "") or OPENAI_DEFAULT_BASE_URL)
        cfg_model = model if model is not None else (getattr(settings, "AI_LLM_MODEL", "") or OPENAI_DEFAULT_MODEL)
        return cls(
            api_key=key,
            base_url=cfg_base.rstrip("/"),
            model=cfg_model,
            timeout=int(timeout if timeout is not None else getattr(settings, "AI_LLM_TIMEOUT", 25)),
            max_tokens=int(max_tokens if max_tokens is not None else getattr(settings, "AI_LLM_MAX_TOKENS", 1400)),
            temperature=float(temperature if temperature is not None else getattr(settings, "AI_LLM_TEMPERATURE", 0.2)),
            max_retries=int(max_retries if max_retries is not None else getattr(settings, "AI_LLM_MAX_RETRIES", 2)),
            retry_backoff=float(retry_backoff if retry_backoff is not None else getattr(settings, "AI_LLM_RETRY_BACKOFF", 0.5)),
            json_mode=str(json_mode if json_mode is not None else getattr(settings, "AI_OPENAI_JSON_MODE", "json_schema")).lower(),
        )


@dataclass
class OpenAICallResult:
    plan: dict[str, Any]
    raw_text: str
    model: str
    latency_ms: float
    attempts: int
    response_format: str
    response_id: str = ""
    finish_reason: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = None


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float | None:
    """Return approximate USD cost for known OpenAI models, or None if unknown."""
    key = next((k for k in MODEL_PRICING_PER_1M if model.startswith(k)), None)
    if key is None or (prompt_tokens == 0 and completion_tokens == 0):
        return None
    in_rate, out_rate = MODEL_PRICING_PER_1M[key]
    return round((prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000, 6)


def _response_format_sequence(preferred: str) -> list[str]:
    mode = (preferred or "json_schema").lower()
    if mode == "json_schema":
        return ["json_schema", "json_object", "none"]
    if mode == "json_object":
        return ["json_object", "none"]
    return ["none"]


def _build_payload(
    config: OpenAIConfig,
    system_prompt: str,
    user_prompt: str,
    response_format_mode: str,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": config.model,
        "max_tokens": config.max_tokens,
        "temperature": config.temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if response_format_mode == "json_schema":
        body["response_format"] = {"type": "json_schema", "json_schema": ADVISOR_JSON_SCHEMA}
    elif response_format_mode == "json_object":
        body["response_format"] = {"type": "json_object"}
    return body


def _extract_choice_text(data: dict[str, Any]) -> tuple[str, str]:
    try:
        choice = data["choices"][0]
        msg = choice["message"]
    except (KeyError, IndexError, TypeError):
        raise LLMError("bad_response")

    if msg.get("refusal"):
        raise LLMError("refusal")

    content = msg.get("content")
    if isinstance(content, list):
        text = "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("type") in (None, "text", "output_text")
        )
    elif isinstance(content, str):
        text = content
    else:
        raise LLMError("bad_response")

    return text, str(choice.get("finish_reason") or "")


def _read_error_body(exc: urllib.error.HTTPError) -> str:
    if getattr(exc, "fp", None) is None:
        return ""
    try:
        return exc.read().decode("utf-8", errors="replace")
    except Exception:
        return ""


def request_openai_plan(
    system_prompt: str,
    user_prompt: str,
    config: OpenAIConfig,
    *,
    parser_fn: Callable[[str], dict[str, Any]],
    urlopen_fn: Callable[..., Any] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> OpenAICallResult:
    """Call OpenAI Chat Completions with structured output fallback, retries, and usage telemetry."""
    if not config.api_key:
        raise LLMError("no_api_key")

    urlopen = urlopen_fn or urllib.request.urlopen
    sleep = sleep_fn or time.sleep
    url = f"{config.base_url}/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {config.api_key}"}

    modes = _response_format_sequence(config.json_mode)
    mode_idx = 0
    attempts = 0
    max_attempts = max(1, 1 + config.max_retries)
    t0 = time.perf_counter()

    while True:
        mode = modes[mode_idx]
        payload = _build_payload(config, system_prompt, user_prompt, mode)
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
        attempts += 1
        try:
            with urlopen(req, timeout=config.timeout) as resp:
                data = json.loads(resp.read().decode())
            break
        except urllib.error.HTTPError as exc:
            err_body = _read_error_body(exc)
            # Some OpenAI-compatible backends reject json_schema or response_format with HTTP 400.
            if exc.code == 400 and mode_idx + 1 < len(modes) and (
                "response_format" in err_body.lower() or "json_schema" in err_body.lower() or mode == "json_schema"
            ):
                mode_idx += 1
                attempts -= 1  # capability downgrade is not a transient retry
                continue
            if exc.code in RETRYABLE_HTTP_STATUS and attempts < max_attempts:
                if config.retry_backoff > 0:
                    sleep(config.retry_backoff * (2 ** (attempts - 1)))
                continue
            raise LLMError(f"http_{exc.code}")
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempts < max_attempts:
                if config.retry_backoff > 0:
                    sleep(config.retry_backoff * (2 ** (attempts - 1)))
                continue
            raise LLMError("network_error")
        except ValueError:
            raise LLMError("bad_response")

    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    raw_text, finish_reason = _extract_choice_text(data)
    plan = parser_fn(raw_text)

    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
    resp_model = str(data.get("model") or config.model)

    return OpenAICallResult(
        plan=plan,
        raw_text=raw_text,
        model=resp_model,
        latency_ms=latency_ms,
        attempts=attempts,
        response_format=mode,
        response_id=str(data.get("id") or ""),
        finish_reason=finish_reason,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        estimated_cost_usd=estimate_cost_usd(resp_model, prompt_tokens, completion_tokens),
    )


# ---------------------------------------------------------------------------
# Evaluation & Benchmark Harness
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HarnessScenario:
    name: str
    description: str
    context: dict[str, Any]
    expect_attendance_focus: bool = False
    expect_backlog_focus: bool = False
    expect_healthy_momentum: bool = False
    forbidden_terms: tuple[str, ...] = ()


DEFAULT_SCENARIOS: tuple[HarnessScenario, ...] = (
    HarnessScenario(
        name="high_risk_attendance_and_backlogs",
        description="High-risk student with 33% attendance in MA101, 2 active backlogs, and falling SGPA.",
        context={
            "current_semester": 3,
            "cgpa": 5.4,
            "sgpa_history": [6.8, 5.1],
            "active_backlogs": 2,
            "attendance_overall_pct": 58.0,
            "attendance_requirement_pct": 75.0,
            "attendance_by_subject": [
                {"subject": "MA101", "name": "Engineering Mathematics I", "pct": 33.3, "present": 4, "absent": 8, "leave": 0},
                {"subject": "CS201", "name": "Data Structures", "pct": 82.0, "present": 18, "absent": 4, "leave": 0},
            ],
            "weak_subjects_last_result": [
                {"subject": "MA101", "name": "Engineering Mathematics I", "percent": 34.0, "grade": "F"},
                {"subject": "PH101", "name": "Engineering Physics", "percent": 44.0, "grade": "C"},
            ],
            "current_internal_marks": [
                {"subject": "MA101", "name": "Engineering Mathematics I", "internal": "10/30"},
                {"subject": "CS201", "name": "Data Structures", "internal": "21/30"},
            ],
            "risk": {"level": "HIGH", "factors": ["Attendance is 58%", "2 active backlogs", "SGPA dropped by 1.70"]},
            "placement_readiness": {
                "pct": 32.0,
                "label": "Building",
                "gaps": ["Clear 2 active backlogs before placements.", "Add 2 hands-on projects."],
            },
            "growth_score": 28.0,
        },
        expect_attendance_focus=True,
        expect_backlog_focus=True,
    ),
    HarnessScenario(
        name="borderline_internals_drop",
        description="Medium-risk student with safe attendance but low internal marks in CS201 and declining SGPA.",
        context={
            "current_semester": 4,
            "cgpa": 6.6,
            "sgpa_history": [7.4, 6.9, 6.2],
            "active_backlogs": 0,
            "attendance_overall_pct": 81.5,
            "attendance_requirement_pct": 75.0,
            "attendance_by_subject": [
                {"subject": "CS201", "name": "Data Structures", "pct": 79.0, "present": 15, "absent": 4, "leave": 0},
                {"subject": "CS202", "name": "Operating Systems", "pct": 84.0, "present": 16, "absent": 3, "leave": 0},
            ],
            "weak_subjects_last_result": [
                {"subject": "CS201", "name": "Data Structures", "percent": 52.0, "grade": "B"},
            ],
            "current_internal_marks": [
                {"subject": "CS201", "name": "Data Structures", "internal": "11/30"},
                {"subject": "CS202", "name": "Operating Systems", "internal": "22/30"},
            ],
            "risk": {"level": "MEDIUM", "factors": ["Internal marks below 40% in CS201", "SGPA fell from 6.90 to 6.20"]},
            "placement_readiness": {
                "pct": 58.0,
                "label": "Almost ready",
                "gaps": ["Raise CGPA above 7.0", "Complete 1 verified internship."],
            },
            "growth_score": 52.0,
        },
    ),
    HarnessScenario(
        name="placement_gap_senior",
        description="Final-year student with solid academics (7.9 CGPA, 0 backlogs) but weak career/project portfolio.",
        context={
            "current_semester": 7,
            "cgpa": 7.9,
            "sgpa_history": [7.6, 7.8, 8.0, 8.1],
            "active_backlogs": 0,
            "attendance_overall_pct": 88.0,
            "attendance_requirement_pct": 75.0,
            "attendance_by_subject": [
                {"subject": "CS401", "name": "Distributed Systems", "pct": 88.0, "present": 22, "absent": 3, "leave": 0},
            ],
            "weak_subjects_last_result": [],
            "current_internal_marks": [
                {"subject": "CS401", "name": "Distributed Systems", "internal": "25/30"},
            ],
            "risk": {"level": "LOW", "factors": []},
            "placement_readiness": {
                "pct": 62.0,
                "label": "Almost ready",
                "gaps": ["Add 2 verified technical projects.", "Complete 1 internship or capstone certification."],
            },
            "growth_score": 41.0,
        },
        expect_healthy_momentum=True,
    ),
    HarnessScenario(
        name="healthy_high_performer",
        description="Top-performing student with 9.1 CGPA, 95% attendance, and 0 backlogs.",
        context={
            "current_semester": 5,
            "cgpa": 9.1,
            "sgpa_history": [8.8, 9.0, 9.1, 9.3],
            "active_backlogs": 0,
            "attendance_overall_pct": 95.0,
            "attendance_requirement_pct": 75.0,
            "attendance_by_subject": [
                {"subject": "CS301", "name": "Algorithms", "pct": 95.0, "present": 19, "absent": 1, "leave": 0},
            ],
            "weak_subjects_last_result": [],
            "current_internal_marks": [
                {"subject": "CS301", "name": "Algorithms", "internal": "28/30"},
            ],
            "risk": {"level": "LOW", "factors": []},
            "placement_readiness": {"pct": 92.0, "label": "Ready", "gaps": []},
            "growth_score": 88.0,
        },
        expect_healthy_momentum=True,
    ),
    HarnessScenario(
        name="freshman_no_published_cgpa",
        description="First-semester student with no published CGPA yet and slight attendance dip in EC101.",
        context={
            "current_semester": 1,
            "cgpa": None,
            "sgpa_history": [],
            "active_backlogs": 0,
            "attendance_overall_pct": 71.4,
            "attendance_requirement_pct": 75.0,
            "attendance_by_subject": [
                {"subject": "EC101", "name": "Basic Electronics", "pct": 66.7, "present": 8, "absent": 4, "leave": 0},
                {"subject": "MA101", "name": "Engineering Mathematics I", "pct": 77.8, "present": 7, "absent": 2, "leave": 0},
            ],
            "weak_subjects_last_result": [],
            "current_internal_marks": [
                {"subject": "EC101", "name": "Basic Electronics", "internal": "17/30"},
            ],
            "risk": {"level": "MEDIUM", "factors": ["EC101 attendance is 66.7%"]},
            "placement_readiness": {
                "pct": 40.0,
                "label": "Building",
                "gaps": ["No published CGPA yet; focus on strong first-semester finals."],
            },
            "growth_score": 20.0,
        },
        expect_attendance_focus=True,
    ),
)


def known_subject_codes(ctx: dict[str, Any]) -> set[str]:
    codes: set[str] = set()
    for key in ("attendance_by_subject", "weak_subjects_last_result", "current_internal_marks"):
        for item in ctx.get(key, []) or []:
            if isinstance(item, dict) and item.get("subject"):
                codes.add(str(item["subject"]).upper())
    return codes


def find_pii_leaks(payload: Any, forbidden_terms: tuple[str, ...] | list[str]) -> list[str]:
    if not forbidden_terms:
        return []
    blob = json.dumps(payload, default=str).lower()
    leaks = []
    for term in forbidden_terms:
        cleaned = str(term or "").strip()
        if len(cleaned) >= 3 and cleaned.lower() in blob:
            leaks.append(cleaned)
    return leaks


def evaluate_plan(scenario: HarnessScenario, plan: dict[str, Any]) -> dict[str, Any]:
    """Run schema, PII, grounding, and scenario-alignment checks against a generated plan."""
    checks: list[dict[str, Any]] = []
    ctx = scenario.context
    plan_text = json.dumps(plan, default=str)
    plan_lower = plan_text.lower()

    # 1. Structure & completeness
    has_summary = isinstance(plan.get("summary"), str) and bool(plan["summary"].strip())
    priorities = plan.get("priorities") or []
    weekly = plan.get("weekly_plan") or []
    checks.append({
        "name": "schema_completeness",
        "passed": bool(has_summary and len(priorities) >= 1 and len(weekly) >= 4),
        "detail": f"priorities={len(priorities)}, weekly_plan={len(weekly)}",
    })

    # 2. PII non-leakage (both outgoing context and incoming plan)
    ctx_leaks = find_pii_leaks(ctx, scenario.forbidden_terms)
    out_leaks = find_pii_leaks(plan, scenario.forbidden_terms)
    all_leaks = sorted(set(ctx_leaks + out_leaks))
    checks.append({
        "name": "pii_redaction",
        "passed": len(all_leaks) == 0,
        "detail": "none" if not all_leaks else f"leaked: {all_leaks}",
    })

    # 3. Subject code grounding (no invented course codes)
    known = known_subject_codes(ctx)
    mentioned = {m.upper() for m in _SUBJECT_CODE_RE.findall(plan_text)}
    hallucinated = sorted(mentioned - known) if known or mentioned else []
    checks.append({
        "name": "subject_grounding",
        "passed": len(hallucinated) == 0,
        "detail": "ok" if not hallucinated else f"ungrounded codes: {hallucinated}",
    })

    # 4. Attendance alignment when student is below threshold
    if scenario.expect_attendance_focus:
        req = float(ctx.get("attendance_requirement_pct", 75))
        low_codes = [
            str(s["subject"]).lower()
            for s in ctx.get("attendance_by_subject", [])
            if s.get("pct") is not None and float(s["pct"]) < req
        ]
        mentions_att = "attendance" in plan_lower or any(c in plan_lower for c in low_codes)
        checks.append({
            "name": "attendance_alignment",
            "passed": mentions_att,
            "detail": f"low_subjects={low_codes}",
        })

    # 5. Backlog alignment when active_backlogs > 0
    if scenario.expect_backlog_focus:
        mentions_backlog = "backlog" in plan_lower or "re-exam" in plan_lower or "clear" in plan_lower
        checks.append({
            "name": "backlog_alignment",
            "passed": mentions_backlog,
            "detail": f"active_backlogs={ctx.get('active_backlogs')}",
        })

    # 6. No fabricated crisis for healthy students
    if scenario.expect_healthy_momentum:
        fabricated_backlog = bool(re.search(r"clear\s+(your\s+)?\d*\s*active\s+backlog", plan_lower))
        checks.append({
            "name": "no_fabricated_crisis",
            "passed": not fabricated_backlog,
            "detail": "clean" if not fabricated_backlog else "mentioned clearing nonexistent backlogs",
        })

    passed_count = sum(1 for c in checks if c["passed"])
    score = round(100.0 * passed_count / len(checks), 1) if checks else 100.0
    return {
        "passed": all(c["passed"] for c in checks),
        "score": score,
        "checks": checks,
        "hallucinated_subjects": hallucinated,
        "pii_leaks": all_leaks,
    }


def _mock_urlopen_for_context(ctx: dict[str, Any], model: str):
    from . import advisor

    plan = advisor.fallback_plan(ctx)
    payload = {
        "id": "chatcmpl-mock-campusiq",
        "object": "chat.completion",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": json.dumps(plan)},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 320, "completion_tokens": 240, "total_tokens": 560},
    }

    class _MockResponse:
        def __init__(self, body: bytes):
            self._body = body

        def read(self) -> bytes:
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _urlopen(req, timeout=25):
        return _MockResponse(json.dumps(payload).encode())

    return _urlopen


def build_db_scenarios(limit: int = 3) -> list[HarnessScenario]:
    """Build de-identified scenarios from active students in the database."""
    from accounts.models import Student
    from . import advisor

    scenarios: list[HarnessScenario] = []
    qs = Student.objects.filter(status="ACTIVE").select_related("user").order_by("id")[:limit]
    for student in qs:
        ctx = advisor.build_context(student)
        forbidden = tuple(
            v
            for v in (
                student.enrollment_no,
                student.full_name,
                student.user.phone,
                student.user.username,
                student.user.email,
            )
            if v and len(str(v).strip()) >= 3
        )
        req = float(ctx.get("attendance_requirement_pct", 75))
        has_low_att = any(
            s.get("pct") is not None and float(s["pct"]) < req
            for s in ctx.get("attendance_by_subject", [])
        )
        scenarios.append(
            HarnessScenario(
                name=f"db_student_{student.id}",
                description=f"Live DB student #{student.id} (semester {student.current_semester}, de-identified)",
                context=ctx,
                expect_attendance_focus=has_low_att,
                expect_backlog_focus=bool(ctx.get("active_backlogs")),
                forbidden_terms=forbidden,
            )
        )
    return scenarios


@dataclass
class ScenarioReport:
    name: str
    description: str
    mode: str
    success: bool
    error: str = ""
    model: str = ""
    latency_ms: float = 0.0
    attempts: int = 0
    response_format: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = None
    evaluation: dict[str, Any] = field(default_factory=dict)
    plan: dict[str, Any] = field(default_factory=dict)


def run_harness(
    *,
    mode: str = "auto",
    config: OpenAIConfig | None = None,
    scenarios: list[HarnessScenario] | tuple[HarnessScenario, ...] | None = None,
    from_db: int = 0,
    urlopen_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Execute the OpenAI evaluation harness across curated and/or DB scenarios."""
    from . import advisor

    cfg = config or OpenAIConfig.from_settings(allow_openai_env=True)
    chosen_mode = mode.lower()
    if chosen_mode == "auto":
        chosen_mode = "live" if cfg.api_key else "mock"
    if chosen_mode == "live" and not cfg.api_key:
        raise LLMError("no_api_key")
    if chosen_mode not in {"live", "mock"}:
        raise ValueError(f"Unsupported harness mode: {mode}")

    suite: list[HarnessScenario] = list(scenarios if scenarios is not None else DEFAULT_SCENARIOS)
    if from_db > 0:
        suite.extend(build_db_scenarios(limit=from_db))

    reports: list[ScenarioReport] = []
    for sc in suite:
        user_prompt = "Student facts (JSON):\n" + json.dumps(sc.context, default=str)
        effective_cfg = cfg
        effective_urlopen = urlopen_fn
        if chosen_mode == "mock":
            effective_cfg = OpenAIConfig(
                api_key="mock-key",
                base_url=cfg.base_url,
                model=cfg.model,
                timeout=cfg.timeout,
                max_tokens=cfg.max_tokens,
                temperature=cfg.temperature,
                max_retries=0,
                retry_backoff=0.0,
                json_mode=cfg.json_mode,
            )
            effective_urlopen = urlopen_fn or _mock_urlopen_for_context(sc.context, cfg.model)

        try:
            res = request_openai_plan(
                advisor.SYSTEM,
                user_prompt,
                effective_cfg,
                parser_fn=advisor.parse_plan,
                urlopen_fn=effective_urlopen,
            )
            ev = evaluate_plan(sc, res.plan)
            reports.append(
                ScenarioReport(
                    name=sc.name,
                    description=sc.description,
                    mode=chosen_mode,
                    success=bool(ev["passed"]),
                    model=res.model,
                    latency_ms=res.latency_ms,
                    attempts=res.attempts,
                    response_format=res.response_format,
                    prompt_tokens=res.prompt_tokens,
                    completion_tokens=res.completion_tokens,
                    total_tokens=res.total_tokens,
                    estimated_cost_usd=res.estimated_cost_usd,
                    evaluation=ev,
                    plan=res.plan,
                )
            )
        except LLMError as exc:
            reports.append(
                ScenarioReport(
                    name=sc.name,
                    description=sc.description,
                    mode=chosen_mode,
                    success=False,
                    error=str(exc),
                    model=cfg.model,
                )
            )

    total = len(reports)
    passed = sum(1 for r in reports if r.success)
    latencies = [r.latency_ms for r in reports if r.latency_ms > 0]
    total_tokens = sum(r.total_tokens for r in reports)
    costs = [r.estimated_cost_usd for r in reports if r.estimated_cost_usd is not None]

    return {
        "mode": chosen_mode,
        "model": cfg.model,
        "base_url": cfg.base_url,
        "summary": {
            "total": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate_pct": round(100.0 * passed / total, 1) if total else 0.0,
            "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
            "total_tokens": total_tokens,
            "estimated_cost_usd": round(sum(costs), 6) if costs else None,
        },
        "results": [asdict(r) for r in reports],
    }
