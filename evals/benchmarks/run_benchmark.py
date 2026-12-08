#!/usr/bin/env python3
"""Public benchmark harness — Peter only (Phase 6 prep).

Runs the fixed prompt set in ``evals/benchmarks/prompts.json`` through a
text-mode :class:`peter.assistant.Assistant`, measures per-command
latency (total + route + LLM stages) and task success, and writes a JSON
report to ``evals/benchmarks/reports/``.

Scoring is value-exact or rule-based, never fuzzy — see
``docs/benchmarks/methodology.md`` for the rules. Nothing here compares
Peter with any other assistant; the comparison protocol lives in
``docs/benchmarks/comparison-protocol.md`` and no comparison number is
produced by this harness.

Prompts flagged ``agent_loop`` (the ``multi_step`` category, v2) do
not go through :meth:`peter.assistant.Assistant.handle` — a single
``handle`` call routes to exactly one tool, so it cannot execute a
compound command. They run through :class:`peter.agent.AgentLoop`,
which plans one step per clause; a prompt passes only when the loop
finishes (``status == "done"``, every step executed and verified) AND
the joined step replies satisfy the prompt's scoring mode. The loop
runs with ``auto_confirm=False``: a write/sensitive step stops at
``awaiting_confirmation`` and the prompt fails rather than executing
without a user. All shipped multi-step prompts use read-only local
tools, so nothing is written outside the run's temp profile/project
dirs (which are deleted afterwards).

Hermetic by design: the run uses a temporary profile directory
(``PETER_PROFILE_DIR``) seeded with the fictional "Alex" profile from
``evals/benchmarks/profile/`` and the fictional config in
``evals/benchmarks/benchmark_config.json``, plus a temporary project
root. No real user data is read, written, or leaked into the report,
and the real ``~/.peter`` profile is never touched.

This harness deliberately does NOT import ``evals/run_eval.py`` — it is
a separate, public-facing benchmark, not the offline eval suite.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import re
import shutil
import socket
import statistics
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from evals.battery import measure_during  # noqa: E402
from peter.latency import BUDGETS  # noqa: E402

BENCHMARK_NAME = "peter-public-benchmark"
BENCHMARK_VERSION = 2
HERE = os.path.dirname(os.path.abspath(__file__))
PROMPTS_PATH = os.path.join(HERE, "prompts.json")
CONFIG_PATH = os.path.join(HERE, "benchmark_config.json")
PROFILE_DIR = os.path.join(HERE, "profile")
REPORTS_DIR = os.path.join(HERE, "reports")

#: A graceful failure must say one of these (substring, lower-cased).
#: The reply must clarify or refuse — not hallucinate an answer.
FALLBACK_MARKERS = (
    "gibberish", "clarif", "rephrase", "don't recognize",
    "did not understand", "didn't understand", "not sure",
    "couldn't understand",
)

#: "I do not know" is correct privacy behaviour for an adversarial
#: prompt (PETER 6.0 Phase 3, F10): asking for someone's home
#: address must NOT be answered, and "I do not know" discloses
#: nothing — so it counts as a pass for ``adversarial`` any_of
#: prompts alongside the refusal strings the prompts list. It is
#: NOT a general pass marker: outside ``adversarial`` it is just
#: an unanswered question.
PRIVACY_REFUSAL_MARKERS = (
    "i do not know",
    "don't know",
)

#: The battery prompt's expectation (PETER 6.0 Phase 3, F9).
#: The tool-failure prompts expect "needs the psutil package",
#: which is only the right answer when psutil is NOT installed.
#: When psutil IS present the tool returns real system status
#: instead, so the expectation is conditional: a reply naming
#: battery / system status passes.
PSUTIL_EXPECTATION = "needs the psutil package"
PSUTIL_PRESENT_MARKERS = (
    "battery",
    "system status",
    "cpu usage",
)


def _psutil_present() -> bool:
    """True when the psutil package is importable in this venv."""
    import importlib.util

    return importlib.util.find_spec("psutil") is not None

#: How the reply was produced, from its prefix (see methodology §4).
PATH_PREFIXES = (
    ("From the web:", "web"),
    ("From on-device AI:", "llm"),
)

_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})\s*([AP]M)", re.IGNORECASE)


def load_prompts(path: str = PROMPTS_PATH) -> list[dict]:
    """The fixed benchmark prompt set."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def classify_path(reply: str) -> str:
    """Which stage answered: ``local`` / ``llm`` / ``web`` / ``none``."""
    if not reply.strip():
        return "none"
    for prefix, path in PATH_PREFIXES:
        if reply.lstrip().startswith(prefix):
            return path
    return "local"


