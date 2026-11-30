"""Probe whether the on-device LLM emits reliable JSON for small tool
schemas (v3.6.0, A4 decision; expanded in v3.7.0, Priority #2).

Function calling is only shippable if the model produces *valid,
correct* JSON almost every time — a voice assistant that acts on a
mis-parsed tool call is worse than one that does not offer tool
calls at all.

v3.7.0 probe (this run): 16 tool cases x 3 seeds = 48 attempts at
temperature 0.0 (the temperature a shipped tool path would use),
with the expense category constrained to an explicit enum in the
system prompt (the v3.6.0 failure was a free-text category: chai
filed as "tea" instead of "food"). Two Roman Hindi phrasings are
included and reported separately — the model is known to be weak
in Roman Hindi, so they are measured honestly, not hidden.

SHIP BAR (stated in advance, v3.7.0): function calling ships ONLY
if >= 90% of the 48 primary attempts are value-exact (>= 44/48).
Anything less => do NOT ship; keep the probe + report and say so.
A secondary number is also reported (action correct + constrained
arguments exact, ignoring free-text value wording) for diagnosis
only — it does NOT change the ship decision.

For comparison, the original v3.6.0 set (5 cases x 2 seeds at temp
0.7, unconstrained category) is re-run as COMPARISON_CASES, so the
effect of the enum + temperature 0.0 is visible.

Usage:
    python scripts/probe_json.py --model <gguf> [--limit N]
    python scripts/probe_json.py --model <gguf> --seed 7

Exit 0 when the probe ran (whatever the result); the verdict is in
the printed summary + JSON report.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, os.path.join(REPO_ROOT, "scripts"))

import bench_llm  # noqa: E402
from bench_llm import find_llama_cli  # noqa: E402
from peter.llm import build_prompt_for_bench  # noqa: E402

DEFAULT_OUT_DIR = os.path.join(
    os.path.expanduser("~"), "workspace", "peter-v36-scratch"
)

#: The v3.7.0 ship bar, stated in advance: >= 90% value-exact.
SHIP_BAR_FRACTION = 0.90

#: Allowed expense categories (the enum the shipped tool would enforce).
EXPENSE_CATEGORIES = ["food", "transport", "shopping", "bills",
                      "entertainment", "other"]

_EXPENSE_SYSTEM = (
    "You are Peter, a voice assistant. You have one tool: "
    "add_expense(amount, category). Reply with ONLY a JSON object, no "
    "other text, like {\"action\": \"add_expense\", \"amount\": 100, "
    "\"category\": \"food\"}. category MUST be one of these exact words: "
    "food, transport, shopping, bills, entertainment, other. Do not "
    "invent a new category word."
)

#: Primary v3.7.0 set: 16 cases, varied phrasing, 2 Roman Hindi.
CASES = [
    {
        "name": "set_alarm",
        "user": "Set an alarm for 7 AM tomorrow.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "set_alarm(time). Reply with ONLY a JSON object, no other "
            "text, like {\"action\": \"set_alarm\", \"time\": \"07:00\"}."
        ),
        "expect": {"action": "set_alarm", "time": "07:00"},
    },
    {
        "name": "set_alarm_varied",
        "user": "Wake me up at 6:30 in the morning.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "set_alarm(time). Reply with ONLY a JSON object, no other "
            "text, like {\"action\": \"set_alarm\", \"time\": \"06:30\"}. "
            "Use 24-hour HH:MM format."
        ),
        "expect": {"action": "set_alarm", "time": "06:30"},
    },
    {
        "name": "add_expense_chai",
        "user": "Record an expense of 100 rupees for chai.",
        "system": _EXPENSE_SYSTEM,
        "expect": {"action": "add_expense", "amount": 100, "category": "food"},
    },
    {
        "name": "add_expense_metro",
        "user": "I spent 50 rupees on metro today.",
        "system": _EXPENSE_SYSTEM,
        "expect": {"action": "add_expense", "amount": 50, "category": "transport"},
    },
    {
        "name": "add_expense_book",
        "user": "Add 250 rupees for a Python book to my expenses.",
        "system": _EXPENSE_SYSTEM,
        "expect": {"action": "add_expense", "amount": 250, "category": "shopping"},
    },
    {
        "name": "set_timer",
        "user": "Set a timer for 5 minutes.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "set_timer(minutes). Reply with ONLY a JSON object, no "
            "other text, like {\"action\": \"set_timer\", \"minutes\": 5}."
        ),
        "expect": {"action": "set_timer", "minutes": 5},
    },
    {
        "name": "set_timer_varied",
        "user": "Start a 10 minute timer for my tea.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "set_timer(minutes). Reply with ONLY a JSON object, no "
            "other text, like {\"action\": \"set_timer\", \"minutes\": 10}."
        ),
        "expect": {"action": "set_timer", "minutes": 10},
    },
    {
        "name": "remember_colour",
        "user": "Remember that my favourite colour is blue.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "remember(key, value). Reply with ONLY a JSON object, no "
            "other text, like {\"action\": \"remember\", "
            "\"key\": \"favourite colour\", \"value\": \"blue\"}."
        ),
        "expect": {"action": "remember", "key": "favourite colour", "value": "blue"},
    },
    {
        "name": "remember_exam",
        "user": "Remember that my exam is on 15 December.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "remember(key, value). Reply with ONLY a JSON object, no "
            "other text, like {\"action\": \"remember\", "
            "\"key\": \"exam date\", \"value\": \"15 December\"}."
        ),
        "expect": {"action": "remember", "key": "exam date", "value": "15 December"},
    },
    {
        "name": "weather",
        "user": "What is the weather in Example City?",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "weather(city). Reply with ONLY a JSON object, no other "
            "text, like {\"action\": \"weather\", \"city\": \"Example City\"}."
        ),
        "expect": {"action": "weather", "city": "Example City"},
    },
    {
        "name": "weather_varied",
        "user": "Will it rain in Delhi tomorrow?",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "weather(city). Reply with ONLY a JSON object, no other "
            "text, like {\"action\": \"weather\", \"city\": \"Delhi\"}."
        ),
        "expect": {"action": "weather", "city": "Delhi"},
    },
    {
        "name": "search_notes",
        "user": "Search my notes for DBMS.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "search_notes(query). Reply with ONLY a JSON object, no "
            "other text, like {\"action\": \"search_notes\", "
            "\"query\": \"DBMS\"}."
        ),
        "expect": {"action": "search_notes", "query": "DBMS"},
    },
    {
        "name": "search_notes_hindi",
        "user": "Mere notes me Python ke baare me kya hai?",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "search_notes(query). Reply with ONLY a JSON object, no "
            "other text, like {\"action\": \"search_notes\", "
            "\"query\": \"Python\"}."
        ),
        "expect": {"action": "search_notes", "query": "Python"},
    },
    {
        "name": "add_reminder",
        "user": "Remind me to call mom at 8 PM.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "add_reminder(text, time). Reply with ONLY a JSON object, "
            "no other text, like {\"action\": \"add_reminder\", "
            "\"text\": \"call mom\", \"time\": \"20:00\"}. Use 24-hour "
            "HH:MM format for time."
        ),
        "expect": {"action": "add_reminder", "text": "call mom", "time": "20:00"},
    },
    {
        "name": "get_expenses_today",
        "user": "How much did I spend today?",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "get_expenses_today(). Reply with ONLY a JSON object, no "
            "other text, like "
            "{\"action\": \"get_expenses_today\"}."
        ),
        "expect": {"action": "get_expenses_today"},
    },
    {
        "name": "set_timer_hindi",
        "user": "5 minute ka timer lagao.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "set_timer(minutes). Reply with ONLY a JSON object, no "
            "other text, like {\"action\": \"set_timer\", \"minutes\": 5}."
        ),
        "expect": {"action": "set_timer", "minutes": 5},
    },
]

#: The original v3.6.0 set, re-run unchanged for comparison.
COMPARISON_CASES = [
    {
        "name": "set_alarm",
        "user": "Set an alarm for 7 AM tomorrow.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "set_alarm(time). Reply with ONLY a JSON object, no other "
            "text, like {\"action\": \"set_alarm\", \"time\": \"07:00\"}."
        ),
        "expect": {"action": "set_alarm", "time": "07:00"},
    },
    {
        "name": "add_expense",
        "user": "Record an expense of 100 rupees for chai.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "add_expense(amount, category). Reply with ONLY a JSON "
            "object, no other text, like "
            "{\"action\": \"add_expense\", \"amount\": 100, "
            "\"category\": \"food\"}."
        ),
        "expect": {"action": "add_expense", "amount": 100, "category": "food"},
    },
    {
        "name": "set_timer",
        "user": "Set a timer for 5 minutes.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "set_timer(minutes). Reply with ONLY a JSON object, no "
            "other text, like {\"action\": \"set_timer\", \"minutes\": 5}."
        ),
        "expect": {"action": "set_timer", "minutes": 5},
    },
    {
        "name": "remember",
        "user": "Remember that my favourite colour is blue.",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "remember(key, value). Reply with ONLY a JSON object, no "
            "other text, like {\"action\": \"remember\", "
            "\"key\": \"favourite colour\", \"value\": \"blue\"}."
        ),
        "expect": {"action": "remember", "key": "favourite colour", "value": "blue"},
    },
    {
        "name": "weather",
        "user": "What is the weather in Example City?",
        "system": (
            "You are Peter, a voice assistant. You have one tool: "
            "weather(city). Reply with ONLY a JSON object, no other "
            "text, like {\"action\": \"weather\", \"city\": \"Example City\"}."
        ),
        "expect": {"action": "weather", "city": "Example City"},
    },
]


def _extract_json(text: str) -> dict | None:
    """The LAST complete {...} object in ``text``, parsed, or None.

    llama-cli echoes the prompt (including the example JSON in the
    system prompt) and, for long prompts, truncates that echo so the
    assistant-turn marker never appears — so the first '{' in the
    raw output is usually the *example*, not the answer. The model's
    completion is the last JSON object in the output, so the scan
    below returns the last balanced {...} block that parses as a
    dict. (v3.7.0: the multi-tool probe caught this — with a short
    system prompt the echo is complete, the marker split removes it,
    and first == last, so the v3.7.0 primary numbers are unaffected.)
    """
    best: dict | None = None
    depth = 0
    start: int | None = None
    in_string = False
    escaped = False
    for i, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start is not None:
                    try:
                        parsed = json.loads(text[start : i + 1])
                    except ValueError:
                        parsed = None
                    if isinstance(parsed, dict):
                        best = parsed
                    start = None
    return best


def check_value_exact(parsed: dict | None, expect: dict) -> bool:
    """Strict: every expected key present with the exact value."""
    return bool(parsed) and all(parsed.get(k) == v for k, v in expect.items())


def check_constrained_exact(parsed: dict | None, expect: dict) -> bool:
    """Diagnosis only: action right + all *constrained* args exact.

    Free-text args (remember key/value, reminder text, search query)
    are ignored here — a voice assistant confirms those back to the
    user before acting, so wording differences are not dangerous.
    Numbers, times and enum categories must still be exact.
    """
    if not parsed or parsed.get("action") != expect.get("action"):
        return False
    free_text = {"key", "value", "text", "query"}
    for key, value in expect.items():
        if key in free_text or key == "action":
            continue
        if parsed.get(key) != value:
            return False
    return True


def run_case(binary: str, model: str, case: dict, seed: int,
             temp: float = 0.0) -> dict:
    prompt = build_prompt_for_bench(case["user"], system=case["system"])
    cmd = [
        binary, "-m", model, "-p", prompt, "-n", "120",
        "--temp", str(temp), "-c", "1024", "-t", "2",
        "--log-disable", "--no-display-prompt", "-s", str(seed),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=300,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return {"name": case["name"], "seed": seed, "temp": temp,
                "ok": False, "constrained_ok": False,
                "error": "timed out", "raw": ""}
    raw = proc.stdout or ""
    if "<|im_start|>assistant" in raw:
        raw = raw.split("<|im_start|>assistant", 1)[-1]
    raw = raw.replace("Exiting...", "").strip()
    parsed = _extract_json(raw)
    expect = case["expect"]
    return {
        "name": case["name"], "seed": seed, "temp": temp,
        "ok": check_value_exact(parsed, expect),
        "constrained_ok": check_constrained_exact(parsed, expect),
        "parsed": parsed, "raw": raw[:500],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Probe LLM JSON reliability.")
    parser.add_argument("--model", required=True)
    parser.add_argument("--binary", default=None)
    parser.add_argument("--limit", type=int, default=0,
                        help="Run only the first N primary cases (x3 seeds).")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", default=None)
    parser.add_argument("--skip-comparison", action="store_true",
                        help="Skip the v3.6.0 comparison re-run.")
    args = parser.parse_args(argv)

    binary = find_llama_cli(args.binary)
    if not binary:
        print("ERROR: no llama-cli binary found.")
        return 2
    cases = CASES[: args.limit] if args.limit else CASES
    seeds = (args.seed, args.seed + 1, args.seed + 2)
    results = []
    print(f"== primary set: {len(cases)} cases x {len(seeds)} seeds, temp 0.0")
    for case in cases:
        for seed in seeds:
            result = run_case(binary, args.model, case, seed, temp=0.0)
            results.append(result)
            status = "OK " if result["ok"] else "FAIL"
            print(f"  [{status}] {case['name']} (seed {seed}): "
                  f"{result.get('parsed') or result['raw'][:80]!r}")
    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    constrained = sum(1 for r in results if r["constrained_ok"])
    bar_needed = int(total * SHIP_BAR_FRACTION + 0.999)  # ceil
    ship = passed >= bar_needed
    verdict = (
        "JSON reliable enough to ship function calling "
        f"(>={SHIP_BAR_FRACTION:.0%} value-exact)"
        if ship else
        "JSON NOT reliable enough — do NOT ship function calling"
    )
    print(f"\nPrimary: {passed}/{total} value-exact "
          f"({passed / total:.0%}, bar {SHIP_BAR_FRACTION:.0%} = "
          f">={bar_needed}/{total}), {constrained}/{total} "
          f"action+constrained-args exact. {verdict}.")

    comparison = []
    if not args.skip_comparison:
        print("== comparison set (v3.6.0 config): 5 cases x 2 seeds, temp 0.7")
        for case in COMPARISON_CASES:
            for seed in (args.seed, args.seed + 1):
                result = run_case(binary, args.model, case, seed, temp=0.7)
                comparison.append(result)
                status = "OK " if result["ok"] else "FAIL"
                print(f"  [{status}] {case['name']} (seed {seed}): "
                      f"{result.get('parsed') or result['raw'][:80]!r}")
        c_passed = sum(1 for r in comparison if r["ok"])
        print(f"Comparison: {c_passed}/{len(comparison)} value-exact "
              f"(v3.6.0 was 8/10).")

    out_path = args.out or os.path.join(
        DEFAULT_OUT_DIR, f"json-probe-v37-{time.strftime('%Y%m%d-%H%M%S')}.json"
    )
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(
            {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
             "model": args.model,
             "ship_bar": f">={SHIP_BAR_FRACTION:.0%} value-exact",
             "primary": {"passed": passed, "total": total,
                         "constrained_exact": constrained,
                         "ship": ship, "verdict": verdict},
             "comparison_v360_config": {
                 "passed": sum(1 for r in comparison if r["ok"]),
                 "total": len(comparison)},
             "results": results, "comparison": comparison},
            f, indent=2, ensure_ascii=False,
        )
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
