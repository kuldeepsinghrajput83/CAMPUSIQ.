import io
import json
import tempfile
import urllib.error
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from ai_engine import advisor, openai_harness
from ai_engine.openai_harness import (
    DEFAULT_SCENARIOS,
    HarnessScenario,
    LLMError,
    OpenAIConfig,
    evaluate_plan,
    request_openai_plan,
    run_harness,
)

from .base import BaseAPITest, make_student


class _FakeHTTPResp:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


SAMPLE_PLAN = {
    "summary": "Focus on MA101 attendance and clearing active backlogs.",
    "priorities": [
        {
            "area": "Attendance",
            "action": "Attend all upcoming MA101 classes.",
            "why": "Attendance is 33.3%, below 75%.",
            "timeframe": "Next 3 weeks",
        },
        {
            "area": "Backlogs",
            "action": "Schedule weekly backlog revision.",
            "why": "2 active backlogs reduce CGPA.",
            "timeframe": "This semester",
        },
    ],
    "subject_focus": [{"subject": "MA101", "action": "Solve past internal papers."}],
    "weekly_plan": [
        {"week": 1, "focus": "Attendance recovery", "tasks": ["Attend MA101"]},
        {"week": 2, "focus": "Backlog prep", "tasks": ["Review MA101 basics"]},
        {"week": 3, "focus": "Practice", "tasks": ["Timed test"]},
        {"week": 4, "focus": "Review", "tasks": ["Check progress"]},
    ],
    "career": ["Add 2 hands-on projects."],
}


