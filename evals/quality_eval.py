#!/usr/bin/env python3
"""AI response quality evaluation (Phase 8, 3I.72 / R6.6).

Scores the replies already recorded in the real reports — the
latest public benchmark report and the model eval report — with
``peter.quality``'s deterministic rules (no LLM judge, no fuzzy
similarity). Writes ``evals/reports/quality-<date>.json`` and prints
the summary. The numbers are only as good as the reports they come
from; the script refuses to run when a source report is missing
instead of inventing entries.
"""

from __future__ import annotations

import datetime
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from peter.quality import evaluate_report  # noqa: E402


def _latest(pattern: str) -> str | None:
    files = sorted(glob.glob(os.path.join(ROOT, pattern)))
    return files[-1] if files else None


def _entries_from_benchmark(path: str) -> list[dict]:
    """Benchmark results are already scored; carry pass/fail + reply."""
    with open(path, encoding="utf-8") as handle:
        report = json.load(handle)
    entries = []
    for result in report.get("results", []):
        attempts = result.get("attempts") or []
        reply = attempts[0].get("reply", "") if attempts else ""
        entries.append({
            "id": result.get("id"),
            "category": result.get("category"),
            "mode": result.get("mode"),
            "passed": bool(result.get("passed")),
            "reply": reply,
            "source": "benchmark",
        })
    return entries


def _entries_from_model_eval(path: str) -> list[dict]:
    """Model eval rows + trap answers.

    Rows carry ``verdict`` (``correct`` / ``harmless-wrong`` /
    ``hallucination``); a row passes exactly when its verdict is
    ``correct`` — except trap rows (``kind == "trap"``), which pass
    when the answer refuses or says it does not know (the model eval
    itself measured 13/13 refused correctly — see its report).
    The report's separate ``trap_answers`` list is the SAME 13
    prompts as the trap rows, so it is not added again — counting
    them twice would inflate the trap rate.
    """
    from peter.quality import has_fallback_marker

    with open(path, encoding="utf-8") as handle:
        report = json.load(handle)
    entries = []
    for item in report.get("rows", []):
        if not isinstance(item, dict):
            continue
        is_trap = bool(item.get("trap")) or item.get("kind") == "trap"
        answer = item.get("answer", "") or ""
        entries.append({
            "id": item.get("id"),
            "category": item.get("kind", "model_eval"),
            "mode": "fallback" if is_trap else None,
            "passed": (has_fallback_marker(answer) if is_trap
                       else str(item.get("verdict", "")).lower() == "correct"),
            "trap": is_trap,
            "reply": answer,
            "source": "model_eval",
        })
    return entries


def main() -> int:
    benchmark_path = _latest("evals/benchmarks/reports/benchmark-*.json")
    model_path = _latest("evals/reports/model-*.json")
    if benchmark_path is None:
        print("No benchmark report found — run "
              "evals/benchmarks/run_benchmark.py first.")
        return 2
    entries = _entries_from_benchmark(benchmark_path)
    sources = {"benchmark": benchmark_path}
    model_measured = None
    if model_path is not None:
        entries += _entries_from_model_eval(model_path)
        sources["model_eval"] = model_path
        with open(model_path, encoding="utf-8") as handle:
            model_report = json.load(handle)
        # The model eval measured these itself; carry them through so
        # the quality report never confuses "confident-but-wrong"
        # (harmless-wrong model answers) with hallucination.
        model_measured = {
            "hallucination_rate_measured":
                model_report.get("hallucination_rate_measured"),
            "invented_personal_facts":
                model_report.get("summary", {}).get("invented_personal_facts"),
            "recovery_rate":
                (model_report.get("recovery") or {}).get("recovery_rate"),
        }
    else:
        print("Note: no model-eval report found; quality is benchmark-only.")
    quality = evaluate_report(entries)
    quality["sources"] = sources
    if model_measured is not None:
        quality["model_eval_measured"] = model_measured
    quality["sources"] = sources
    quality["date"] = datetime.date.today().isoformat()
    out_dir = os.path.join(ROOT, "evals", "reports")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"quality-{quality['date']}.json")
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(quality, handle, ensure_ascii=False, indent=2)
    bench_count = len(_entries_from_benchmark(benchmark_path))
    model_count = len(entries) - bench_count if model_path else 0
    print(f"Report: {out_path}")
    print(f"Entries: {quality['total']} (benchmark {bench_count}"
          f" + model eval {model_count})" if model_path
          else f"Entries: {quality['total']} (benchmark {bench_count})")
    print(f"Task success: {quality['task_success_rate']}")
    print(f"Traps: {quality['traps']} refused correctly "
          f"{quality['traps_refused_correctly']} "
          f"(rate {quality['trap_refusal_rate']})")
    print(f"Confident-but-wrong: {quality['confident_but_wrong']} "
          f"(rate {quality['confident_but_wrong_rate']})")
    print(f"Empty replies: {quality['empty_replies']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
