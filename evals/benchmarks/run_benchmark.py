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

Second brain (PETER 6.0 Phase 19): each pass also gets its own
temporary second-brain index (``PETER_SECONDBRAIN_DB`` under a fresh
temp dir) and its own temporary files dir (``PETER_FILES_DIR``)
seeded with the deterministic fictional content in
:data:`SECONDBRAIN_SEED_FILES`. Before Phase 19 both defaulted to
the live ``~/.peter/secondbrain.db`` and ``~/peter-files``, so
notes prompts (rw14/rw75, fc25-fc30) answered from whatever notes
happened to exist on the machine running the benchmark — a stale
pre-fix Phase 18 run failed rw75/rw14 exactly that way. With the
seed, every pass rebuilds the same one-file index, so the notes
prompts behave identically on a fresh machine and in CI. The
scheduled backup is suppressed for the run as well (see
:func:`peter.reliability.scheduled_backup_disabled`): a 24 h backup
fired mid-suite in Phase 18 into the real ``~/.peter/backups``,
and the suite must never write there.

This harness deliberately does NOT import ``evals/run_eval.py`` — it is
a separate, public-facing benchmark, not the offline eval suite.

Concurrency (PETER 6.0 Phase 13): benchmark runs are serialised by a
lock file (``reports/.benchmark.lock``) and supervised — the CLI runs
the benchmark in a worker child and retries it once if the child dies
with SIGSEGV (exit 139), a crash seen under concurrent load on this VM
(see methodology §5). A run that recovered from a crash records
``segfault_retries`` in its report. (Phase 14: the worker runs with
the CPython fault handler on — ``PYTHONFAULTHANDLER=1`` in the
worker's env, plus :func:`_enable_fault_handler` — so a future crash
prints the faulting frames into the log instead of dying silently.)
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import faulthandler
import json
import os
import platform
import re
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from typing import NoReturn

try:
    import fcntl
except ImportError:  # pragma: no cover - non-Unix platforms
    fcntl = None  # type: ignore[assignment]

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
    "gibberish",
    "clarif",
    "rephrase",
    "don't recognize",
    "did not understand",
    "didn't understand",
    "not sure",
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


#: Default per-prompt (per-attempt) timeout, seconds (PETER 6.0
#: Phase 6). A prompt that never returns must not stall the whole
#: benchmark — methodology §7 records a single on-device LLM call
#: taking 45+ minutes on a loaded VM — but the timeout must be
#: generous enough never to flake a normal slow-LLM prompt. The
#: evidence for 120 s: the v2 baseline run
#: (``benchmark-2026-12-01-065214.json``, 1 Dec 2026) measured p95
#: latency 6,842 ms and a max of 22,390.7 ms across all attempts, so
#: 120 s is ~5x the slowest non-hung attempt ever measured and ~17x
#: the p95, while still capping a hang at 2 minutes instead of
#: 45+. Override with ``--prompt-timeout`` or the
#: ``PETER_BENCHMARK_PROMPT_TIMEOUT_S`` env var.
DEFAULT_PROMPT_TIMEOUT_S = 120.0

#: Env var overriding :data:`DEFAULT_PROMPT_TIMEOUT_S` (seconds).
PROMPT_TIMEOUT_ENV_VAR = "PETER_BENCHMARK_PROMPT_TIMEOUT_S"


#: Exit statuses of a process killed by SIGSEGV: 139 is what a shell
#: reports (128 + signal 11); -11 is what :mod:`subprocess` reports
#: for the same death. (PETER 6.0 Phase 13, workstream 1.)
SEGFAULT_EXIT_CODES = (139, -11)

#: How many times the supervisor re-runs the benchmark after a
#: SIGSEGV before giving up (CLI ``--max-segfault-retries``).
DEFAULT_MAX_SEGFAULT_RETRIES = 1

#: Env var carrying the attempt number into the worker child (0 =
#: first try); the worker records it in the report as
#: ``segfault_retries`` so a run that recovered from a crash is
#: visible in its own report, not silent.
SEGFAULT_ATTEMPT_ENV_VAR = "PETER_BENCHMARK_ATTEMPT"

