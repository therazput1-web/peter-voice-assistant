"""Probe whether the on-device LLM emits reliable JSON for small tool
schemas (v3.6.0, A4 decision).

Function calling is only shippable if the model produces *valid,
correct* JSON almost every time — a voice assistant that acts on a
mis-parsed tool call is worse than one that does not offer tool
calls at all. This script asks the 1.5B model for 5 tool calls
(twice each, different seeds) and reports how many parse + match
the expected action/arguments.

Usage:
    python scripts/probe_json.py --model <gguf> [--limit N]
    python scripts/probe_json.py --model <gguf> --seed 7

Exit 0 when the probe ran (whatever the result); the verdict is in
the printed summary + JSON report. The decision rule is in the
report: >= 9/10 valid+correct => JSON is reliable enough to ship;
anything less => function calling is NOT ready, report it as such.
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
    """First {...} block in ``text``, parsed, or None."""
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def run_case(binary: str, model: str, case: dict, seed: int) -> dict:
    prompt = build_prompt_for_bench(case["user"], system=case["system"])
    cmd = [
        binary, "-m", model, "-p", prompt, "-n", "120",
        "--temp", "0.7", "-c", "1024", "-t", "2",
        "--log-disable", "--no-display-prompt", "-s", str(seed),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=300,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return {"name": case["name"], "seed": seed, "ok": False,
                "error": "timed out", "raw": ""}
    raw = proc.stdout or ""
    if "<|im_start|>assistant" in raw:
        raw = raw.split("<|im_start|>assistant", 1)[-1]
    raw = raw.replace("Exiting...", "").strip()
    parsed = _extract_json(raw)
    expect = case["expect"]
    correct = bool(parsed) and all(parsed.get(k) == v for k, v in expect.items())
    return {
        "name": case["name"], "seed": seed, "ok": correct,
        "parsed": parsed, "raw": raw[:500],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Probe LLM JSON reliability.")
    parser.add_argument("--model", required=True)
    parser.add_argument("--binary", default=None)
    parser.add_argument("--limit", type=int, default=0,
                        help="Run only the first N cases (x2 seeds).")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    binary = find_llama_cli(args.binary)
    if not binary:
        print("ERROR: no llama-cli binary found.")
        return 2
    cases = CASES[: args.limit] if args.limit else CASES
    results = []
    for i, case in enumerate(cases):
        for seed in (args.seed, args.seed + 1):
            result = run_case(binary, args.model, case, seed)
            results.append(result)
            status = "OK " if result["ok"] else "FAIL"
            print(f"  [{status}] {case['name']} (seed {seed}): "
                  f"{result.get('parsed') or result['raw'][:80]!r}")
    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    verdict = (
        "JSON reliable enough to ship function calling"
        if passed >= 9 and total == 10
        else "JSON NOT reliable enough — do NOT ship function calling"
    )
    print(f"\n{passed}/{total} valid+correct. {verdict}.")
    out_path = args.out or os.path.join(
        DEFAULT_OUT_DIR, f"json-probe-{time.strftime('%Y%m%d-%H%M%S')}.json"
    )
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(
            {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
             "model": args.model, "passed": passed, "total": total,
             "verdict": verdict, "results": results},
            f, indent=2, ensure_ascii=False,
        )
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
