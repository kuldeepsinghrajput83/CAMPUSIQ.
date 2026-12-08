import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai_engine.openai_harness import (
    DEFAULT_SCENARIOS,
    LLMError,
    OpenAIConfig,
    run_harness,
)


class Command(BaseCommand):
    help = "Run the OpenAI advisor client & evaluation harness (supports live OpenAI or deterministic offline mock mode)."

    def add_arguments(self, parser):
        parser.add_argument("--mode", choices=["auto", "mock", "live"], default="auto",
                            help="auto uses live OpenAI when an API key is configured, otherwise mock.")
        parser.add_argument("--api-key", default=None, help="OpenAI API key override (defaults to AI_LLM_API_KEY / OPENAI_API_KEY).")
        parser.add_argument("--base-url", default=None, help="OpenAI-compatible base URL override.")
        parser.add_argument("--model", default=None, help="Model override (e.g. gpt-4o-mini).")
        parser.add_argument("--scenario", action="append", default=[],
                            help="Run only named scenario(s). Repeatable. Use --list-scenarios to inspect names.")
        parser.add_argument("--list-scenarios", action="store_true", help="List built-in scenarios and exit.")
        parser.add_argument("--from-db", type=int, default=0, help="Also evaluate up to N active students from the database (de-identified).")
        parser.add_argument("--json-mode", choices=["json_schema", "json_object", "none"], default=None,
                            help="Structured output mode for Chat Completions.")
        parser.add_argument("--timeout", type=int, default=None, help="HTTP timeout in seconds.")
        parser.add_argument("--retries", type=int, default=None, help="Max transient retries.")
        parser.add_argument("--json", action="store_true", dest="as_json", help="Print full JSON report to stdout.")
        parser.add_argument("--output", default=None, help="Write JSON report to the given file path.")
        parser.add_argument("--strict", action="store_true", help="Exit with error if any scenario fails evaluation.")

    def handle(self, *args, **opts):
        if opts["list_scenarios"]:
            for sc in DEFAULT_SCENARIOS:
                self.stdout.write(f"- {sc.name}: {sc.description}")
            return

        selected = list(DEFAULT_SCENARIOS)
        if opts["scenario"]:
            wanted = set(opts["scenario"])
            by_name = {s.name: s for s in DEFAULT_SCENARIOS}
            unknown = sorted(wanted - set(by_name))
            if unknown:
                raise CommandError(f"Unknown scenario(s): {', '.join(unknown)}. Use --list-scenarios.")
            selected = [s for s in DEFAULT_SCENARIOS if s.name in wanted]

        cfg = OpenAIConfig.from_settings(
            api_key=opts["api_key"],
            base_url=opts["base_url"],
            model=opts["model"],
            timeout=opts["timeout"],
            max_retries=opts["retries"],
            json_mode=opts["json_mode"],
            allow_openai_env=True,
        )

        try:
            report = run_harness(
                mode=opts["mode"],
                config=cfg,
                scenarios=selected,
                from_db=max(0, int(opts["from_db"])),
            )
        except LLMError as exc:
            raise CommandError(f"OpenAI harness failed: {exc}") from exc

        if opts["output"]:
            out_path = Path(opts["output"])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

        if opts["as_json"]:
            self.stdout.write(json.dumps(report, indent=2))
        else:
            s = report["summary"]
            self.stdout.write(
                f"OpenAI Harness | mode={report['mode']} | model={report['model']} | "
                f"passed={s['passed']}/{s['total']} ({s['pass_rate_pct']}%) | "
                f"avg_latency={s['avg_latency_ms']}ms | tokens={s['total_tokens']}"
                + (f" | est_cost=${s['estimated_cost_usd']}" if s["estimated_cost_usd"] is not None else "")
            )
            for row in report["results"]:
                status = "PASS" if row["success"] else "FAIL"
                ev = row.get("evaluation") or {}
                detail = f"score={ev.get('score', 0)}% fmt={row.get('response_format') or '-'}"
                if row.get("error"):
                    detail = f"error={row['error']}"
                elif not row["success"]:
                    failed_checks = [c["name"] for c in ev.get("checks", []) if not c["passed"]]
                    detail += f" failed={failed_checks}"
                self.stdout.write(f"  [{status}] {row['name']} ({row['latency_ms']}ms, {row['total_tokens']} tok) — {detail}")

        if opts["strict"] and report["summary"]["failed"] > 0:
            raise CommandError(f"{report['summary']['failed']} harness scenario(s) failed.")