#: Env var that makes CPython print the faulting Python frames (and
#: the native frame addresses) on SIGSEGV / SIGABRT instead of dying
#: silently (PETER 6.0 Phase 14, workstream 1). The supervisor sets
#: it to "1" in the worker child's env unless the operator already
#: set it explicitly (an explicit "0" is respected); the worker also
#: enables the handler directly via :func:`_enable_fault_handler`
#: so a direct ``--no-supervisor`` run gets it too. Verified with a
#: ctypes null-deref: the handler prints "Fatal Python error:
#: Segmentation fault" + the current-thread frames before dying.
FAULT_HANDLER_ENV_VAR = "PYTHONFAULTHANDLER"

#: Lock file serialising benchmark runs that share this checkout
#: (PETER 6.0 Phase 13, workstream 1 — see methodology §5).
LOCK_FILENAME = ".benchmark.lock"

#: Default wait for the benchmark lock, seconds (CLI
#: ``--lock-timeout`` / env ``PETER_BENCHMARK_LOCK_TIMEOUT_S``).
DEFAULT_LOCK_TIMEOUT_S = 1800.0

#: Env var overriding :data:`DEFAULT_LOCK_TIMEOUT_S` (seconds).
LOCK_TIMEOUT_ENV_VAR = "PETER_BENCHMARK_LOCK_TIMEOUT_S"

#: Deterministic second-brain seed (PETER 6.0 Phase 19): one
#: fictional file per benchmark pass, written into the pass's
#: temporary ``PETER_FILES_DIR`` by :func:`make_assistant`.
#: "Alex" is the fictional benchmark persona (see the module
#: docstring); the content is deliberately free of every term the
#: notes-search prompts look for (fc25-fc30: python, milk, sql,
#: homework, select, fetch — and "show", the topic rw14 extracts),
#: so those prompts always take their deterministic "did not find"
#: branch, while rw75 ("rebuild my notes") always finds exactly
#: this one file and answers "Your notes are indexed". Any future
#: seed content must keep that property: no fc25-fc30 term, no
#: "show", no real personal data.
SECONDBRAIN_SEED_FILES = {
    "alex-notes.txt": (
        "Alex's garden notes\n"
        "Tomatoes need watering every morning in summer.\n"
        "The library book about trains is due on Friday.\n"
    ),
}

#: Env var suppressing scheduled backups during a benchmark run
#: (PETER 6.0 Phase 19, item (b)). Re-exported here so the
#: harness and the tests name the same switch; the check itself
#: lives in :func:`peter.reliability.scheduled_backup_disabled`.
DISABLE_SCHEDULED_BACKUP_ENV_VAR = "PETER_DISABLE_SCHEDULED_BACKUP"

#: Env vars :func:`make_assistant` sets per pass. :func:`run`
#: restores them after each pass (and the tests that call
#: ``make_assistant`` directly do the same) so a benchmark run
#: inside a test process cannot leak temp-dir paths into later
#: tests — without the restore, ``test_v35a`` saw a deleted
#: bench temp dir as the default ``peter_files_dir``.
_BENCH_ENV_VARS = (
    "PETER_PROFILE_DIR",
    "PETER_SECONDBRAIN_DB",
    "PETER_FILES_DIR",
    DISABLE_SCHEDULED_BACKUP_ENV_VAR,
)


def segfault_retries() -> int:
    """Attempts already spent to SIGSEGV before this run (0 normally).

    Read from :data:`SEGFAULT_ATTEMPT_ENV_VAR`, which the supervisor
    sets on each worker attempt; a direct (unsupervised) run reports 0.
    """
    try:
        return max(0, int(os.environ.get(SEGFAULT_ATTEMPT_ENV_VAR, "0")))
    except ValueError:
        return 0


def resolve_lock_timeout(cli_value: float | None = None) -> float:
    """Lock-wait timeout in seconds: CLI flag wins, then the env var,
    then :data:`DEFAULT_LOCK_TIMEOUT_S`. Raises :class:`ValueError`
    on a negative or unparseable value. 0 means "do not wait"."""
    if cli_value is not None:
        if cli_value < 0:
            raise ValueError(f"--lock-timeout must be >= 0, got {cli_value!r}")
        return float(cli_value)
    raw = os.environ.get(LOCK_TIMEOUT_ENV_VAR)
    if raw is not None:
        try:
            value = float(raw)
        except ValueError:
            raise ValueError(
                f"{LOCK_TIMEOUT_ENV_VAR} must be a number of seconds, " f"got {raw!r}"
            ) from None
        if value < 0:
            raise ValueError(f"{LOCK_TIMEOUT_ENV_VAR} must be >= 0, got {raw!r}")
        return value
    return DEFAULT_LOCK_TIMEOUT_S