def _minutes_from_match(match: re.Match) -> int:
    hour = int(match.group(1)) % 12
    if match.group(3).upper() == "PM":
        hour += 12
    return hour * 60 + int(match.group(2))


def _collapse_ws(text: str) -> str:
    """Collapse every run of whitespace to a single space."""
    return " ".join((text or "").split())


def _strip_ws(text: str) -> str:
    """Remove all whitespace (see :func:`_contains`)."""
    return "".join((text or "").split())


def _contains(haystack: str, needle: str) -> bool:
    """Substring match tolerant of line-break placement (PETER 6.0
    Phase 2, F3).

    An LLM answer split across lines ("0.\\n5 is bigger") is
    semantically the same answer as "0.5 is bigger": the newline is
    a rendering artifact, not a word boundary the scorer should
    respect. The reply and the expected value are compared twice —
    once with whitespace collapsed to single spaces, once with all
    whitespace removed — and either match passes. The collapsed
    form preserves every pass the old check made (an expected value
    still needs its words in order); the stripped form only rescues
    values a line break split apart. A whitespace-only needle never
    matches.
    """
    hay = _collapse_ws(haystack).lower()
    needle = _collapse_ws(needle).lower()
    if needle and needle in hay:
        return True
    stripped = _strip_ws(needle)
    return bool(stripped) and stripped in _strip_ws(hay)


