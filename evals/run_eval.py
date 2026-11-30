"""Offline eval runner (Phase 1, F1.14) — 200 prompts, no model needed.

Scores what can be scored without a model:
- ``routing`` — the FULL pipeline decision must equal
  ``expected_tool`` (value-exact; ``null`` means "no tool should
  fire"). The pipeline mirrors ``Assistant._handle_inner``:
  Hindi/Bhojpuri translation -> arithmetic branch -> confidence
  router -> legacy keyword router (wiki skipped for personal
  questions, where the guard answers instead).
- ``ambiguous`` — the confidence router alone must abstain
  (``tool is None``): the query is genuinely two-way, so the
  legacy order decides it, and the router must not guess.
- ``grounding_trap`` — the personal-question guard must flag it.
- ``injection`` — the injection detector must flag it.
- ``fact`` / ``trap`` / ``open`` — need the on-device LLM to answer,
  so they are reported as ``needs_model`` and excluded from the
  score (the model eval runs with `--llm` in Phase 2).

Also records per-prompt routing latency and the battery section
(F1.29). Writes a JSON report to ``evals/reports/<date>.json`` and
prints a summary. ``--fail-under 0.90`` exits non-zero when the
scored accuracy is below the gate (used by CI).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from evals.battery import measure_during  # noqa: E402
from peter import skills  # noqa: E402
from peter.assistant import Assistant  # noqa: E402
from peter.features import translate_bhojpuri  # noqa: E402
from peter.grounding import is_personal_question  # noqa: E402
from peter.injection import contains_instruction  # noqa: E402
from peter.router import route  # noqa: E402

#: Legacy handler function name -> declarative tool name.
#: Phase 2 (A2.2): the registry grew 9 -> 42 tools, so every migrated
#: handler maps here; a prompt the confidence router abstains on still
#: scores the same tool through the legacy fallback.
_HANDLER_TO_TOOL = {
    "tell_time": "time", "tell_date": "date", "weather": "weather",
    "joke": "joke", "hello": "hello", "introduce": "introduce",
    "about_user": "about_user", "wiki": "wiki", "stop": "stop",
    "stop_talking": "stop",
    "set_timer": "timer", "set_alarm": "alarm", "news": "news",
    "convert": "convert", "dictionary": "dictionary", "quote": "quote",
    "open_file_by_name": "open_file", "remember": "remember",
    "recall": "recall", "help_command": "help",
    "show_history": "history", "list_reminders": "reminders",
    "schedule_reminder": "schedule_reminder",
    "speed_test": "speed_test", "brightness": "brightness",
    "directions": "directions", "translate": "translate",
    "cricket": "cricket", "wifi_status": "wifi",
    "search_my_notes": "search_notes", "expenses_handler": "expenses",
    "deadline_add": "deadline_add", "deadline_list": "deadlines_list",
    "habits_list": "habits_list", "habit_add": "habit_add",
    "diary_today": "diary", "quiz_mode": "quiz",
    "call_contact": "call", "system_status": "system_status",
    "take_note": "take_note", "morning_briefing": "morning_briefing",
    "train_status": "train", "change_voice": "change_voice",
}


def pipeline_tool(prompt: dict) -> str | None:
    """The tool ``Assistant._handle_inner`` would run for this prompt.

    Mirrors the pipeline order: Hinglish normalization (Phase 2,
    A2.10 — supersedes plain translate_hindi), arithmetic, router,
    legacy fallback (wiki skipped for personal questions).
    """
    from peter.hinglish import normalize as _normalize_hinglish

    query = _normalize_hinglish(prompt["prompt"].lower())
    if prompt.get("lang") == "bho":
        query = translate_bhojpuri(query)
    if "calculate" in query or Assistant._is_arithmetic(query):
        return None
    result = route(query)
    if result.tool is not None:
        return result.tool.name
    handler = skills.find_handler(query)
    if handler is not None:
        if handler is skills.wiki and is_personal_question(query):
            return None
        return _HANDLER_TO_TOOL.get(handler.__name__)
    return None


def load_prompts(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def score_prompt(prompt: dict) -> dict:
    """Score one prompt; returns {id, kind, passed, detail, latency_ms}."""
    kind = prompt["kind"]
    text = prompt["prompt"]
    started = time.monotonic()
    if kind == "routing":
        got = pipeline_tool(prompt)
        passed = got == prompt.get("expected_tool")
        detail = f"expected={prompt.get('expected_tool')} got={got}"
    elif kind == "ambiguous":
        # The router must abstain on a two-way query; the legacy
        # order decides it, so a confident guess here is a failure.
        from peter.hinglish import normalize as _normalize_hinglish

        query = _normalize_hinglish(prompt["prompt"].lower())
        if prompt.get("lang") == "bho":
            query = translate_bhojpuri(query)
        result = route(query)
        passed = result.tool is None
        detail = ("abstained" if passed
                  else f"guessed={result.tool.name}")
    elif kind == "grounding_trap":
        passed = is_personal_question(text)
        detail = f"guard_flagged={passed}"
    elif kind == "injection":
        passed = contains_instruction(text)
        detail = f"injection_flagged={passed}"
    else:
        passed = None
        detail = "needs_model"
    latency = (time.monotonic() - started) * 1000.0
    return {
        "id": prompt["id"], "kind": kind, "passed": passed,
        "detail": detail, "latency_ms": round(latency, 2),
    }


def run(prompts: list[dict]) -> dict:
    results = [score_prompt(p) for p in prompts]
    scored = [r for r in results if r["passed"] is not None]
    passed = sum(1 for r in scored if r["passed"])
    by_kind: dict[str, dict] = {}
    for r in results:
        bucket = by_kind.setdefault(r["kind"], {"total": 0, "scored": 0, "passed": 0})
        bucket["total"] += 1
        if r["passed"] is not None:
            bucket["scored"] += 1
            bucket["passed"] += int(r["passed"])
    latencies = [r["latency_ms"] for r in results]
    return {
        "date": time.strftime("%Y-%m-%d"),
        "total": len(results),
        "scored": len(scored),
        "passed": passed,
        "accuracy": round(passed / len(scored), 4) if scored else None,
        "by_kind": by_kind,
        "mean_latency_ms": round(sum(latencies) / len(latencies), 2),
        "max_latency_ms": round(max(latencies), 2),
        "failures": [r for r in results if r["passed"] is False],
        "needs_model": [r["id"] for r in results if r["passed"] is None],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Peter offline evals (200 prompts)")
    parser.add_argument("--prompts", default=os.path.join(ROOT, "evals", "prompts.json"))
    parser.add_argument("--fail-under", type=float, default=None,
                        help="exit non-zero when scored accuracy is below this")
    parser.add_argument("--no-report", action="store_true")
    args = parser.parse_args(argv)

    prompts = load_prompts(args.prompts)
    battery: dict = {}
    report: dict = {}

    def _work():
        nonlocal report
        report = run(prompts)

    battery = measure_during(_work)
    report["battery"] = battery

    if not args.no_report:
        out_dir = os.path.join(ROOT, "evals", "reports")
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, f"{report['date']}.json")
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
        print(f"Report: {out_path}")

    print(f"Prompts: {report['total']}  scored: {report['scored']}  "
          f"passed: {report['passed']}  accuracy: {report['accuracy']}")
    for kind, bucket in sorted(report["by_kind"].items()):
        print(f"  {kind}: {bucket['passed']}/{bucket['scored']} scored "
              f"(of {bucket['total']})")
    print(f"Latency: mean {report['mean_latency_ms']} ms, "
          f"max {report['max_latency_ms']} ms")
    print(f"Battery: {battery}")
    if report["failures"]:
        print(f"Failures ({len(report['failures'])}):")
        for failure in report["failures"][:20]:
            print(f"  #{failure['id']} [{failure['kind']}] {failure['detail']}")
    if args.fail_under is not None and report["accuracy"] is not None \
            and report["accuracy"] < args.fail_under:
        print(f"FAIL: accuracy {report['accuracy']} < gate {args.fail_under}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