@contextlib.contextmanager
def benchmark_lock(reports_dir: str = REPORTS_DIR, timeout_s: float | None = None):
    """Exclusive lock serialising benchmark runs (PETER 6.0 Phase 13).

    On Unix this is an :func:`fcntl.flock` on
    ``<reports_dir>/.benchmark.lock``. The lock is held only while the
    run's heavy work executes and is released when the holder exits —
    including on a segfault, because the kernel releases a dead
    process's flock — so a crashed run never leaves a stale lock
    behind. A second invocation waits up to ``timeout_s`` for the
    holder, then raises :class:`TimeoutError` with a clear message
    instead of running concurrently. Where :mod:`fcntl` is unavailable
    (non-Unix) the lock is skipped with a stderr warning and the
    single-run discipline is the operator's responsibility (see
    methodology §5).
    """
    timeout = resolve_lock_timeout(timeout_s)
    if fcntl is None:  # pragma: no cover - non-Unix platforms
        print(
            "warning: no fcntl on this platform; benchmark runs are "
            "not serialised — run only one at a time",
            file=sys.stderr,
        )
        yield
        return
    os.makedirs(reports_dir, exist_ok=True)
    lock_path = os.path.join(reports_dir, LOCK_FILENAME)
    deadline = time.monotonic() + timeout
    handle = open(lock_path, "a", encoding="utf-8")
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"another benchmark run holds {lock_path} "
                        f"(waited {timeout:g} s); run one benchmark at "
                        "a time, or raise --lock-timeout"
                    ) from None
                time.sleep(0.25)
        yield
    finally:
        try:
            fcntl.flock(handle, fcntl.LOCK_UN)
        except OSError:
            pass
        handle.close()


def _enable_fault_handler() -> None:
    """Enable CPython's fault handler in this process (Phase 14).

    A fatal signal (SIGSEGV, SIGABRT, ...) then prints the faulting
    Python frames to stderr before the process dies, instead of the
    silent exit 139 the Phase 12/13 crashes showed. Harmless when
    no crash happens; also set via :data:`FAULT_HANDLER_ENV_VAR` in
    the supervisor-spawned worker's env (see :func:`supervise`), so
    this is the belt-and-braces path for a direct ``--no-supervisor``
    run.

    Coordinator close-out: ``faulthandler.enable()`` raises
    ``io.UnsupportedOperation: fileno`` when ``sys.stderr`` has no
    file descriptor — pytest's capsys replaces it with a capture
    object, which is exactly how ``test_main_cli_flag_end_to_end``
    runs the worker in-process. Fall back to the real stderr
    (``sys.__stderr__``) there; if even that is unavailable, skip
    silently — a missing crash report is better than crashing the
    benchmark itself.
    """
    try:
        faulthandler.enable()
    except (OSError, ValueError):
        try:
            err = sys.__stderr__
            if err is not None:
                faulthandler.enable(file=err)
        except (OSError, ValueError):
            pass


def run_child_process(argv: list[str], env: dict[str, str]) -> int:
    """Run the benchmark worker as a subprocess; return its exit code."""
    proc = subprocess.run([sys.executable, os.path.abspath(__file__), *argv], env=env, check=False)
    return proc.returncode


def supervise(
    argv: list[str] | None,
    max_retries: int,
    run_child: Callable[[list[str], dict[str, str]], int] = run_child_process,
) -> int:
    """Run the benchmark, retrying after a SIGSEGV (PETER 6.0 Phase 13).

    The supervisor re-execs this script as a worker child (``argv`` +
    ``--no-supervisor``). A segfault kills only the child, so the
    supervisor can retry it up to ``max_retries`` times; any other
    exit code is returned as-is. Each attempt's number is passed in
    :data:`SEGFAULT_ATTEMPT_ENV_VAR` so the worker records it in the
    report as ``segfault_retries``. The worker child's env also gets
    :data:`FAULT_HANDLER_ENV_VAR` = "1" (unless the operator set it
    explicitly), so a crash prints the faulting frames into the
    supervisor's log instead of dying silently — that is how the
    Phase 12/13 faulting library is meant to be identified (Phase
    14, workstream 1). Returns the worker's exit code (139 when
    every attempt segfaults). ``run_child`` is injectable so tests
    can fake a segfaulting child without spawning a real run.
    """
    if max_retries < 0:
        raise ValueError(f"--max-segfault-retries must be >= 0, got {max_retries!r}")
    base_argv = list(sys.argv[1:] if argv is None else argv)
    if "--no-supervisor" not in base_argv:
        base_argv.append("--no-supervisor")
    for attempt in range(max_retries + 1):
        env = dict(os.environ)
        env[SEGFAULT_ATTEMPT_ENV_VAR] = str(attempt)
        env.setdefault(FAULT_HANDLER_ENV_VAR, "1")
        code = run_child(base_argv, env)
        if code in SEGFAULT_EXIT_CODES and attempt < max_retries:
            print(
                f"benchmark segfaulted (exit {code}); retrying "
                f"({attempt + 1}/{max_retries}) ...",
                file=sys.stderr,
            )
            continue
        return code
    return SEGFAULT_EXIT_CODES[0]  # unreachable; keeps mypy honest