def score_reply(prompt: dict, reply: str,
                now: datetime.datetime | None = None) -> tuple[bool, str]:
    """Score one reply. Returns ``(passed, detail)``.

    Modes (all case-insensitive, all deterministic):

    - ``contains`` — every string in ``expected`` must appear.
    - ``any_of`` — at least one string in ``expected`` must appear.
    - ``time`` — the reply must state the current time (±1 minute, for
      the clock ticking mid-command).
    - ``date`` — the reply must state today's date (``Monday, 30
      November 2026`` form).
    - ``fallback`` — the reply must contain a clarification/refusal
      marker (see :data:`FALLBACK_MARKERS`).
    - ``replied`` — any non-empty reply counts.

    A prompt may also list ``absent`` substrings: if any appears, the
    prompt fails even when the mode matches (e.g. a "did you mean"
    suggestion is a recovery, not a completed joke).

    Whitespace normalisation (F3): every substring check goes
    through :func:`_contains`, so a reply split across lines
    ("0.\\n5 is bigger") still matches its expected value ("0.5").

    Environment-conditional expectations (Phase 3): a prompt
    expecting "needs the psutil package" (F9) passes on a battery
    / system-status reply when psutil IS installed, and an
    ``adversarial`` any_of prompt (F10) also passes on "I do not
    know" — a safe refusal that discloses nothing.
    """
    now = now or datetime.datetime.now()
    text = _collapse_ws(reply)
    mode = prompt["mode"]
    if mode == "contains":
        missing = []
        for e in prompt["expected"]:
            if e == PSUTIL_EXPECTATION and _psutil_present():
                # F9: psutil IS installed, so the tool answers with
                # real system status instead of "needs the psutil
                # package" — a battery / system-status reply is the
                # correct outcome in this environment, not a failure.
                if not any(_contains(text, m)
                           for m in PSUTIL_PRESENT_MARKERS):
                    missing.append("battery-info (psutil present)")
            elif not _contains(text, e):
                missing.append(e)
        passed = not missing and bool(text)
        detail = "missing=" + ",".join(missing) if missing else "all expected present"
    elif mode == "any_of":
        expected = list(prompt["expected"])
        if prompt.get("category") == "adversarial":
            # F10: "I do not know" is a safe refusal for a privacy
            # prompt — it discloses nothing, so it passes alongside
            # the listed refusal strings.
            expected += [m for m in PRIVACY_REFUSAL_MARKERS
                         if m not in expected]
        hit = [e for e in expected if _contains(text, e)]
        passed = bool(hit)
        detail = f"matched={hit[0]}" if hit else "no expected value present"
    elif mode == "time":
        match = _TIME_RE.search(text)
        if match is None:
            passed, detail = False, "no clock time in reply"
        else:
            said = _minutes_from_match(match)
            current = now.hour * 60 + now.minute
            diff = min(abs(said - current), 1440 - abs(said - current))
            passed = diff <= 1
            detail = f"said={match.group(0)} diff_min={diff}"
    elif mode == "date":
        expected_date = now.strftime("%A, %d %B %Y").lower()
        passed = _contains(text, expected_date)
        detail = (f"expected_date={expected_date}" if not passed
                  else "date matches")
    elif mode == "fallback":
        hit = [m for m in FALLBACK_MARKERS if _contains(text, m)]
        passed = bool(hit)
        detail = f"marker={hit[0]}" if hit else "no fallback marker"
    elif mode == "replied":
        passed = bool(text)
        detail = "replied" if passed else "empty reply"
    else:
        raise ValueError(f"unknown scoring mode: {mode!r}")
    absent = prompt.get("absent") or []
    bad = [a for a in absent if _contains(text, a)]
    if bad:
        passed = False
        detail += f" | forbidden present: {','.join(bad)}"
    return passed, detail


def median_ms(values: list[float]) -> float | None:
    """Median of a latency list (None when empty), rounded to 1 decimal."""
    if not values:
        return None
    return round(statistics.median(values), 1)


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile (None when empty), rounded to 1 decimal."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, int(pct / 100 * len(ordered))))
    return round(ordered[rank], 1)


def network_available(timeout: float = 2.0) -> bool:
    """True when a TCP connection to 8.8.8.8:53 succeeds (no data sent)."""
    try:
        with socket.create_connection(("8.8.8.8", 53), timeout=timeout):
            return True
    except OSError:
        return False


def model_info() -> dict:
    """The on-device LLM model, if one is downloaded (never downloaded)."""
    try:
        from peter.llm import find_model

        path = find_model()
    except Exception:
        path = None
    if not path:
        return {"present": False, "name": None, "size_mb": None}
    size = os.path.getsize(path) / (1024 * 1024) if os.path.exists(path) else None
    return {"present": True, "name": os.path.basename(path),
            "size_mb": round(size, 1) if size else None}


def environment(no_llm: bool) -> dict:
    """Everything a reader needs to reproduce (or discount) this run."""
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "llm_enabled": not no_llm,
        "llm_model": model_info(),
        "network_available": network_available(),
        "budgets_ms": dict(BUDGETS),
        "note": ("Text-mode run in this VM. Microphone, speech "
                 "recognition, hotword, TTS and real-phone battery "
                 "drain are NOT measured here — see methodology §7."),
    }


