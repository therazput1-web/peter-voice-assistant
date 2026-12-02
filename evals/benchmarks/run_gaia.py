#!/usr/bin/env python3
"""GAIA subset runner — Peter only (PETER 5.0 Section 11, item 11.1).

Runs the documented GAIA subset (Level 1 validation questions,
``--n`` of them, seeded shuffle — default N=20, seed 20261202)
through Peter and writes a JSON report to ``evals/reports/``.

Protocol (Mialon et al., arXiv 2311.12983): GAIA scores the final
answer by quasi-exact match; the reasoning trace is not graded.
This runner implements that scoring in
:mod:`peter.external_benchmarks.gaia` and reports the result as a
SUBSET score, never as the full GAIA score. The full GAIA score
needs all 166 validation questions (and the hidden 300-question
test set is leaderboard-only).

How Peter answers (``--mode``):

* ``agent-loop`` (default) — each question goes through
  :class:`peter.agent.AgentLoop`, which plans steps and routes
  them to Peter's tools (web search, file tools, ...). This is
  the honest end-to-end path: GAIA questions are multi-step by
  design. Note the loop's step replies are tool outputs, which
  generally do NOT follow the ``FINAL ANSWER:`` marker the prompt
  asks for — extraction then falls back to the reply's last line,
  which usually scores as a miss. That is measured, not hidden.
* ``assistant`` — a single :meth:`peter.assistant.Assistant.handle`
  call per question (one tool route: web instant-answer, then the
  on-device LLM). Simpler, but a single route cannot do the
  multi-step work GAIA Level 1 expects.

Per-question wall-clock timeout (``--timeout-s``, default 600):
on-device LLM calls on a loaded VM have hung for 45+ minutes
before (see ``evals/benchmarks/run_benchmark.py`` §7 note). A
timed-out question is recorded as failed with
``detail="timeout"`` and the run continues; the timeout is
enforced with ``SIGALRM`` on the main thread (Unix only) and is
a no-op where signals are unavailable.

Attachments: a question naming a file is attempted WITH its file
when the file downloads (copied into the run's temp project dir
and named in the prompt). When the file cannot be downloaded —
it is gated exactly like the parquet — the question is still
run, the prompt says so, and the result records
``attachment_unavailable: true``. Such questions count as failed
when Peter's answer is wrong, never as skipped.

Hermetic like ``run_benchmark.py``: a temp profile dir seeded
with the fictional "Alex" profile, a temp project root, the real
``~/.peter`` profile never touched.

Blocked: the GAIA dataset is gated on Hugging Face (HTTP 401
without an accepted-terms token). When the download fails the
runner writes a BLOCKED report (``status: "blocked"``,
``score: null``, no per-question results) and exits 2 — it never
invents a score. Unblock steps: ``docs/external-benchmarks/gaia-setup.md``.

Reshare warning: a completed report contains GAIA validation
questions and answers. Per the dataset's gating terms it must
NOT be committed to the public repo or reshared in crawlable
form. This file is a local measurement record only.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import shutil
import signal
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from evals.benchmarks.run_benchmark import (  # noqa: E402
    make_assistant,
    model_info,
    network_available,
)
from peter.external_benchmarks import gaia as gaia_adapter  # noqa: E402
from peter.external_benchmarks.gaia import (  # noqa: E402
    ADAPTER_VERSION,
    SUBSET_LEVEL,
    SUBSET_N,
    SUBSET_SEED,
    GaiaDownloadError,
    GaiaError,
)

RUNNER_VERSION = "1.0.0"
BENCHMARK_NAME = "peter-gaia-subset"
REPORTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "..", "reports")
DEFAULT_TIMEOUT_S = 600

RESHARE_NOTICE = (
    "A completed report contains GAIA validation questions and "
    "expected answers. Per the dataset's gating terms it must NOT "
    "be committed to the public repo or reshared in crawlable form; "
    "keep it as a local measurement record."
)


class _QuestionTimeout(TimeoutError):
    """A single GAIA question exceeded --timeout-s."""


def resolve_model(name: str | None) -> dict:
    """Resolve the model to run with.

    ``None`` means Peter's default (:func:`peter.llm.find_model`,
    the recommended 1.5B file when present). A name must be a file
    already in ``~/.peter/models/`` — the runner never downloads a
    model. Returns ``{"name", "path", "size_mb"}``.
    """
    from peter.llm import find_model

    if name is None:
        path = find_model()
        if path is None:
            raise GaiaError(
                "no local GGUF model found in ~/.peter/models/; "
                "download one first (see peter/llm.py RECOMMENDED_MODEL)."
            )
    else:
        models_dir = os.path.join(os.path.expanduser("~"), ".peter", "models")
        path = os.path.join(models_dir, name)
        if not os.path.isfile(path):
            if os.path.isdir(models_dir):
                available = ", ".join(sorted(os.listdir(models_dir)))
                raise GaiaError(
                    f"model {name!r} not found in {models_dir}; "
                    f"available: {available}.")
            raise GaiaError(
                f"model {name!r} not found: {models_dir} does not exist.")
    size = os.path.getsize(path) / (1024 * 1024)
    return {"name": os.path.basename(path), "path": path,
            "size_mb": round(size, 1)}


def _run_with_timeout(func, timeout_s: int):
    """Call ``func()`` with a SIGALRM wall-clock timeout (Unix only).

    Returns the function's return value. Raises
    :class:`_QuestionTimeout` on expiry. When ``timeout_s`` is 0
    or SIGALRM is unavailable, runs without a timeout.
    """
    if timeout_s <= 0 or not hasattr(signal, "SIGALRM"):
        return func()

    def _handler(signum, frame):  # noqa: ARG001
        raise _QuestionTimeout(f"exceeded {timeout_s}s")

    previous = signal.signal(signal.SIGALRM, _handler)
    signal.alarm(timeout_s)
    try:
        return func()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def make_run_fn(assistant, mode: str):
    """Build ``run_fn(prompt) -> {reply, agent_status, steps}``.

    ``agent-loop`` mode reuses one :class:`peter.agent.AgentLoop`
    (its budget resets on every ``run``). ``assistant`` mode
    captures ``assistant.say`` exactly like
    ``evals/benchmarks/run_benchmark.py`` does.
    """
    if mode == "agent-loop":
        from peter.agent import AgentLoop

        loop = AgentLoop(ctx=assistant, store=assistant.store,
                         pin_session=getattr(assistant, "pin_session", None),
                         pin_configured=getattr(assistant, "pin_configured", False))

        def run_agent_loop(prompt: str) -> dict:
            run = loop.run(prompt)
            return {
                "reply": "\n".join(run.replies),
                "agent_status": run.status,
                "steps": [
                    {"tool": s.tool, "status": s.status,
                     "verified": s.verified, "reply": s.reply[:200]}
                    for s in run.steps
                ],
            }

        return run_agent_loop

    def run_assistant(prompt: str) -> dict:
        said: list[str] = []
        original_say = assistant.say
        assistant.say = said.append  # type: ignore[method-assign]
        try:
            assistant.handle(prompt)
        finally:
            assistant.say = original_say  # type: ignore[method-assign]
        return {"reply": "\n".join(said), "agent_status": None, "steps": []}

    return run_assistant


def run_one_question(run_fn, row: dict, *, timeout_s: int,
                     project_tmp: str,
                     attachment_downloader=None) -> dict:
    """Run one GAIA row through ``run_fn``; returns the result dict.

    Never raises for a question-level failure: timeouts, loop
    failures and exceptions are recorded as failed results so one
    bad question cannot kill the run.
    """
    info = gaia_adapter.classify_question(row)
    task_id = info["task_id"]
    attachment_available = False
    attachment_unavailable = False
    file_note = None
    if info["needs_file"]:
        try:
            from peter.external_benchmarks.gaia import attachment_local_path

            local_path = attachment_local_path(
                info["file_name"] or "", token=os.environ.get("HF_TOKEN"),
                downloader=attachment_downloader)
            dest = os.path.join(project_tmp,
                                os.path.basename(local_path))
            shutil.copy2(local_path, dest)
            attachment_available = True
            file_note = (
                f"The question's attached file "
                f"'{info['file_name']}' is in your project folder; "
                "use it if you need it."
            )
        except Exception as exc:  # noqa: BLE001 — recorded, not raised
            attachment_unavailable = True
            file_note = (
                f"The question refers to an attached file "
                f"'{info['file_name']}', but it could not be downloaded "
                f"in this run ({exc}). Answer only from what you can "
                "verify another way, and say so if you cannot."
            )
    prompt = gaia_adapter.build_gaia_prompt(row["Question"], file_note)
    expected = str(row.get("Final answer", ""))
    started = time.monotonic()
    reply = ""
    agent_status = None
    steps: list[dict] = []
    error = None
    try:
        outcome = _run_with_timeout(lambda: run_fn(prompt), timeout_s)
        reply = outcome["reply"]
        agent_status = outcome["agent_status"]
        steps = outcome["steps"]
    except _QuestionTimeout:
        error = f"timeout after {timeout_s}s"
    except Exception as exc:  # noqa: BLE001 — recorded, not raised
        error = f"{type(exc).__name__}: {exc}"
    latency_ms = round((time.monotonic() - started) * 1000.0, 1)
    predicted = gaia_adapter.extract_final_answer(reply)
    passed = False
    if error is None:
        passed = gaia_adapter.score_answer(predicted, expected)
        if agent_status is not None and agent_status != "done":
            passed = False
    detail = error or (
        f"agent_status={agent_status} | "
        f"predicted={predicted!r}" if agent_status is not None
        else f"predicted={predicted!r}"
    )
    return {
        "task_id": task_id,
        "level": info["level"],
        "needs_file": info["needs_file"],
        "file_name": info["file_name"],
        "file_type": info["file_type"],
        "attachment_available": attachment_available,
        "attachment_unavailable": attachment_unavailable,
        "mode": "agent-loop" if agent_status is not None else "assistant",
        "agent_status": agent_status,
        "steps": steps,
        "latency_ms": latency_ms,
        "predicted": predicted,
        "expected": expected,
        "passed": passed,
        "detail": detail,
        "reply_excerpt": reply[:500],
    }


def environment(model: dict) -> dict:
    """Everything a reader needs to reproduce (or discount) this run."""
    info = model_info()
    info.update(model)
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "network_available": network_available(),
        "llm_model": info,
    }


def base_report(*, status: str, model: dict, subset: dict,
                mode: str, timeout_s: int) -> dict:
    """Report skeleton shared by blocked and completed runs."""
    return {
        "benchmark": BENCHMARK_NAME,
        "runner_version": RUNNER_VERSION,
        "adapter_version": ADAPTER_VERSION,
        "status": status,
        "date": time.strftime("%Y-%m-%d"),
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "subject": "peter-only",
        "protocol": {
            "paper": gaia_adapter.GAIA_PAPER,
            "paper_id": gaia_adapter.GAIA_PAPER_ID,
            "scoring": ("quasi-exact match on the final answer only "
                        "(see peter/external_benchmarks/gaia.py "
                        "normalize_answer); reasoning trace not graded"),
            "levels": {
                "1": "no tool or one tool, at most ~5 steps",
                "2": "~5-10 steps, several tools",
                "3": "arbitrarily long action sequences",
            },
            "human_baseline_overall": 0.92,
            "paper_gpt4_plugins_overall": 0.15,
        },
        "dataset": dict(gaia_adapter.dataset_identity(),
                        file_sha256=None, downloaded=False),
        "subset": subset,
        "model": model,
        "mode": mode,
        "timeout_s_per_question": timeout_s,
        "environment": environment(model),
        "reshare_notice": RESHARE_NOTICE,
        "blocker": None,
        "summary": {"attempted": 0, "passed": 0, "score": None,
                    "by_level": {}, "attachments_unavailable": 0},
        "results": [],
        "failures": [],
        "notes": [
            "Peter only — no other assistant was measured in this run.",
            "SUBSET score (Level 1 validation, N + seed in 'subset'), "
            "never the full GAIA score. The full validation set is "
            "166 questions; the 300-question test set is hidden behind "
            "the leaderboard.",
            "Questions needing a file attachment that could not be "
            "downloaded were still run and count as failed when wrong, "
            "never as skipped.",
            RESHARE_NOTICE,
        ],
    }


def write_report(report: dict, out_path: str | None) -> str:
    """Write the report JSON; returns the path written."""
    if out_path is None:
        os.makedirs(REPORTS_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d")
        out_path = os.path.join(REPORTS_DIR, f"gaia-{stamp}.json")
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    return out_path


def run(*, level: int = SUBSET_LEVEL, n: int = SUBSET_N,
        seed: int = SUBSET_SEED, mode: str = "agent-loop",
        model_name: str | None = None,
        timeout_s: int = DEFAULT_TIMEOUT_S,
        token: str | None = None) -> dict:
    """Run the GAIA subset; returns the report dict (no file written).

    On a dataset download failure returns a BLOCKED report instead
    of raising, so the caller can write it and exit 2.
    """
    model = resolve_model(model_name)
    subset = {"split": gaia_adapter.SUBSET_SPLIT, "level": level, "n": n,
              "seed": seed, "task_ids": None,
              "definition": (f"{gaia_adapter.SUBSET_SPLIT} split, Level "
                             f"{level}, N={n}, seed={seed}: pool sorted by "
                             "task_id, random.Random(seed).sample.")}
    report = base_report(status="complete", model=model, subset=subset,
                         mode=mode, timeout_s=timeout_s)
    try:
        rows = gaia_adapter.load_validation_rows(token=token)
    except (GaiaDownloadError, GaiaError) as exc:
        report["status"] = "blocked"
        report["blocker"] = {
            "type": type(exc).__name__,
            "status": getattr(exc, "status", None),
            "message": str(exc),
            "unblock": ("Accept the gating terms at "
                        + gaia_adapter.GAIA_DATASET_URL + " with a "
                        "Hugging Face account, set HF_TOKEN, install "
                        "pyarrow + huggingface_hub into an isolated venv, "
                        "then re-run evals/benchmarks/run_gaia.py — see "
                        "docs/external-benchmarks/gaia-setup.md."),
            "evidence": {
                "curl_2026-12-02": (
                    "GET huggingface.co/datasets/gaia-benchmark/GAIA/"
                    "resolve/main/2023/validation/metadata.level1.parquet "
                    "-> HTTP 401 (no token)"),
                "hf_token_present": bool(token or os.environ.get("HF_TOKEN")),
                "token_file_present": os.path.exists(
                    os.path.join(os.path.expanduser("~"),
                                 ".cache", "huggingface", "token")),
            },
        }
        report["notes"].append(
            "BLOCKED: no GAIA score exists. The subset definition above "
            "is the exact definition to run once the dataset is "
            "available; task IDs are unknown until the download "
            "succeeds, so none are listed.")
        return report

    subset_rows = gaia_adapter.select_subset(rows, level=level, n=n, seed=seed)
    report["subset"]["task_ids"] = [str(r.get("task_id", "")) for r in subset_rows]
    assistant, temp_dirs = make_assistant(no_llm=False)
    project_tmp = temp_dirs[1]
    try:
        if model_name is not None:
            from peter.llm import LocalLLM

            assistant._llm = LocalLLM(model_path=model["path"])  # noqa: SLF001
        run_fn = make_run_fn(assistant, mode)
        results = [
            run_one_question(run_fn, row, timeout_s=timeout_s,
                             project_tmp=project_tmp)
            for row in subset_rows
        ]
    finally:
        for tmp in temp_dirs:
            shutil.rmtree(tmp, ignore_errors=True)
    report["dataset"]["downloaded"] = True
    try:
        info = gaia_adapter.validation_file_info(token=token)
        report["dataset"]["file_sha256"] = info["sha256"]
    except (GaiaDownloadError, GaiaError):
        # The rows already loaded; a hash failure must not lose them.
        report["dataset"]["file_sha256"] = None
    report["summary"] = gaia_adapter.summarize_results(results)
    report["results"] = results
    report["failures"] = [
        {"task_id": r["task_id"], "level": r["level"],
         "needs_file": r["needs_file"], "file_type": r["file_type"],
         "attachment_unavailable": r["attachment_unavailable"],
         "detail": r["detail"], "predicted": r["predicted"]}
        for r in results if not r["passed"]
    ]
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Peter GAIA subset evaluation (Peter only)")
    parser.add_argument("--level", type=int, default=SUBSET_LEVEL)
    parser.add_argument("--n", type=int, default=SUBSET_N,
                        help="subset size (default 20)")
    parser.add_argument("--seed", type=int, default=SUBSET_SEED)
    parser.add_argument("--mode", choices=("agent-loop", "assistant"),
                        default="agent-loop")
    parser.add_argument("--model", default=None,
                        help="GGUF file in ~/.peter/models/ (default: "
                             "Peter's default model)")
    parser.add_argument("--timeout-s", type=int, default=DEFAULT_TIMEOUT_S,
                        help="per-question wall-clock timeout, 0 = none")
    parser.add_argument("--token", default=None,
                        help="Hugging Face token (or HF_TOKEN env var)")
    parser.add_argument("--out", default=None,
                        help="report path (default evals/reports/gaia-<date>.json)")
    parser.add_argument("--no-report", action="store_true")
    parser.add_argument("--fail-under", type=float, default=None,
                        help="exit non-zero when the subset score is below this")
    args = parser.parse_args(argv)

    token = args.token or os.environ.get("HF_TOKEN")
    report = run(level=args.level, n=args.n, seed=args.seed, mode=args.mode,
                 model_name=args.model, timeout_s=args.timeout_s, token=token)
    out_path = None
    if not args.no_report:
        out_path = write_report(report, args.out)
        print(f"Report: {out_path}")

    if report["status"] == "blocked":
        blocker = report["blocker"] or {}
        print(f"BLOCKED: {blocker.get('message')}")
        print(f"Unblock: {blocker.get('unblock')}")
        return 2

    summary = report["summary"]
    print(f"GAIA subset: Level {args.level}, N={summary['attempted']}, "
          f"passed {summary['passed']}, "
          f"subset score: {summary['score']}")
    print(f"Attachments unavailable: {summary['attachments_unavailable']}")
    if report["failures"]:
        print(f"Failures ({len(report['failures'])}):")
        for failure in report["failures"]:
            print(f"  {failure['task_id']} [{failure['file_type']}] "
                  f"{failure['detail']}")
    if args.fail_under is not None and summary["score"] is not None \
            and summary["score"] < args.fail_under:
        print(f"FAIL: subset score {summary['score']} < gate {args.fail_under}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