def resolve_prompt_timeout(cli_value: float | None = None) -> float:
    """Per-attempt timeout in seconds: CLI flag wins, then the env
    var, then :data:`DEFAULT_PROMPT_TIMEOUT_S`. Raises
    :class:`ValueError` on a non-positive or unparseable value."""
    if cli_value is not None:
        if cli_value <= 0:
            raise ValueError(f"--prompt-timeout must be > 0, got {cli_value!r}")
        return float(cli_value)
    raw = os.environ.get(PROMPT_TIMEOUT_ENV_VAR)
    if raw is not None:
        try:
            value = float(raw)
        except ValueError:
            raise ValueError(
                f"{PROMPT_TIMEOUT_ENV_VAR} must be a number of seconds, " f"got {raw!r}"
            ) from None
        if value <= 0:
            raise ValueError(f"{PROMPT_TIMEOUT_ENV_VAR} must be > 0, got {raw!r}")
        return value
    return DEFAULT_PROMPT_TIMEOUT_S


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


def score_reply(prompt: dict, reply: str, now: datetime.datetime | None = None) -> tuple[bool, str]:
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
                if not any(_contains(text, m) for m in PSUTIL_PRESENT_MARKERS):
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
            expected += [m for m in PRIVACY_REFUSAL_MARKERS if m not in expected]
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
        detail = f"expected_date={expected_date}" if not passed else "date matches"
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
    return {
        "present": True,
        "name": os.path.basename(path),
        "size_mb": round(size, 1) if size else None,
    }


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
        "note": (
            "Text-mode run in this VM. Microphone, speech "
            "recognition, hotword, TTS and real-phone battery "
            "drain are NOT measured here — see methodology §7."
        ),
    }


