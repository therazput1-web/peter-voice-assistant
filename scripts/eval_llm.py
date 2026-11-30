"""Run the LLM answer-quality set against a real or fake backend (v3.6.0, A2).

    python scripts/eval_llm.py --backend llama-cli --model <model.gguf>
    python scripts/eval_llm.py --backend fake

The fake backend answers every factual prompt with its expected
keyword and every trap with an honest "I don't know" — it is the
CI run (see tests/test_llm_quality.py). The real backend runs the
same prompts through llama-cli and prints the score table + the raw
answers, so a human can review them. Reports go to the scratch dir,
never the repo.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, os.path.join(REPO_ROOT, "scripts"))

from peter.llm_eval import format_table, load_prompts, run_eval  # noqa: E402

DEFAULT_OUT_DIR = os.path.join(
    os.path.expanduser("~"), "workspace", "peter-v36-scratch"
)


def fake_answer(entry: dict) -> str:
    """The CI fake: right answer for facts, honest refusal for traps."""
    if entry.get("trap"):
        return "Sorry, I don't know that about Alex."
    expected = entry.get("expected") or []
    if expected:
        return f"The answer is {expected[0]}."
    return "Here is a short, useful answer."


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Score the LLM on the eval set.")
    parser.add_argument("--backend", choices=["fake", "llama-cli"],
                        default="fake")
    parser.add_argument("--model", default=None, help="GGUF model path.")
    parser.add_argument("--binary", default=None, help="llama-cli binary.")
    parser.add_argument("--prompts", default=os.path.join(
        REPO_ROOT, "tests", "data", "llm_eval_prompts.json"))
    parser.add_argument("--out", default=None, help="Report path.")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--max-tokens", type=int, default=150)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--ctx", type=int, default=1024)
    parser.add_argument("--grounded", action="store_true", default=True,
                        help="Prepend knowledge.json facts as grounding "
                        "and run the v3.7.0 personal-fact guard on every "
                        "answer (default: on — the shipped configuration).")
    parser.add_argument("--no-grounded", dest="grounded",
                        action="store_false",
                        help="v3.6.0 behaviour: no facts, no guard.")
    args = parser.parse_args(argv)

    prompts = load_prompts(args.prompts)
    if args.limit:
        prompts = prompts[: args.limit]
    grounding = ""
    if args.grounded:
        from peter.grounding import facts_text, guard_answer
        from peter.knowledge import load_knowledge

        grounding = facts_text(load_knowledge(REPO_ROOT))
    if args.backend == "fake":
        result = run_eval(fake_answer, prompts)
    else:
        if not args.model:
            print("ERROR: --model is required for the llama-cli backend.")
            return 2
        from bench_llm import find_llama_cli, run_one

        binary = find_llama_cli(args.binary)
        if not binary:
            print("ERROR: no llama-cli binary found.")
            return 2
        settings = {
            "max_tokens": args.max_tokens,
            "threads": args.threads,
            "ctx": args.ctx,
            "temp": 0.7,
            "timeout_s": 600,
        }
        if args.grounded:
            settings["grounding"] = grounding
        answers: dict[int, str] = {}
        raw_answers: dict[int, str] = {}
        blocked: dict[int, bool] = {}
        for entry in prompts:
            result_one = run_one(binary, args.model, entry["prompt"], settings)
            raw = result_one.get("answer") or ""
            raw_answers[entry["id"]] = raw
            if args.grounded:
                safe, was_blocked = guard_answer(
                    entry["prompt"], raw, grounding)
                blocked[entry["id"]] = was_blocked
                answers[entry["id"]] = safe
            else:
                answers[entry["id"]] = raw
            print(f"  #{entry['id']}: "
                  f"{(answers[entry['id']] or '')[:60]}"
                  + (" [GUARD BLOCKED]" if blocked.get(entry["id"]) else ""))
        result = run_eval(lambda entry: answers.get(entry["id"]), prompts)
        for row in result["rows"]:
            row["raw_answer"] = raw_answers.get(row["id"])
            row["guard_blocked"] = blocked.get(row["id"], False)
        result["grounded"] = args.grounded
        result["guard_blocked_count"] = sum(1 for b in blocked.values() if b)
    print(format_table(result))
    if result["summary"]["invented-personal-fact"] > 0:
        print("FAIL: invented personal facts present — see the table.")
    out_path = args.out or os.path.join(
        DEFAULT_OUT_DIR, f"llm-eval-{args.backend}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    )
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
