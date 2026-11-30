"""Phase 2 tool-calling probe (A2.2) — real Qwen2.5-1.5B, temp 0.0.

Probes multi-tool configs of increasing size and reports value-exact
accuracy per config. Ship bar (same as v3.7.0/v3.8.0): >= 90%
value-exact on a config. A config that misses the bar does NOT ship
— the shipped set stays ``MULTI_TOOL_TOOLS`` (6 tools, config F)
until a bigger config clears the bar, and the miss is reported
honestly instead of shipped anyway.

Configs:
- F6: the shipped 6 tools (18 prompts).
- A8: 8 tools (6 + remember + add_reminder) — v3.8.0 measured 78%.
- C12: 12 tools (8 + get_time, get_date, tell_joke, wiki_search).
- D14: 14 tools (12 + get_news, get_quote).

"Value-exact" means the validated (action, args) equals the expected
pair after ``validate_tool_call`` normalisation. "Action-correct"
is the looser count (right tool, wrong args) — reported for
diagnosis, never as the ship metric.

Usage: python scripts/probe_tools_v40.py [--configs F6,A8,C12,D14]
Writes evals/reports/tools-YYYY-MM-DD.json and prints the table.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from peter.function_calling import (  # noqa: E402
    MULTI_TOOL_SCHEMAS,
    parse_tool_call,
    validate_tool_call,
)
from peter.llm import LocalLLM  # noqa: E402

#: Probe-only schema table: the shipped schemas plus the two
#: free-text tools. ``build_multi_tool_prompt`` deliberately refuses
#: ``remember`` / ``add_reminder`` (v3.8.0 safety design, pinned by
#: tests/test_v38a.py), so wider configs build their prompt here
#: from this table instead — same wording and format as the shipped
#: prompt, so the numbers stay comparable. A schema here ships
#: nothing; only the >= 90% bar ships a config.
PROBE_SCHEMAS: dict[str, str] = {
    **MULTI_TOOL_SCHEMAS,
    "remember": '{"action": "remember", "key": "<text>", "value": "<text>"}',
    "add_reminder": (
        '{"action": "add_reminder", "text": "<text>", '
        '"time": "<HH:MM 24-hour>"}'
    ),
}


def build_probe_prompt(tool_names: tuple[str, ...]) -> str:
    """Multi-tool system prompt for one probe config (see above)."""
    lines = [
        "You are Peter, a voice assistant. You have these tools. "
        "Reply with ONLY one JSON object, no other text. Choose the "
        "tool that fits the request and fill in its arguments."
    ]
    for name in tool_names:
        lines.append(f"- {name}: {PROBE_SCHEMAS[name]}")
    return "\n".join(lines)

#: tool -> [(user text, expected (action, args))]. Expected args are
#: the POST-validation form (underscores already normalised).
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
}

CONFIGS: dict[str, tuple[str, ...]] = {
    "F6": ("set_timer", "set_alarm", "add_expense", "weather",
           "search_notes", "get_expenses_today"),
    "V38F": ("set_timer", "set_alarm", "add_expense", "weather",
             "search_notes", "get_expenses_today"),
    "A8": ("set_timer", "set_alarm", "add_expense", "weather",
           "search_notes", "get_expenses_today", "remember", "add_reminder"),
    "C12": ("set_timer", "set_alarm", "add_expense", "weather",
            "search_notes", "get_expenses_today", "remember", "add_reminder",
            "get_time", "get_date", "tell_joke", "wiki_search"),
    "D14": ("set_timer", "set_alarm", "add_expense", "weather",
            "search_notes", "get_expenses_today", "remember", "add_reminder",
            "get_time", "get_date", "tell_joke", "wiki_search",
            "get_news", "get_quote"),
}

#: The exact v3.8.0 config-F user texts (one per tool — v3.8.0
#: repeated each 3x with seeds 42/43/44 via llama-cli, -n 80).
#: The V38F config replays them through the same system prompt to
#: check the shipped 6-tool set still clears the bar on the prompts
#: it shipped on. F6 is the harder, varied set (3 phrasings per
#: tool, incl. Hinglish); the two numbers answer different
#: questions and both are reported honestly.
V38F_PROMPTS: dict[str, list[tuple[str, dict]]] = {
    "set_timer": [("Set a timer for 5 minutes.", {"minutes": 5})],
    "set_alarm": [("Set an alarm for 7 AM tomorrow.", {"time": "07:00"})],
    "add_expense": [("Record an expense of 100 rupees for chai.",
                     {"amount": 100.0, "category": "food"})],
    "weather": [("What is the weather in Example City?", {"city": "Example City"})],
    "search_notes": [("Search my notes for DBMS.", {"query": "DBMS"})],
    "get_expenses_today": [("How much did I spend today?", {})],
}

SHIP_BAR = 0.90


def probe_config(llm: LocalLLM, name: str, tools: tuple[str, ...],
                 prompts: dict | None = None) -> dict:
    """Probe one config; returns the per-config report."""
    system = build_probe_prompt(tools)
    prompts = prompts or PROMPTS
    rows = []
    for tool in tools:
        for user_text, expected_args in prompts[tool]:
            expected_action = tool
            started = time.monotonic()
            text = llm.ask(user_text, system=system, max_tokens=120,
                           temperature=0.0, guard_personal=False)
            latency_ms = round((time.monotonic() - started) * 1000.0, 1)
            parsed = parse_tool_call(text or "")
            action, cleaned, error = validate_tool_call(parsed, allowed=set(tools))
            value_exact = (
                action == expected_action and cleaned == expected_args
            )
            action_correct = action == expected_action
            rows.append({
                "tool": tool, "prompt": user_text,
                "expected": {"action": expected_action, "args": expected_args},
                "raw": (text or "")[:300],
                "parsed": {"action": action, "args": cleaned, "error": error},
                "value_exact": value_exact,
                "action_correct": action_correct,
                "latency_ms": latency_ms,
            })
    exact = sum(1 for r in rows if r["value_exact"])
    actions = sum(1 for r in rows if r["action_correct"])
    return {
        "config": name, "tools": list(tools), "total": len(rows),
        "value_exact": exact,
        "value_exact_rate": round(exact / len(rows), 4) if rows else 0.0,
        "action_correct": actions,
        "action_correct_rate": round(actions / len(rows), 4) if rows else 0.0,
        "ships": (exact / len(rows) >= SHIP_BAR) if rows else False,
        "rows": rows,
    }


def _save_report(report: dict, out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"tools-{report['date']}.json")
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 2 tool probe (real model)")
    parser.add_argument("--configs", default="F6,V38F,A8,C12,D14",
                        help="comma-separated configs to probe")
    args = parser.parse_args(argv)
    llm = LocalLLM()
    if not llm.available():
        print(f"Model unavailable: {llm.error} (see peter/llm.py setup)")
        return 2
    print(f"Model: {llm.model_path}")
    names = [n.strip() for n in args.configs.split(",") if n.strip()]
    report = {
        "date": time.strftime("%Y-%m-%d"),
        "model": os.path.basename(llm.model_path or ""),
        "ship_bar": SHIP_BAR,
        "configs": {},
    }
    out_dir = os.path.join(ROOT, "evals", "reports")
    for name in names:
        tools = CONFIGS[name]
        prompts = V38F_PROMPTS if name == "V38F" else None
        print(f"Probing {name} ({len(tools)} tools)...", flush=True)
        result = probe_config(llm, name, tools, prompts=prompts)
        report["configs"][name] = result
        # Save after every config: a crash or a killed run must not
        # lose the configs that already finished (the first Phase 2
        # run lost its F6 rows this way).
        out_path = _save_report(report, out_dir)
        print(f"  {name}: value-exact {result['value_exact']}/{result['total']} "
              f"({result['value_exact_rate']:.0%})  "
              f"action-correct {result['action_correct']}/{result['total']}  "
              f"ships={result['ships']}")
    print(f"Report: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