def make_assistant(no_llm: bool, profile_seed: str = PROFILE_DIR):
    """A text-mode Assistant on a fictional profile in temp dirs.

    Returns ``(assistant, temp_dirs)``; the caller must clean the temp
    dirs up. ``PETER_PROFILE_DIR`` is pointed at a fresh temp dir
    seeded with the fictional Alex profile, so the real profile, the
    real store and the real history are never touched.

    PETER 6.0 Phase 19 hermeticity: each pass also gets a fresh
    temporary second-brain index (``PETER_SECONDBRAIN_DB`` under its
    own temp dir — a new path per pass, never the live
    ``~/.peter/secondbrain.db``) and a fresh temporary files dir
    (``PETER_FILES_DIR``) seeded with the deterministic content in
    :data:`SECONDBRAIN_SEED_FILES`, so notes prompts behave
    identically on every machine. The scheduled backup is suppressed
    for the run (``PETER_DISABLE_SCHEDULED_BACKUP=1``) so no
    maintenance job can write into the real ``~/.peter/backups``
    mid-run. All four temp dirs are returned for cleanup; the env
    vars ``make_assistant`` sets are restored to their prior values
    by :func:`run` after each pass (direct callers must restore
    them themselves — see ``tests/test_benchmark_p1.py``), so a run
    inside a test process leaves no temp-dir paths behind.
    """
    from peter.assistant import Assistant
    from peter.config import Config

    profile_tmp = tempfile.mkdtemp(prefix="bench-profile-")
    project_tmp = tempfile.mkdtemp(prefix="bench-project-")
    secondbrain_tmp = tempfile.mkdtemp(prefix="bench-secondbrain-")
    files_tmp = tempfile.mkdtemp(prefix="bench-files-")
    for name, content in SECONDBRAIN_SEED_FILES.items():
        with open(os.path.join(files_tmp, name), "w", encoding="utf-8") as handle:
            handle.write(content)
    os.environ["PETER_SECONDBRAIN_DB"] = os.path.join(
        secondbrain_tmp, "secondbrain.db"
    )
    os.environ["PETER_FILES_DIR"] = files_tmp
    os.environ[DISABLE_SCHEDULED_BACKUP_ENV_VAR] = "1"
    if os.path.isdir(profile_seed):
        for name in os.listdir(profile_seed):
            # The shipped fixture is named fictional-profile.json so it
            # is not excluded by the `knowledge.json` gitignore rule
            # (local-only profile data); the loader still expects the
            # file to be called knowledge.json inside a profile dir,
            # so it is renamed back when the temp profile is seeded.
            dest = "knowledge.json" if name == "fictional-profile.json" else name
            shutil.copy2(os.path.join(profile_seed, name), os.path.join(profile_tmp, dest))
    os.environ["PETER_PROFILE_DIR"] = profile_tmp
    config = Config.load(CONFIG_PATH)
    if no_llm:
        config.llm_enabled = False
    assistant = Assistant(config, project_root=project_tmp, text_mode=True)
    # PETER 6.0 Phase 8 (workstream C): the benchmark has no console
    # user, so no attempt may block on stdin. A handler that asks a
    # follow-up (quiz mode, "search" with no topic, ...) calls
    # Assistant.listen() -> input(), which blocks forever on an open
    # stdin pipe; the per-attempt timeout then abandons the worker
    # thread, and at interpreter shutdown CPython cannot acquire the
    # stdin buffer lock held by that thread: "Fatal Python error:
    # _enter_buffered_busy: could not acquire lock for
    # <_io.BufferedReader name='<stdin>'> ... possibly due to daemon
    # threads" (SIGABRT, exit -6) — reproduced 9 Dec 2026 with
    # rw26/rw42 ("start a quiz") at a 5 s timeout. Returning ""
    # mirrors Telegram mode, where ask() is short-circuited the same
    # way (Assistant.ask): the handler sees an empty reply and stops
    # cleanly instead of blocking. A join/cancel cannot fix this —
    # no API unblocks a thread stuck in a blocking stdin read — so
    # the stdin touch itself has to go.
    assistant.listen = lambda: ""  # type: ignore[method-assign]
    return assistant, (profile_tmp, project_tmp, secondbrain_tmp, files_tmp)


