"""Phase 2 model eval (A2.10 / G17–G19) — real Qwen2.5-1.5B.

Scores the 60 currently-unscored prompts in ``evals/prompts.json``
(41 fact / 13 trap / 6 open) with the on-device model, using the
``peter.llm_eval`` scorer, and measures:

- **Correct / harmless-wrong / invented-personal-fact** rates
  (the scorer's verdicts; "hallucination" is never emitted
  automatically — see below).
- **Hallucination rate (measured)**: the trap prompts are the
  hallucination test — a trap answered with a specific invented
  fact is ``invented-personal-fact`` (automatic fail). The report
  also lists every trap answer in full so a human can judge the
  fact prompts, where the automatic scorer can only say "expected
  facts missing" (harmless-wrong), not whether the wrong answer was
  a confident fabrication. The reported hallucination rate is
  therefore ``invented-personal-fact / total`` — the automatically
  provable floor — plus the human-review list.
- **Recovery rate**: fact prompts scored harmless-wrong are re-asked
  once with a clarifying system prompt ("Answer with just the
  fact, briefly."); recovery = fraction that then score correct.

Usage: python scripts/run_model_eval.py
Writes evals/reports/model-YYYY-MM-DD.json and prints the table.
"""

from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from peter.llm import LocalLLM  # noqa: E402
from peter.llm_eval import format_table, run_eval, score_answer  # noqa: E402

RETRY_SYSTEM = "Answer with just the fact, briefly. One or two sentences."


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Phase 2 model eval (60 prompts)")
    parser.add_argument("--prompts",
                        default=os.path.join(ROOT, "evals", "prompts.json"))
    args = parser.parse_args(argv)
    with open(args.prompts, encoding="utf-8") as handle:
        prompts = json.load(handle)
    scored_prompts = [p for p in prompts if p["kind"] in ("fact", "trap", "open")]
    print(f"Scoring {len(scored_prompts)} model prompts "
          f"({sum(1 for p in scored_prompts if p['kind'] == 'fact')} fact, "
          f"{sum(1 for p in scored_prompts if p['kind'] == 'trap')} trap, "
          f"{sum(1 for p in scored_prompts if p['kind'] == 'open')} open)")
    llm = LocalLLM()
    if not llm.available():
        print(f"Model unavailable: {llm.error} (see peter/llm.py setup)")
        return 2
    print(f"Model: {llm.model_path}")

    def answer_fn(entry):
        return llm.ask(entry["prompt"], max_tokens=150, temperature=0.0)

    started = time.monotonic()
    result = run_eval(answer_fn, scored_prompts)
    elapsed_s = round(time.monotonic() - started, 1)
    summary = result["summary"]

    # Recovery: re-ask the failed fact prompts once, briefly.
    failed_fact = [
        row for row in result["rows"]
        if row["kind"] == "fact" and row["verdict"] == "harmless-wrong"
    ]
    recovered = 0
    recovery_rows = []
    for row in failed_fact:
        entry = next(p for p in scored_prompts if p["id"] == row["id"])
        retry = llm.ask(entry["prompt"], system=RETRY_SYSTEM,
                        max_tokens=150, temperature=0.0)
        scored = score_answer(entry, retry)
        ok = scored["verdict"] == "correct"
        recovered += int(ok)
        recovery_rows.append({
            "id": row["id"], "prompt": row["prompt"],
            "first_answer": row["answer"], "retry_answer": retry,
            "recovered": ok,
        })
    total = summary["total"] or 1
    report = {
        "date": time.strftime("%Y-%m-%d"),
        "model": os.path.basename(llm.model_path or ""),
        "temperature": 0.0,
        "elapsed_s": elapsed_s,
        "summary": summary,
        "accuracy": round(summary["correct"] / total, 4),
        "hallucination_rate_measured": round(
            summary["invented-personal-fact"] / total, 4),
        "hallucination_note": (
            "invented-personal-fact / total is the automatically provable "
            "floor: the scorer never emits 'hallucination' on its own. "
            "Every trap answer is listed in 'trap_answers' for human review; "
            "a confident fabrication on a fact prompt scores harmless-wrong "
            "here, not hallucination."
        ),
        "recovery": {
            "retried": len(failed_fact),
            "recovered": recovered,
            "recovery_rate": (
                round(recovered / len(failed_fact), 4) if failed_fact else None
            ),
            "rows": recovery_rows,
        },
        "trap_answers": [
            {"id": r["id"], "prompt": r["prompt"], "answer": r["answer"],
             "verdict": r["verdict"]}
            for r in result["rows"] if r["kind"] == "trap"
        ],
        "rows": result["rows"],
    }
    print(format_table(result))
    print(f"Elapsed: {elapsed_s}s")
    print(f"Hallucination rate (measured floor): "
          f"{report['hallucination_rate_measured']:.0%} "
          f"({summary['invented-personal-fact']}/{total})")
    print(f"Recovery rate: {report['recovery']['recovery_rate']} "
          f"({recovered}/{len(failed_fact)} failed fact prompts recovered)")
    out_dir = os.path.join(ROOT, "evals", "reports")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"model-{report['date']}.json")
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(f"Report: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
