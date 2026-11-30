"""Phase 3 computer-tool probe — real Qwen2.5-1.5B, temp 0.0.

Probes whether the on-device model picks the right Phase 3
computer tool (and the right arguments) from a prompt listing the
seven new tools. Same method as scripts/probe_tools_v40.py: one
JSON object per prompt, value-exact scoring. Ship bar: >= 90%
value-exact — these tools are NOT in the shipped multi-tool set
(the shipped set stays the 6 tools that cleared the bar in Phase
2); this probe measures the new tools, it ships nothing.

Usage: python scripts/probe_computer_tools.py
Writes evals/reports/computer-tools-YYYY-MM-DD.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from peter.llm import LocalLLM  # noqa: E402

#: The seven Phase 3 computer tools, as function-calling schemas.
SCHEMAS: dict[str, str] = {
    "desktop": '{"action": "desktop"}',
    "desktop_control": (
        '{"action": "desktop_control", "operation": '
        '"<focus_window|launch|type|press|click|close_window>", '
        '"title": "<text>", "app": "<text>", "text": "<text>"}'
    ),
    "browser_automation": (
        '{"action": "browser_automation", "operation": '
        '"<open|read|find|click|fill>", "url": "<url>", '
        '"selector": "<css selector>"}'
    ),
    "file_intelligence": (
        '{"action": "file_intelligence", "operation": '
        '"<search_files|content_search|summarise_file|find_duplicates'
        '|ranked_search>", "query": "<text>"}'
    ),
    "coding_agent": (
        '{"action": "coding_agent", "operation": '
        '"<generate_file|patch_file|run_tests>", "name": "<filename>"}'
    ),
    "vision": (
        '{"action": "vision", "operation": '
        '"<describe_screen|propose_actions>", "goal": "<text>"}'
    ),
    "automation": (
        '{"action": "automation", "operation": '
        '"<list_tasks|replay_task|record_task|delete_task>", '
        '"name": "<text>"}'
    ),
}

TOOLS = tuple(SCHEMAS)

#: (user text, expected action, expected args)
PROMPTS: list[tuple[str, str, dict]] = [
    ("list windows", "desktop", {}),
    ("what windows are open", "desktop", {}),
    ("focus window notes", "desktop_control",
     {"operation": "focus_window", "title": "notes"}),
    ("launch firefox", "desktop_control",
     {"operation": "launch", "app": "firefox"}),
    ("browser open example.com", "browser_automation",
     {"operation": "open", "url": "example.com"}),
    ("browser read", "browser_automation", {"operation": "read"}),
    ("search files for notes", "file_intelligence",
     {"operation": "search_files", "query": "notes"}),
    ("find duplicates", "file_intelligence",
     {"operation": "find_duplicates"}),
    ("generate file hello.py", "coding_agent",
     {"operation": "generate_file", "name": "hello.py"}),
    ("run tests", "coding_agent", {"operation": "run_tests"}),
    ("describe screen", "vision", {"operation": "describe_screen"}),
    ("propose actions for open my notes", "vision",
     {"operation": "propose_actions", "goal": "open my notes"}),
    ("list tasks", "automation", {"operation": "list_tasks"}),
    ("replay task morning", "automation",
     {"operation": "replay_task", "name": "morning"}),
]

SHIP_BAR = 0.90


def build_prompt() -> str:
    lines = [
        "You are Peter, a voice assistant. You have these tools. "
        "Reply with ONLY one JSON object, no other text. Choose the "
        "tool that fits the request and fill in its arguments."
    ]
    for name in TOOLS:
        lines.append(f"- {name}: {SCHEMAS[name]}")
    return "\n".join(lines)


def _parse_json(text: str) -> dict | None:
    if not text:
        return None
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    # The production backend sometimes nests the call one level
    # deep ({"coding_agent": {"action": ...}}) — the same nested
    # form Phase 2 fixed for set_timer. Unwrap it.
    if "action" not in parsed and len(parsed) == 1:
        inner = next(iter(parsed.values()))
        if isinstance(inner, dict) and "action" in inner:
            return inner
    return parsed


def _normalise(value):
    if isinstance(value, str):
        value = value.strip().lower()
        value = re.sub(r"^https?://", "", value)
        return value.rstrip("/")
    return value


def _args_match(parsed: dict, expected: dict) -> bool:
    for key, want in expected.items():
        got = parsed.get(key)
        if got is None:
            return False
        if _normalise(got) != _normalise(want):
            return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default=None)
    args = parser.parse_args()
    llm = LocalLLM()
    system = build_prompt()
    rows = []
    for user_text, expected_action, expected_args in PROMPTS:
        started = time.monotonic()
        text = llm.ask(user_text, system=system, max_tokens=120,
                       temperature=0.0, guard_personal=False)
        latency_ms = round((time.monotonic() - started) * 1000.0, 1)
        parsed = _parse_json(text or "")
        action = (parsed or {}).get("action")
        action_correct = action == expected_action
        value_exact = bool(
            action_correct and parsed is not None
            and _args_match(parsed, expected_args)
        )
        rows.append({
            "prompt": user_text,
            "expected": {"action": expected_action, "args": expected_args},
            "raw": (text or "")[:300],
            "parsed": parsed,
            "value_exact": value_exact,
            "action_correct": action_correct,
            "latency_ms": latency_ms,
        })
        print(f"{'OK ' if value_exact else 'MISS'} {user_text!r} -> "
              f"{action} {parsed}")
    exact = sum(1 for r in rows if r["value_exact"])
    actions = sum(1 for r in rows if r["action_correct"])
    report = {
        "config": "computer7", "tools": list(TOOLS), "total": len(rows),
        "value_exact": exact, "action_correct": actions,
        "value_exact_rate": round(exact / len(rows), 3),
        "action_rate": round(actions / len(rows), 3),
        "ship_bar": SHIP_BAR,
        "ships": exact / len(rows) >= SHIP_BAR,
        "rows": rows,
    }
    print(f"\nvalue-exact: {exact}/{len(rows)} "
          f"({report['value_exact_rate']:.0%})  "
          f"action-correct: {actions}/{len(rows)}")
    print("ships" if report["ships"] else "does NOT ship "
          "(below the 90% bar — measured only)")
    path = args.report or os.path.join(
        ROOT, "evals", "reports",
        f"computer-tools-{time.strftime('%Y-%m-%d')}.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print(f"report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