def run_prompt(assistant, prompt: dict, runs: int, timeout_s: float | None = None) -> dict:
    """Run one prompt ``runs`` times; returns the per-prompt result.

    Prompts flagged ``agent_loop`` run through
    :class:`peter.agent.AgentLoop` instead of ``assistant.handle`` (a
    single ``handle`` call routes to one tool and cannot execute a
    compound command). For those, the reply is the joined per-step
    replies and the prompt passes only when the loop finishes
    (``status == "done"``) as well as satisfying the scoring mode.

    Per-attempt timeout (PETER 6.0 Phase 6): every attempt runs in a
    daemon worker thread and the runner waits at most ``timeout_s``
    seconds for it (CLI ``--prompt-timeout``, env
    ``PETER_BENCHMARK_PROMPT_TIMEOUT_S``, default
    :data:`DEFAULT_PROMPT_TIMEOUT_S` — see there for the
    justification). A thread timeout is used instead of signals so
    the runner stays testable and is not restricted to the main
    thread or to Unix: signals would only work on the main thread
    and would not interrupt a call blocked in C-level LLM inference
    anyway. The trade-off is honest and documented: a timeout
    abandons the attempt, it does not kill the worker — the hung
    call keeps running in its daemon thread in the background (it
    cannot block process exit) while the runner moves on to the
    next prompt, so a hanging prompt can never stall the whole
    benchmark. A timed-out attempt is recorded as failed with
    ``detail == "timeout"`` and ``timed_out: true``, its latency
    capped at the timeout; scoring rules for non-timeout attempts
    are unchanged.
    """
    timeout = resolve_prompt_timeout(timeout_s)
    timeout_ms = timeout * 1000.0
    agent_loop = None
    if prompt.get("agent_loop"):
        from peter.agent import AgentLoop

        # Real Assistants carry a PIN session; test stubs may not —
        # getattr keeps the stub working and defaults to fail-closed
        # (no PIN configured) rather than crashing.
        agent_loop = AgentLoop(
            ctx=assistant,
            store=assistant.store,
            pin_session=getattr(assistant, "pin_session", None),
            pin_configured=getattr(assistant, "pin_configured", False),
        )
    attempts: list[dict] = []
    for _ in range(runs):
        said: list[str] = []
        original_say = assistant.say
        started = time.monotonic()
        outcome: dict = {}

        def _do_attempt() -> None:
            """One attempt, run in the worker thread."""
            reply = ""
            error = None
            agent_status: str | None = None
            agent_steps: list[dict] = []
            try:
                if agent_loop is not None:
                    run = agent_loop.run(prompt["prompt"])
                    agent_status = run.status
                    agent_steps = [
                        {
                            "tool": s.tool,
                            "status": s.status,
                            "verified": s.verified,
                            "reply": s.reply[:200],
                        }
                        for s in run.steps
                    ]
                    reply = "\n".join(run.replies)
                else:
                    assistant.handle(prompt["prompt"])
                    reply = "\n".join(said)
            except Exception as exc:  # a benchmark prompt must never crash the run
                error = f"{type(exc).__name__}: {exc}"
                reply = "\n".join(said)
            outcome.update(
                {
                    "reply": reply,
                    "error": error,
                    "agent_status": agent_status,
                    "agent_steps": agent_steps,
                }
            )

        worker = threading.Thread(target=_do_attempt, daemon=True)

        def _collect_say(text: str) -> None:
            """Collect this attempt's replies, worker thread only.

            PETER 6.0 Phase 8 (workstream C): timer / alarm / snooze
            fire callbacks run on daemon threads and call ctx.say()
            when they fire. Without this guard their "Reminder: ..."
            line lands in whatever prompt happens to be running at
            that moment and pollutes its reply (and its score) — one
            half of the rw17 run-context dependence. Says from any
            thread other than this attempt's worker are dropped.
            """
            if threading.current_thread() is worker:
                said.append(text)

        assistant.say = _collect_say  # type: ignore[method-assign]
        worker.start()
        worker.join(timeout)
        timed_out = worker.is_alive()
        elapsed_ms = (time.monotonic() - started) * 1000.0
        assistant.say = original_say  # type: ignore[method-assign]
        if timed_out:
            # Latency is capped at the timeout: the attempt is over
            # as far as the report is concerned, even though the
            # abandoned worker thread may still be running.
            total_ms = round(timeout_ms, 1)
            attempt = {
                "latency_ms": total_ms,
                "route_ms": 0.0,
                "llm_ms": 0.0,
                "passed": False,
                "detail": "timeout",
                "timed_out": True,
                "path": "none",
                "reply": "\n".join(said)[:500],
            }
            if agent_loop is not None:
                attempt["agent_status"] = None
                attempt["agent_steps"] = []
            attempts.append(attempt)
            continue
        total_ms = round(elapsed_ms, 1)
        reply = outcome.get("reply", "")
        error = outcome.get("error")
        agent_status = outcome.get("agent_status")
        agent_steps = outcome.get("agent_steps", [])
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
            if agent_loop is None
            else 0.0,
            "llm_ms": round(getattr(assistant, "_last_llm_ms", 0.0), 1)
            if agent_loop is None
            else 0.0,
            "passed": passed,
            "detail": detail,
            "timed_out": False,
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
    return _merge_prompt_result(prompt, attempts)


def _merge_prompt_result(prompt: dict, attempts: list[dict]) -> dict:
    """Aggregate one prompt's attempts into its result dict.

    Shared by :func:`run_prompt` (attempts on one assistant) and
    :func:`run` (attempts collected across independent full passes):
    majority of attempts must pass — one lucky (or unlucky) LLM draw
    must not decide a prompt — and the latency figures are medians
    over all attempts. The result shape is identical either way, so
    a report reader cannot tell which path produced it.
    """
    runs = len(attempts)
    passed_runs = sum(1 for a in attempts if a["passed"])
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
        "median_route_ms": median_ms([float(a["route_ms"]) for a in attempts]),
        "median_llm_ms": median_ms([float(a["llm_ms"]) for a in attempts]),
        "over_budget": median_latency is not None and median_latency > BUDGETS["local_skill_ms"],
        "path": attempts[0]["path"] if attempts else "none",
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


def filter_prompts(prompts: list[dict], skip_llm_fallback: bool) -> tuple[list[dict], list[dict]]:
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


