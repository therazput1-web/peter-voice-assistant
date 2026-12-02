"""PETER 5.0 Phase 3 task 3.6 — 34-tool probe (real Qwen2.5-1.5B, temp 0.0).

Probes the grouped 34-tool prompt (config D34: the 14 original
tools + the 20 new ones) with 3 prompts per tool — a clean prompt,
a variant with different phrasing, and a third phrasing — and
reports value-exact accuracy per tool and per config. Ship bar
(same as v3.7.0/v3.8.0/P3): >= 90% value-exact on a config. A
config that misses the bar does NOT ship — the miss is reported
honestly instead of shipped anyway.

Also runs the edge cases directly against the validator (no
model): an invalid value, a missing required argument, and an
ambiguous input per new tool. The model probe cannot produce
those — the model is asked for well-formed calls — so the
validator edge cases are the third leg of every tool's probe set:
clean prompt (model), variant phrasing (model), edge case
(validator, direct).

Configs:
- D34: all 34 tools (102 prompts).
- D14: the 14 original tools with the new prompt text (42
  prompts) — regression check that the wider prompt did not
  degrade the tools that measured 42/42 on 1 Dec 2026.

"Value-exact" means the validated (action, args) equals the
expected pair after ``validate_tool_call`` normalisation.
"Action-correct" is the looser count (right tool, wrong args) —
reported for diagnosis, never as the ship metric.

Usage: python scripts/probe_tools_v50.py [--configs D34,D14]
Writes evals/reports/tools-YYYY-MM-DD.json and prints the table.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from peter.function_calling import (  # noqa: E402
    MULTI_TOOL_TOOLS,
    build_grouped_tool_prompt,
    parse_tool_call,
    validate_tool_call,
)
from peter.llm import LocalLLM  # noqa: E402

_TODAY = datetime.date.today().isoformat()

#: tool -> [(user text, expected (action, args))]. Expected args are
#: the POST-validation form. The 14 original tools reuse the exact
#: v4.0 probe prompts (``scripts/probe_tools_v40.py``) so the D14
#: regression number is comparable; the 20 new tools get 3 prompts
#: each (clean, variant, third phrasing). Dates are fixed future
#: dates (Dec 2026) except train status, which uses "today" — the
#: validator normalises it to the current date. The PNR numbers
#: below are FICTIONAL (1234567890 etc.) — never a real PNR.
PROMPTS: dict[str, list[tuple[str, dict]]] = {
    "set_timer": [
        ("set a timer for 5 minutes", {"minutes": 5}),
        ("timer for 10 minutes", {"minutes": 10}),
        ("set timer 3 minutes", {"minutes": 3}),
    ],
    "set_alarm": [
        ("set an alarm for 6:30", {"time": "06:30"}),
        ("wake me at 7:00", {"time": "07:00"}),
        ("alarm for 21:15", {"time": "21:15"}),
    ],
    "add_expense": [
        ("100 rupees kharcha chai", {"amount": 100.0, "category": "food"}),
        ("spent 250 on metro", {"amount": 250.0, "category": "transport"}),
        ("add expense 75 shopping", {"amount": 75.0, "category": "shopping"}),
    ],
    "weather": [
        ("weather in Delhi", {"city": "Delhi"}),
        ("what is the weather in Mumbai", {"city": "Mumbai"}),
        ("mausam London ka", {"city": "London"}),
    ],
    "search_notes": [
        ("search my notes for DBMS", {"query": "DBMS"}),
        ("find in my notes exam", {"query": "exam"}),
        ("search notes for timetable", {"query": "timetable"}),
    ],
    "get_expenses_today": [
        ("how much did I spend today", {}),
        ("aaj ka kharcha", {}),
        ("what did I spend today", {}),
    ],
    "remember": [
        ("remember that my favourite colour is blue",
         {"key": "favourite colour", "value": "blue"}),
        ("remember my pet name is Bruno",
         {"key": "pet name", "value": "Bruno"}),
        ("remember that my favourite food is pizza",
         {"key": "favourite food", "value": "pizza"}),
    ],
    "add_reminder": [
        ("remind me at 20:00 to call mom",
         {"text": "call mom", "time": "20:00"}),
        ("remind me at 09:00 to drink water",
         {"text": "drink water", "time": "09:00"}),
        ("remind me at 18:30 to study",
         {"text": "study", "time": "18:30"}),
    ],
    "get_time": [
        ("what is the time", {}),
        ("tell me the time", {}),
        ("time batao", {}),
    ],
    "get_date": [
        ("what is the date today", {}),
        ("what day is it", {}),
        ("aaj ka din kya hai", {}),
    ],
    "tell_joke": [
        ("tell me a joke", {}),
        ("ek joke sunao", {}),
        ("make me laugh", {}),
    ],
    "wiki_search": [
        ("what is photosynthesis", {"query": "photosynthesis"}),
        ("who is APJ Abdul Kalam", {"query": "APJ Abdul Kalam"}),
        ("wikipedia black hole", {"query": "black hole"}),
    ],
    "get_news": [
        ("latest news", {}),
        ("tell me the news", {}),
        ("headlines", {}),
    ],
    "get_quote": [
        ("motivate me", {}),
        ("give me a quote", {}),
        ("inspire me", {}),
    ],
    # --- PETER 5.0 Phase 3 task 3.6: the 20 new tools. ---
    "add_deadline": [
        ("add deadline DBMS assignment on 2026-12-10",
         {"subject": "DBMS assignment", "date": "2026-12-10"}),
        ("add a deadline for maths exam on 2026-12-20",
         {"subject": "maths exam", "date": "2026-12-20"}),
        ("physics assignment deadline 2026-12-15",
         {"subject": "physics assignment", "date": "2026-12-15"}),
    ],
    "list_deadlines": [
        ("show my deadlines", {}),
        ("list my deadlines", {}),
        ("what are my upcoming deadlines", {}),
    ],
    "add_habit": [
        ("add habit read books", {"name": "read books"}),
        ("new habit morning walk", {"name": "morning walk"}),
        ("start a habit of drinking water", {"name": "drinking water"}),
    ],
    "list_habits": [
        ("list my habits", {}),
        ("show my habits", {}),
        ("what habits do I have", {}),
    ],
    "mark_habit_done": [
        ("mark reading done", {"name": "reading"}),
        ("I did my morning walk habit", {"name": "morning walk"}),
        ("mark habit exercise done", {"name": "exercise"}),
    ],
    "take_note": [
        ("take a note buy milk tomorrow", {"text": "buy milk tomorrow"}),
        ("note down call the bank", {"text": "call the bank"}),
        ("write a note idea for birthday gift",
         {"text": "idea for birthday gift"}),
    ],
    "get_diary": [
        ("show my diary", {}),
        ("what is in today's diary", {}),
        ("read my diary", {}),
    ],
    "start_quiz": [
        ("start a quiz on python", {"subject": "python"}),
        ("quiz me on dbms", {"subject": "dbms"}),
        ("start quiz java", {"subject": "java"}),
    ],
    "convert_units": [
        ("convert 5 km to miles",
         {"value": 5.0, "from_unit": "km", "to_unit": "miles"}),
        ("convert 10 kg to pounds",
         {"value": 10.0, "from_unit": "kg", "to_unit": "pounds"}),
        ("how many miles is 3 km",
         {"value": 3.0, "from_unit": "km", "to_unit": "miles"}),
    ],
    "translate_text": [
        ("translate hello to hindi",
         {"text": "hello", "language": "hindi"}),
        ("translate good morning to french",
         {"text": "good morning", "language": "french"}),
        ("how do you say thank you in hindi",
         {"text": "thank you", "language": "hindi"}),
    ],
    "get_cricket_score": [
        ("cricket score", {}),
        ("what is the cricket score", {}),
        ("live cricket score", {}),
    ],
    "get_train_status": [
        ("train 12951 status today",
         {"train_no": "12951", "date": _TODAY}),
        ("where is train 12987 today",
         {"train_no": "12987", "date": _TODAY}),
        ("live status of train 12309 today",
         {"train_no": "12309", "date": _TODAY}),
    ],
    "get_pnr_status": [
        ("check pnr 1234567890", {"pnr": "1234567890"}),
        ("pnr status 9876543210", {"pnr": "9876543210"}),
        ("my pnr is 1122334455 what is the status",
         {"pnr": "1122334455"}),
    ],
    "open_file": [
        ("open file timetable", {"name": "timetable"}),
        ("open file report", {"name": "report"}),
        ("find file presentation", {"name": "presentation"}),
    ],
    "set_brightness": [
        ("set brightness to 80", {"level": 80}),
        ("brightness 50", {"level": 50}),
        ("set brightness 30", {"level": 30}),
    ],
    "get_system_status": [
        ("system status", {}),
        ("battery status", {}),
        ("how is my system", {}),
    ],
    "get_wifi_status": [
        ("which wifi am I on", {}),
        ("wifi status", {}),
        ("what network am I connected to", {}),
    ],
    "get_calendar_events": [
        ("what is on my calendar", {}),
        ("show my calendar", {}),
        ("my calendar events", {}),
    ],
    "create_calendar_event": [
        ("add dentist to calendar on 2026-12-10 at 09:00",
         {"title": "dentist", "date": "2026-12-10", "time": "09:00"}),
        ("add meeting with Alex on 2026-12-12 at 15:30",
         {"title": "meeting with Alex", "date": "2026-12-12",
          "time": "15:30"}),
        ("add birthday party to calendar on 2026-12-15 at 19:00",
         {"title": "birthday party", "date": "2026-12-15",
          "time": "19:00"}),
    ],
    "call_contact": [
        ("call Alex", {"name": "Alex"}),
        ("call mom", {"name": "mom"}),
        ("please call Alex", {"name": "Alex"}),
    ],
}

CONFIGS: dict[str, tuple[str, ...]] = {
    "D34": MULTI_TOOL_TOOLS,
    "D14": ("set_timer", "set_alarm", "add_expense", "weather",
            "search_notes", "get_expenses_today", "remember",
            "add_reminder", "get_time", "get_date", "tell_joke",
            "wiki_search", "get_news", "get_quote"),
}

#: Validator edge cases (no model): (tool, bad call, why it must
#: fail). One invalid value, one missing required arg, and one
#: ambiguous/wrong-shape input per new tool where the shape
#: applies. A validator that accepts any of these is broken.
EDGE_CASES: dict[str, list[tuple[dict, str]]] = {
    "add_deadline": [
        ({"subject": "DBMS", "date": "2020-01-01"}, "past date"),
        ({"subject": "DBMS"}, "missing date"),
        ({"subject": "DBMS", "date": "10 December 2026"},
         "non-ISO date"),
    ],
    "list_deadlines": [
        ({"action": "list_deadlines", "extra": "ignored"},
         "extra arg is ignored, still valid"),
    ],
    "add_habit": [
        ({"name": ""}, "empty name"),
        ({}, "missing name"),
        ({"name": "x" * 101}, "name too long"),
    ],
    "list_habits": [
        ({"action": "list_habits", "extra": "ignored"},
         "extra arg is ignored, still valid"),
    ],
    "mark_habit_done": [
        ({"name": "   "}, "blank name"),
        ({}, "missing name"),
    ],
    "take_note": [
        ({"text": ""}, "empty text"),
        ({}, "missing text"),
        ({"text": "x" * 501}, "text too long"),
    ],
    "get_diary": [
        ({"action": "get_diary", "extra": "ignored"},
         "extra arg is ignored, still valid"),
    ],
    "start_quiz": [
        ({"subject": "history"}, "subject with no bank"),
        ({}, "missing subject"),
        ({"subject": "data_structures"},
         "underscore form normalises to a bank name"),
    ],
    "convert_units": [
        ({"value": 100, "from_unit": "usd", "to_unit": "inr"},
         "currency is not a physical unit"),
        ({"value": 0, "from_unit": "km", "to_unit": "miles"},
         "zero value"),
        ({"value": 5, "from_unit": "km"}, "missing to_unit"),
    ],
    "translate_text": [
        ({"text": "hello", "language": "klingon"},
         "language the backend cannot translate"),
        ({"text": "", "language": "hindi"}, "empty text"),
        ({"language": "hindi"}, "missing text"),
    ],
    "get_cricket_score": [
        ({"action": "get_cricket_score", "extra": "ignored"},
         "extra arg is ignored, still valid"),
    ],
    "get_train_status": [
        ({"train_no": "123", "date": _TODAY}, "train number too short"),
        ({"train_no": "12951"}, "missing date"),
        ({"train_no": "1295a", "date": _TODAY}, "non-digit train number"),
    ],
    "get_pnr_status": [
        ({"pnr": "12345"}, "PNR too short"),
        ({"pnr": "123456789a"}, "non-digit PNR"),
        ({}, "missing PNR"),
    ],
    "open_file": [
        ({"name": ""}, "empty name"),
        ({}, "missing name"),
    ],
    "set_brightness": [
        ({"level": 150}, "above 100"),
        ({"level": -5}, "below 0"),
        ({"level": "high"}, "not a number"),
    ],
    "get_system_status": [
        ({"action": "get_system_status", "extra": "ignored"},
         "extra arg is ignored, still valid"),
    ],
    "get_wifi_status": [
        ({"action": "get_wifi_status", "extra": "ignored"},
         "extra arg is ignored, still valid"),
    ],
    "get_calendar_events": [
        ({"action": "get_calendar_events", "extra": "ignored"},
         "extra arg is ignored, still valid"),
    ],
    "create_calendar_event": [
        ({"title": "dentist", "date": "2020-01-01", "time": "09:00"},
         "past date"),
        ({"title": "dentist", "date": "2026-12-10", "time": "25:00"},
         "invalid time"),
        ({"title": "dentist", "date": "2026-12-10"},
         "missing time"),
    ],
    "call_contact": [
        ({"name": ""}, "empty name"),
        ({}, "missing name"),
        ({"name": "x" * 101}, "name too long"),
    ],
}

SHIP_BAR = 0.90

#: The user's day, not the VM's: the VM clock runs UTC (1 Dec
#: here) while the user is on IST (2 Dec). Reports are dated by
#: the user's day, and the date must never collide with an older
#: report — an earlier run of this script dated by the VM clock
#: overwrote ``evals/reports/tools-2026-12-01.json`` (the D14
#: measurement); the file was restored from a clone copy. IST is
#: a fixed UTC+5:30, so a fixed offset needs no tzdata.
_IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def _report_date() -> str:
    """Today's date in the user's timezone (IST)."""
    return datetime.datetime.now(_IST).strftime("%Y-%m-%d")


def probe_config(llm: LocalLLM, name: str, tools: tuple[str, ...],
                 save_fn=None, existing_rows=None) -> dict:
    """Probe one config; returns the per-config report.

    ``save_fn`` (if given) is called after EVERY tool with the
    rows so far — a killed run loses at most one tool's prompts,
    not the whole config. ``existing_rows`` resumes a partial
    config: tools already probed are skipped, so a re-run after a
    kill or a restart only does the remaining work.
    """
    system = build_grouped_tool_prompt(tools)
    rows = list(existing_rows or [])
    done = {row["tool"] for row in rows}
    for tool in tools:
        if tool in done:
            continue
        for user_text, expected_args in PROMPTS[tool]:
            started = time.monotonic()
            text = llm.ask(user_text, system=system, max_tokens=120,
                           temperature=0.0, guard_personal=False)
            latency_ms = round((time.monotonic() - started) * 1000.0, 1)
            parsed = parse_tool_call(text or "")
            action, cleaned, error = validate_tool_call(
                parsed, allowed=set(tools))
            value_exact = (
                action == tool and cleaned == expected_args
            )
            action_correct = action == tool
            rows.append({
                "tool": tool, "prompt": user_text,
                "expected": {"action": tool, "args": expected_args},
                "raw": (text or "")[:300],
                "parsed": {"action": action, "args": cleaned,
                           "error": error},
                "value_exact": value_exact,
                "action_correct": action_correct,
                "latency_ms": latency_ms,
            })
        if save_fn is not None:
            save_fn(rows, complete=False)
    exact = sum(1 for r in rows if r["value_exact"])
    actions = sum(1 for r in rows if r["action_correct"])
    per_tool: dict[str, dict] = {}
    for tool in tools:
        tool_rows = [r for r in rows if r["tool"] == tool]
        tool_exact = sum(1 for r in tool_rows if r["value_exact"])
        per_tool[tool] = {
            "value_exact": tool_exact,
            "total": len(tool_rows),
            "rate": round(tool_exact / len(tool_rows), 4)
            if tool_rows else 0.0,
            "below_target": tool_exact / len(tool_rows) < SHIP_BAR
            if tool_rows else False,
        }
    return {
        "config": name, "tools": list(tools), "total": len(rows),
        "system_prompt": system,
        "value_exact": exact,
        "value_exact_rate": round(exact / len(rows), 4) if rows else 0.0,
        "action_correct": actions,
        "action_correct_rate": round(actions / len(rows), 4) if rows else 0.0,
        "ships": (exact / len(rows) >= SHIP_BAR) if rows else False,
        "per_tool": per_tool,
        "rows": rows,
    }


def probe_edge_cases() -> dict:
    """Validator edge cases (no model). Each case states whether
    the call must be accepted or rejected; the "extra arg"
    cases document the validator's existing behaviour (extra keys
    are ignored, same as the original 14 tools)."""
    rows = []
    for tool, cases in EDGE_CASES.items():
        for call, why in cases:
            parsed = {"action": tool, **call} if "action" not in call \
                else dict(call)
            _action, _cleaned, error = validate_tool_call(parsed)
            # Cases whose note says "still valid" must pass; the
            # rest must be rejected.
            must_pass = "still valid" in why or "normalises" in why
            passed = (error == "") if must_pass else (error != "")
            rows.append({
                "tool": tool, "call": parsed, "why": why,
                "must_pass": must_pass, "passed": passed,
                "error": error,
            })
    passed = sum(1 for r in rows if r["passed"])
    return {
        "total": len(rows), "passed": passed,
        "pass_rate": round(passed / len(rows), 4) if rows else 0.0,
        "rows": rows,
    }


def _save_report(report: dict, out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"tools-{report['date']}.json")
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="PETER 5.0 Phase 3 task 3.6 — 34-tool probe")
    parser.add_argument("--configs", default="D34,D14",
                        help="comma-separated configs to probe")
    parser.add_argument("--edge-cases-only", action="store_true",
                        help="run only the validator edge cases, no model")
    parser.add_argument("--report-date", default=None,
                        help="report date (default: today in IST)")
    args = parser.parse_args(argv)
    out_dir = os.path.join(ROOT, "evals", "reports")
    out_path = os.path.join(
        out_dir, f"tools-{args.report_date or _report_date()}.json")
    # Resume: a killed run (the first D34 run died to a VM restart
    # with no config saved) restarts from the partial report
    # instead of redoing finished tools.
    if os.path.isfile(out_path):
        with open(out_path, encoding="utf-8") as handle:
            report = json.load(handle)
        # Keep the filename and the report's own date in sync, so
        # _save_report (which names the file from report["date"])
        # never writes a second file on resume.
        report["date"] = os.path.basename(out_path)[len("tools-"):-5]
        print(f"Resuming from {out_path} "
              f"({sum(len(c.get('rows', [])) for c in report.get('configs', {}).values())} "
              "model rows already probed)", flush=True)
    else:
        report = {
            "date": args.report_date or _report_date(),
            "model": "",
            "ship_bar": SHIP_BAR,
            "configs": {},
            "edge_cases": {},
        }
    print("Validator edge cases (no model)...", flush=True)
    report["edge_cases"] = probe_edge_cases()
    edge = report["edge_cases"]
    print(f"  edge cases: {edge['passed']}/{edge['total']} "
          f"({edge['pass_rate']:.0%})")
    for row in edge["rows"]:
        if not row["passed"]:
            print(f"  FAIL {row['tool']}: {row['call']} ({row['why']}) "
                  f"-> error={row['error']!r}")
    _save_report(report, out_dir)
    if args.edge_cases_only:
        print(f"Report: {out_path}")
        return 0 if edge["passed"] == edge["total"] else 1
    llm = LocalLLM()
    if not llm.available():
        print(f"Model unavailable: {llm.error} (see peter/llm.py setup)")
        return 2
    report["model"] = os.path.basename(llm.model_path or "")
    print(f"Model: {llm.model_path}")
    names = [n.strip() for n in args.configs.split(",") if n.strip()]
    for name in names:
        tools = CONFIGS[name]
        existing_rows = report.get("configs", {}).get(name, {}).get(
            "rows", [])
        done_tools = {r["tool"] for r in existing_rows}
        remaining = [t for t in tools if t not in done_tools]
        print(f"Probing {name} ({len(tools)} tools, "
              f"{len(remaining)} remaining)...", flush=True)

        def _save_partial(rows, complete=False):
            # Partial config entry, overwritten by the final one
            # below; a kill mid-config loses at most one tool.
            exact = sum(1 for r in rows if r["value_exact"])
            report["configs"][name] = {
                "config": name, "tools": list(tools),
                "total": len(rows),
                "system_prompt": build_grouped_tool_prompt(tools),
                "value_exact": exact,
                "value_exact_rate": round(exact / len(rows), 4)
                if rows else 0.0,
                "action_correct": sum(
                    1 for r in rows if r["action_correct"]),
                "action_correct_rate": round(
                    sum(1 for r in rows if r["action_correct"])
                    / len(rows), 4) if rows else 0.0,
                "ships": False,
                "complete": complete,
                "per_tool": {},
                "rows": rows,
            }
            _save_report(report, out_dir)

        result = probe_config(llm, name, tools,
                              save_fn=_save_partial,
                              existing_rows=existing_rows)
        result["complete"] = True
        report["configs"][name] = result
        # Save after every config: a crash or a killed run must not
        # lose the configs that already finished.
        out_path = _save_report(report, out_dir)
        print(f"  {name}: value-exact {result['value_exact']}/"
              f"{result['total']} ({result['value_exact_rate']:.0%})  "
              f"action-correct {result['action_correct']}/"
              f"{result['total']}  ships={result['ships']}")
        below = [t for t, p in result["per_tool"].items()
                 if p["below_target"]]
        if below:
            print("  below 90% per-tool: "
                  + ", ".join(
                      f"{t} {result['per_tool'][t]['value_exact']}/"
                      f"{result['per_tool'][t]['total']}" for t in below))
    print(f"Report: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