class OpenAIClientTests(SimpleTestCase):
    def _cfg(self, **kwargs):
        defaults = dict(
            api_key="sk-test",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
            max_retries=2,
            retry_backoff=0.0,
            json_mode="json_schema",
        )
        defaults.update(kwargs)
        return OpenAIConfig(**defaults)

    def test_structured_output_and_usage_telemetry(self):
        seen_bodies = []

        def fake_urlopen(req, timeout=25):
            seen_bodies.append(json.loads(req.data.decode()))
            return _FakeHTTPResp(
                {
                    "id": "chatcmpl-123",
                    "model": "gpt-4o-mini",
                    "choices": [
                        {
                            "message": {"content": json.dumps(SAMPLE_PLAN)},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 250, "completion_tokens": 150, "total_tokens": 400},
                }
            )

        res = request_openai_plan(
            advisor.SYSTEM,
            "Student facts",
            self._cfg(),
            parser_fn=advisor.parse_plan,
            urlopen_fn=fake_urlopen,
        )
        self.assertEqual(seen_bodies[0]["response_format"]["type"], "json_schema")
        self.assertEqual(res.response_format, "json_schema")
        self.assertEqual(res.attempts, 1)
        self.assertEqual(res.total_tokens, 400)
        self.assertEqual(res.response_id, "chatcmpl-123")
        self.assertIsNotNone(res.estimated_cost_usd)
        self.assertEqual(res.plan["priorities"][0]["area"], "Attendance")

    def test_downgrades_response_format_on_http_400(self):
        modes_seen = []

        def fake_urlopen(req, timeout=25):
            body = json.loads(req.data.decode())
            modes_seen.append(body.get("response_format", {}).get("type", "none"))
            if len(modes_seen) == 1:
                raise urllib.error.HTTPError(
                    req.full_url, 400, "Bad Request", {}, io.BytesIO(b'{"error":"json_schema unsupported"}')
                )
            return _FakeHTTPResp(
                {"choices": [{"message": {"content": json.dumps(SAMPLE_PLAN)}, "finish_reason": "stop"}]}
            )

        res = request_openai_plan(
            advisor.SYSTEM,
            "Student facts",
            self._cfg(json_mode="json_schema"),
            parser_fn=advisor.parse_plan,
            urlopen_fn=fake_urlopen,
        )
        self.assertEqual(modes_seen, ["json_schema", "json_object"])
        self.assertEqual(res.response_format, "json_object")
        self.assertEqual(res.attempts, 1)

    def test_retries_transient_429_then_succeeds(self):
        calls = {"n": 0}

        def fake_urlopen(req, timeout=25):
            calls["n"] += 1
            if calls["n"] == 1:
                raise urllib.error.HTTPError(req.full_url, 429, "Rate limit", {}, None)
            return _FakeHTTPResp(
                {"choices": [{"message": {"content": [{"type": "text", "text": json.dumps(SAMPLE_PLAN)}]}}]}
            )

        res = request_openai_plan(
            advisor.SYSTEM,
            "Student facts",
            self._cfg(max_retries=2),
            parser_fn=advisor.parse_plan,
            urlopen_fn=fake_urlopen,
        )
        self.assertEqual(calls["n"], 2)
        self.assertEqual(res.attempts, 2)

    def test_refusal_raises_typed_llm_error(self):
        def fake_urlopen(req, timeout=25):
            return _FakeHTTPResp({"choices": [{"message": {"refusal": "Cannot comply"}}]})

        with self.assertRaises(LLMError) as ctx:
            request_openai_plan(
                advisor.SYSTEM,
                "Student facts",
                self._cfg(),
                parser_fn=advisor.parse_plan,
                urlopen_fn=fake_urlopen,
            )
        self.assertEqual(str(ctx.exception), "refusal")

    @override_settings(AI_LLM_API_KEY="k", AI_LLM_PROVIDER="openai", AI_LLM_MODEL="gpt-4o-mini")
    def test_advisor_call_llm_with_meta_exposes_telemetry(self):
        payload = {
            "id": "chatcmpl-meta",
            "model": "gpt-4o-mini",
            "choices": [{"message": {"content": json.dumps(SAMPLE_PLAN)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 80, "total_tokens": 180},
        }
        with patch("ai_engine.advisor.urllib.request.urlopen", return_value=_FakeHTTPResp(payload)):
            plan, meta = advisor.call_llm_with_meta(DEFAULT_SCENARIOS[0].context)
        self.assertEqual(plan["summary"], SAMPLE_PLAN["summary"])
        self.assertEqual(meta["total_tokens"], 180)
        self.assertEqual(meta["provider"], "openai")


class EvaluationAndHarnessTests(SimpleTestCase):
    def test_evaluate_plan_detects_hallucinated_subjects_and_pii(self):
        sc = HarnessScenario(
            name="pii_and_grounding",
            description="Check grounding and PII detection",
            context=DEFAULT_SCENARIOS[0].context,
            expect_attendance_focus=True,
            expect_backlog_focus=True,
            forbidden_terms=("EN0042", "Alice"),
        )
        bad_plan = {
            **SAMPLE_PLAN,
            "summary": "Alice (EN0042) should focus on ZZ999 immediately.",
        }
        ev = evaluate_plan(sc, bad_plan)
        self.assertFalse(ev["passed"])
        self.assertIn("ZZ999", ev["hallucinated_subjects"])
        self.assertEqual(sorted(ev["pii_leaks"]), ["Alice", "EN0042"])

    def test_evaluate_plan_passes_grounded_plan(self):
        ev = evaluate_plan(DEFAULT_SCENARIOS[0], SAMPLE_PLAN)
        self.assertTrue(ev["passed"])
        self.assertEqual(ev["score"], 100.0)

    def test_run_harness_mock_mode_passes_all_default_scenarios(self):
        report = run_harness(mode="mock")
        self.assertEqual(report["mode"], "mock")
        self.assertEqual(report["summary"]["total"], len(DEFAULT_SCENARIOS))
        self.assertEqual(report["summary"]["failed"], 0)
        self.assertEqual(report["summary"]["pass_rate_pct"], 100.0)

    @override_settings(AI_LLM_API_KEY="")
    def test_run_harness_live_without_key_raises(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}, clear=False):
            with self.assertRaises(LLMError) as ctx:
                run_harness(mode="live", config=OpenAIConfig.from_settings(api_key="", allow_openai_env=True))
        self.assertEqual(str(ctx.exception), "no_api_key")


class HarnessIntegrationAndCommandTests(BaseAPITest):
    def test_run_harness_from_db_strips_pii(self):
        make_student(self.w, 1)
        make_student(self.w, 2)
        report = run_harness(mode="mock", scenarios=[], from_db=2)
        self.assertEqual(report["summary"]["total"], 2)
        self.assertEqual(report["summary"]["passed"], 2)
        for row in report["results"]:
            self.assertEqual(row["evaluation"]["pii_leaks"], [])

    def test_management_command_json_and_output_file(self):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmpdir:
            report_file = Path(tmpdir) / "harness_report.json"
            call_command(
                "openai_harness",
                "--mode",
                "mock",
                "--strict",
                "--json",
                "--output",
                str(report_file),
                stdout=out,
            )
            parsed_stdout = json.loads(out.getvalue())
            parsed_file = json.loads(report_file.read_text(encoding="utf-8"))
        self.assertEqual(parsed_stdout["summary"]["passed"], len(DEFAULT_SCENARIOS))
        self.assertEqual(parsed_file["summary"]["failed"], 0)

    def test_management_command_list_and_unknown_scenario(self):
        out = io.StringIO()
        call_command("openai_harness", "--list-scenarios", stdout=out)
        self.assertIn("high_risk_attendance_and_backlogs", out.getvalue())

        with self.assertRaises(CommandError):
            call_command("openai_harness", "--mode", "mock", "--scenario", "does_not_exist")