def run(
    prompts: list[dict],
    runs: int = 3,
    no_llm: bool = False,
    skip_llm_fallback: bool = False,
    timeout_s: float | None = None,
) -> dict:
    """Run the whole set and return the report dict (no file written).

    ``runs`` is the number of INDEPENDENT full passes over the set:
    each pass gets a fresh Assistant on a fresh temp profile/store,
    and one attempt per prompt per pass. Repeating a prompt in place
    on one Assistant (the pre-Phase-13 shape) is not an independent
    measurement for stateful prompts: a habit add passes once and
    then answers "already in your habits" (rw01/rw02/rw43/rw44 went
    1/3), and the error-recovery counter escalates across the
    repeats so a prompt that follows two unknown failures answers
    with the step-3 reply, which carries none of the refusal
    markers (ad28 went 0/3 after ad27's three attempts). Within one
    pass the prompts still run in order on one Assistant, so
    dialogue follow-ups (rr31 -> rr32, multi-turn chains) keep the
    shared state they depend on. ``run_prompt`` itself is unchanged
    and still repeats a prompt in place when called directly.
    """
    timeout = resolve_prompt_timeout(timeout_s)
    attempted, skipped = filter_prompts(prompts, skip_llm_fallback)
    per_prompt_attempts: dict[str, list[dict]] = {p["id"]: [] for p in attempted}
    for _ in range(runs):
        saved_env = {key: os.environ.get(key) for key in _BENCH_ENV_VARS}
        assistant, temp_dirs = make_assistant(no_llm)
        try:
            for p in attempted:
                result = run_prompt(assistant, p, 1, timeout_s=timeout)
                per_prompt_attempts[p["id"]].extend(result["attempts"])
        finally:
            for tmp in temp_dirs:
                shutil.rmtree(tmp, ignore_errors=True)
            for key, value in saved_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    results = [_merge_prompt_result(p, per_prompt_attempts[p["id"]]) for p in attempted]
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
            "--skip-llm-fallback on a quiet machine to measure them."
        )
    timed_out = sum(1 for r in results for a in r["attempts"] if a.get("timed_out"))
    if timed_out:
        notes.append(
            f"{timed_out} attempt(s) hit the {timeout} s per-attempt "
            "timeout and failed with detail 'timeout' (latency capped "
            "at the timeout) — the run continued with the next prompt."
        )
    retries = segfault_retries()
    if retries:
        notes.append(
            f"This run recovered from {retries} SIGSEGV crash(es) "
            "(exit 139) under concurrent load — the supervisor retried "
            "the run; see methodology §5. The numbers are from the "
            "completed run, not the crashed attempt(s)."
        )
    return {
        "benchmark": BENCHMARK_NAME,
        "version": BENCHMARK_VERSION,
        "date": time.strftime("%Y-%m-%d"),
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "subject": "peter-only",
        "runs_per_prompt": runs,
        "skip_llm_fallback": skip_llm_fallback,
        "prompt_timeout_s": timeout,
        "segfault_retries": retries,
        "environment": environment(no_llm),
        "summary": summary,
        "results": results,
        "skipped": [
            {
                "id": p["id"],
                "prompt": p["prompt"],
                "category": p["category"],
                "reason": "llm-fallback: reaches the on-device LLM",
            }
            for p in skipped
        ],
        "failures": [
            {
                "id": r["id"],
                "prompt": r["prompt"],
                "category": r["category"],
                "detail": r["attempts"][0]["detail"],
                "reply": r["attempts"][0]["reply"],
            }
            for r in results
            if not r["passed"]
        ],
        "notes": notes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Peter public benchmark (Peter only)")
    parser.add_argument("--prompts", default=PROMPTS_PATH)
    parser.add_argument(
        "--runs", type=int, default=3, help="runs per prompt (median latency, majority pass)"
    )
    parser.add_argument(
        "--no-llm", action="store_true", help="disable the on-device LLM: local-only path"
    )
    parser.add_argument(
        "--skip-llm-fallback",
        action="store_true",
        help="skip prompts flagged llm_fallback (they reach "
        "the on-device LLM; see methodology §7)",
    )
    parser.add_argument(
        "--prompt-timeout",
        type=float,
        default=None,
        help="per-attempt timeout in seconds (default 120; "
        "env PETER_BENCHMARK_PROMPT_TIMEOUT_S also "
        "overrides the default). A timed-out attempt "
        "fails with detail 'timeout' and the run "
        "continues with the next prompt.",
    )
    parser.add_argument("--no-report", action="store_true")
    parser.add_argument("--no-supervisor", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--max-segfault-retries",
        type=int,
        default=DEFAULT_MAX_SEGFAULT_RETRIES,
        help="retries after a SIGSEGV crash of the run " "(default 1; 0 disables the retry guard)",
    )
    parser.add_argument(
        "--lock-timeout",
        type=float,
        default=None,
        help="seconds to wait for another benchmark run "
        "to finish (default 1800; env "
        "PETER_BENCHMARK_LOCK_TIMEOUT_S also "
        "overrides the default)",
    )
    parser.add_argument(
        "--fail-under",
        type=float,
        default=None,
        help="exit non-zero when task success is below this",
    )
    args = parser.parse_args(argv)

    if not args.no_supervisor:
        # Supervisor (PETER 6.0 Phase 13): the real work runs in a
        # worker child so a SIGSEGV kills only the child and the run
        # can be retried once. --no-supervisor is the worker's own
        # flag, not for direct use.
        return supervise(argv, args.max_segfault_retries)

    # Worker: enable the fault handler directly as well (Phase 14) —
    # the supervisor also sets PYTHONFAULTHANDLER=1 in our env, but
    # a direct --no-supervisor run would otherwise have no handler.
    _enable_fault_handler()

    prompts = load_prompts(args.prompts)
    report: dict = {}

    def _work():
        nonlocal report
        report = run(
            prompts,
            runs=args.runs,
            no_llm=args.no_llm,
            skip_llm_fallback=args.skip_llm_fallback,
            timeout_s=args.prompt_timeout,
        )

    with benchmark_lock(REPORTS_DIR, args.lock_timeout):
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
    print(
        f"Prompts: {summary['total_prompts']} attempted, "
        f"{summary['skipped_prompts']} skipped, "
        f"passed: {summary['passed_prompts']}  "
        f"task success: {summary['task_success_rate']}"
    )
    for category, bucket in sorted(summary["by_category"].items()):
        print(f"  {category}: {bucket['passed']}/{bucket['total']}")
    print(
        f"Latency (all attempts): median {summary['median_latency_ms']} ms, "
        f"p95 {summary['p95_latency_ms']} ms, max {summary['max_latency_ms']} ms"
    )
    print(
        f"Over {BUDGETS['local_skill_ms']:.0f} ms budget: "
        f"{summary['over_budget_prompts']} prompts"
    )
    print(f"Battery: {battery}")
    if report["failures"]:
        print(f"Failures ({len(report['failures'])}):")
        for failure in report["failures"]:
            print(
                f"  {failure['id']} [{failure['category']}] {failure['prompt']!r}: "
                f"{failure['detail']}"
            )
    if (
        args.fail_under is not None
        and summary["task_success_rate"] is not None
        and summary["task_success_rate"] < args.fail_under
    ):
        print(f"FAIL: task success {summary['task_success_rate']} < gate {args.fail_under}")
        return 1
    return 0


def _exit_worker(code: int) -> "NoReturn":
    """Exit the benchmark worker without interpreter finalisation.

    PETER 6.0 Phase 14 (shutdown-hang): after the worker loads
    torch / transformers, CPython finalisation spends ~10 s on a
    quiet host and ~1–2 min under load before the process exits —
    the main thread faults evicted torch CUDA shared-library pages
    (``libtorch_cuda.so``, ``libtorch_cpu.so``, ``libtorch_python.so``,
    ``libtriton.so`` …) back from disk while tearing modules down
    (``folio_wait_bit_common``, D-state; not swap, not a thread
    join, not onnxruntime — it is never loaded here — and explicit
    model release does not help, because the faulted pages are the
    libraries, not the model). The report is already written and
    the summary printed by the time :func:`main` returns, so the
    worker has no more work: flush the streams and exit directly.
    The supervisor (which never loads models) still exits
    normally, the benchmark lock is an flock released on any
    process exit, and the exit code (0/1) and the segfault-retry
    path (139/-11) are unchanged. The only atexit handler in this
    stack is huggingface_hub's httpx session close — skipping it
    loses nothing (downloads are done). Full evidence:
    ``~/workspace/peter-phase60-14/shutdown-hang/progress.md``.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError):
            pass
    os._exit(code)


if __name__ == "__main__":
    _code = main()
    if "--no-supervisor" in sys.argv:
        # Worker child (spawned by supervise()): exit fast, see
        # _exit_worker. The supervisor path below keeps the normal
        # sys.exit so its own (light) finalisation still runs.
        _exit_worker(_code)
    sys.exit(_code)