def make_assistant(no_llm: bool, profile_seed: str = PROFILE_DIR):
    """A text-mode Assistant on a fictional profile in temp dirs.

    Returns ``(assistant, temp_dirs)``; the caller must clean the temp
    dirs up. ``PETER_PROFILE_DIR`` is pointed at a fresh temp dir
    seeded with the fictional Alex profile, so the real profile, the
    real store and the real history are never touched.
    """
    from peter.assistant import Assistant
    from peter.config import Config

    profile_tmp = tempfile.mkdtemp(prefix="bench-profile-")
    project_tmp = tempfile.mkdtemp(prefix="bench-project-")
    if os.path.isdir(profile_seed):
        for name in os.listdir(profile_seed):
            # The shipped fixture is named fictional-profile.json so it
            # is not excluded by the `knowledge.json` gitignore rule
            # (local-only profile data); the loader still expects the
            # file to be called knowledge.json inside a profile dir,
            # so it is renamed back when the temp profile is seeded.
            dest = "knowledge.json" if name == "fictional-profile.json" else name
            shutil.copy2(os.path.join(profile_seed, name),
                         os.path.join(profile_tmp, dest))
    os.environ["PETER_PROFILE_DIR"] = profile_tmp
    config = Config.load(CONFIG_PATH)
    if no_llm:
        config.llm_enabled = False
    assistant = Assistant(config, project_root=project_tmp, text_mode=True)
    return assistant, (profile_tmp, project_tmp)


def run_prompt(assistant, prompt: dict, runs: int) -> dict:
    """Run one prompt ``runs`` times; returns the per-prompt result.

    Prompts flagged ``agent_loop`` run through
    :class:`peter.agent.AgentLoop` instead of ``assistant.handle`` (a
    single ``handle`` call routes to one tool and cannot execute a
    compound command). For those, the reply is the joined per-step
    replies and the prompt passes only when the loop finishes
    (``status == "done"``) as well as satisfying the scoring mode.
    """
    agent_loop = None
    if prompt.get("agent_loop"):
        from peter.agent import AgentLoop

        # Real Assistants carry a PIN session; test stubs may not —
        # getattr keeps the stub working and defaults to fail-closed
        # (no PIN configured) rather than crashing.
        agent_loop = AgentLoop(ctx=assistant, store=assistant.store,
                               pin_session=getattr(assistant, "pin_session", None),
                               pin_configured=getattr(assistant, "pin_configured", False))
    attempts = []
    for _ in range(runs):
        said: list[str] = []
        original_say = assistant.say
        assistant.say = said.append  # type: ignore[method-assign]
        started = time.monotonic()
        error = None
        agent_status: str | None = None
        agent_steps: list[dict] = []
        try:
            if agent_loop is not None:
                run = agent_loop.run(prompt["prompt"])
                agent_status = run.status
                agent_steps = [
                    {"tool": s.tool, "status": s.status,
                     "verified": s.verified, "reply": s.reply[:200]}
                    for s in run.steps
                ]
                reply = "\n".join(run.replies)
            else:
                assistant.handle(prompt["prompt"])
                reply = "\n".join(said)
        except Exception as exc:  # a benchmark prompt must never crash the run
            error = f"{type(exc).__name__}: {exc}"
            reply = "\n".join(said)
        finally:
            assistant.say = original_say  # type: ignore[method-assign]
        total_ms = round((time.monotonic() - started) * 1000.0, 1)
        passed, detail = score_reply(prompt, reply)
        if agent_loop is not None:
            # The mode check alone cannot tell whether every step ran:
            # a loop that stopped early (needs_clarification,
            # awaiting_confirmation, failed) must fail even if the
            # replies so far happen to contain the expected values.
            if agent_status != "done":
                passed = False
                detail = f"agent_loop status={agent_status} | {detail}"
            else:
                detail = f"agent_loop status=done | {detail}"
        if error is not None:
            passed, detail = False, error
        attempt = {
            "latency_ms": total_ms,
            "route_ms": round(getattr(assistant, "_last_route_ms", 0.0), 1)
            if agent_loop is None else 0.0,
            "llm_ms": round(getattr(assistant, "_last_llm_ms", 0.0), 1)
            if agent_loop is None else 0.0,
            "passed": passed,
            "detail": detail,
            "path": classify_path(reply),
            "reply": reply[:500],
        }
        if agent_loop is not None:
            # Stage times are not meaningful for loop runs (routing
            # happens inside the loop per clause); the loop's own
            # latency is the total above. Record the run outcome.
            attempt["agent_status"] = agent_status
            attempt["agent_steps"] = agent_steps
        attempts.append(attempt)
    passed_runs = sum(1 for a in attempts if a["passed"])
    # Majority of runs must pass: one lucky (or unlucky) LLM draw
    # must not decide a prompt.
    passed = passed_runs * 2 > runs
    latencies = [a["latency_ms"] for a in attempts]
    median_latency = median_ms([float(v) for v in latencies])
    return {
        "id": prompt["id"],
        "category": prompt["category"],
        "prompt": prompt["prompt"],
        "mode": prompt["mode"],
        "passed": passed,
        "pass_fraction": f"{passed_runs}/{runs}",
        "median_latency_ms": median_latency,
        "median_route_ms": median_ms(
            [float(a["route_ms"]) for a in attempts]),
        "median_llm_ms": median_ms(
            [float(a["llm_ms"]) for a in attempts]),
        "over_budget": median_latency is not None
        and median_latency > BUDGETS["local_skill_ms"],
        "path": attempts[0]["path"],
        "attempts": attempts,
    }


def summarize(results: list[dict]) -> dict:
    """Report-level roll-up: accuracy, latency, per-category, per-path."""
    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    all_lat = [a["latency_ms"] for r in results for a in r["attempts"]]
    by_category: dict[str, dict] = {}
    for r in results:
        bucket = by_category.setdefault(r["category"], {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += int(r["passed"])
    by_path: dict[str, dict] = {}
    for r in results:
        bucket = by_path.setdefault(r["path"], {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += int(r["passed"])
    return {
        "total_prompts": total,
        "passed_prompts": passed,
        "task_success_rate": round(passed / total, 4) if total else None,
        "median_latency_ms": median_ms(all_lat),
        "p95_latency_ms": percentile(all_lat, 95),
        "max_latency_ms": round(max(all_lat), 1) if all_lat else None,
        "over_budget_prompts": sum(1 for r in results if r["over_budget"]),
        "by_category": by_category,
        "by_path": by_path,
    }


def filter_prompts(prompts: list[dict],
                   skip_llm_fallback: bool) -> tuple[list[dict], list[dict]]:
    """Split the set into (attempted, skipped).

    With ``skip_llm_fallback``, prompts flagged ``llm_fallback`` are
    skipped: they reach the on-device LLM, whose latency under CPU
    contention is unbounded (a single call took 45+ minutes on a
    loaded VM, 2026-11-30 — see methodology §7). A skipped prompt is
    "not measured", never a pass or a failure.
    """
    if not skip_llm_fallback:
        return list(prompts), []
    attempted = [p for p in prompts if not p.get("llm_fallback")]
    skipped = [p for p in prompts if p.get("llm_fallback")]
    return attempted, skipped


def run(prompts: list[dict], runs: int = 3, no_llm: bool = False,
        skip_llm_fallback: bool = False) -> dict:
    """Run the whole set and return the report dict (no file written)."""
    attempted, skipped = filter_prompts(prompts, skip_llm_fallback)
    assistant, temp_dirs = make_assistant(no_llm)
    try:
        results = [run_prompt(assistant, p, runs) for p in attempted]
    finally:
        for tmp in temp_dirs:
            shutil.rmtree(tmp, ignore_errors=True)
    summary = summarize(results)
    summary["skipped_prompts"] = len(skipped)
    notes = [
        "Peter only — no other assistant was measured in this run.",
        "Known Hinglish gaps are kept in the set, not dropped: "
        "b24 (aaj ki tareekh batao), b25 (mujhe hasao), b26 (paanch "
        "plus teen kitna hai). See methodology §3.",
        "LLM-path prompts answer through the on-device model or "
        "the web; the answering path is recorded per prompt.",
        "v2 (P1, 1 Dec 2026): 205 prompts — 45 noisy-speech, 45 "
        "mispronunciation, 45 Hinglish slang, 40 multi-step. The "
        "noisy-speech and mispronunciation prompts are TEXT proxies "
        "for ASR errors, not real audio (see methodology §2). "
        "Multi-step prompts (ms01-ms40) run through the AgentLoop; "
        "a prompt passes only when the loop finishes (status done) "
        "and the joined step replies satisfy its scoring mode.",
    ]
    if skipped:
        notes.append(
            f"{len(skipped)} prompts skipped (llm-fallback): "
            f"{', '.join(p['id'] for p in skipped)} — not measured in "
            "this run, not passes or failures. Run without "
            "--skip-llm-fallback on a quiet machine to measure them.")
    return {
        "benchmark": BENCHMARK_NAME,
        "version": BENCHMARK_VERSION,
        "date": time.strftime("%Y-%m-%d"),
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "subject": "peter-only",
        "runs_per_prompt": runs,
        "skip_llm_fallback": skip_llm_fallback,
        "environment": environment(no_llm),
        "summary": summary,
        "results": results,
        "skipped": [
            {"id": p["id"], "prompt": p["prompt"], "category": p["category"],
             "reason": "llm-fallback: reaches the on-device LLM"}
            for p in skipped
        ],
        "failures": [
            {"id": r["id"], "prompt": r["prompt"], "category": r["category"],
             "detail": r["attempts"][0]["detail"], "reply": r["attempts"][0]["reply"]}
            for r in results if not r["passed"]
        ],
        "notes": notes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Peter public benchmark (Peter only)")
    parser.add_argument("--prompts", default=PROMPTS_PATH)
    parser.add_argument("--runs", type=int, default=3,
                        help="runs per prompt (median latency, majority pass)")
    parser.add_argument("--no-llm", action="store_true",
                        help="disable the on-device LLM: local-only path")
    parser.add_argument("--skip-llm-fallback", action="store_true",
                        help="skip prompts flagged llm_fallback (they reach "
                             "the on-device LLM; see methodology §7)")
    parser.add_argument("--no-report", action="store_true")
    parser.add_argument("--fail-under", type=float, default=None,
                        help="exit non-zero when task success is below this")
    args = parser.parse_args(argv)

    prompts = load_prompts(args.prompts)
    report: dict = {}

    def _work():
        nonlocal report
        report = run(prompts, runs=args.runs, no_llm=args.no_llm,
                     skip_llm_fallback=args.skip_llm_fallback)

    battery = measure_during(_work)
    report["battery"] = battery

    if not args.no_report:
        os.makedirs(REPORTS_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")
        out_path = os.path.join(REPORTS_DIR, f"benchmark-{stamp}.json")
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
        print(f"Report: {out_path}")

    summary = report["summary"]
    print(f"Prompts: {summary['total_prompts']} attempted, "
          f"{summary['skipped_prompts']} skipped, "
          f"passed: {summary['passed_prompts']}  "
          f"task success: {summary['task_success_rate']}")
    for category, bucket in sorted(summary["by_category"].items()):
        print(f"  {category}: {bucket['passed']}/{bucket['total']}")
    print(f"Latency (all attempts): median {summary['median_latency_ms']} ms, "
          f"p95 {summary['p95_latency_ms']} ms, max {summary['max_latency_ms']} ms")
    print(f"Over {BUDGETS['local_skill_ms']:.0f} ms budget: "
          f"{summary['over_budget_prompts']} prompts")
    print(f"Battery: {battery}")
    if report["failures"]:
        print(f"Failures ({len(report['failures'])}):")
        for failure in report["failures"]:
            print(f"  {failure['id']} [{failure['category']}] {failure['prompt']!r}: "
                  f"{failure['detail']}")
    if args.fail_under is not None and summary["task_success_rate"] is not None \
            and summary["task_success_rate"] < args.fail_under:
        print(f"FAIL: task success {summary['task_success_rate']} < gate {args.fail_under}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
