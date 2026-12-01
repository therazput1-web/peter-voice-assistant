#!/usr/bin/env python3
"""Long-duration soak harness (PETER 4.1, phase P1, tracker items 34/35).

Runs the assistant in text mode in a loop for a configurable
duration — 24–72 hours by design (``--duration`` is just a number;
there is no artificial cap below 72 h) — sampling process RSS
memory, CPU percent, crash count, turn latency, and battery where
available, and writing a JSONL samples file plus a summary JSON
report.

    python scripts/soak.py --duration 86400 --interval 60 \
        --output evals/reports/soak-2026-12-01.json

* The assistant runs in-process with a fictional "Alex" profile in
  a temporary profile directory — never the real ``~/.peter`` and
  never real user data. ``PETER_PROFILE_DIR``, ``PETER_DB_PATH``
  and ``PETER_FILES_DIR`` all point inside the temp dir, and two
  paths that ignore the profile dir are redirected too:
  ``PETER_TRACE_FILE=""`` disables the trace log (its default is
  ``~/.peter/traces.jsonl``) and ``PETER_SECONDBRAIN_DB`` points
  the second-brain index into the temp dir (its default is
  ``~/.peter/secondbrain.db``). Verified by the smoke run: the real
  ``~/.peter`` gains no new writes from a soak.
* ``psutil`` is used when available but is NEVER a hard dependency:
  without it, RSS falls back to ``/proc/self/status`` (Linux) and
  CPU percent falls back to ``resource.getrusage`` deltas. A
  machine with no psutil still produces a full report.
* Battery is reported honestly: ``evals/battery.py`` returns None
  on a machine with no sensor (this VM, a desktop), and the report
  says ``available: false`` — a missing sensor is not zero drain.
  On a real phone the Termux sensor is used instead.
* A turn that raises is NOT fatal to the soak: the exception is
  recorded with :func:`peter.reliability.record_crash` into the
  soak's own crash log, counted as a crash, and the loop carries
  on. That is the point of a soak — crashes are data.
* Stops cleanly on SIGINT/SIGTERM or ``--max-turns``; the summary
  is still written on a clean stop.

The smoke run (``--label SMOKE``) is the same code with a short
duration; its report says so explicitly and must never be read as
a 24–72 h run. A real 24–72 h run needs a device and is still open.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import resource
import signal
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from peter.reliability import read_crashes, record_crash  # noqa: E402

#: One day / three days in seconds. 72 h is the top of the designed
#: range, but duration is just a number — there is no cap at all.
DAY_S = 86400
MAX_DESIGNED_S = 72 * 3600

#: Default soak queries: local-only tools (time, date, calculator,
#: joke) so a soak never needs the network or an on-device model.
DEFAULT_QUERIES = [
    "what is the time",
    "what is the date today",
    "what is 12 plus 7",
    "tell me a joke",
    "hello",
    "what is 45 minus 19",
    "who are you",
    "what is 8 times 6",
]

#: Fictional soak profile — never a real user.
SOAK_USER_NAME = "Alex"

#: Soak config written into the temp profile dir: no Gemini, no
#: on-device LLM, no update check — the soak stays local and
#: deterministic.
SOAK_CONFIG = {
    "user_name": SOAK_USER_NAME,
    "assistant_name": "Peter",
    "language": "en-IN",
    "gemini_enabled": False,
    "llm_enabled": False,
    "offline": False,
    "update_check_on_startup": False,
    "battery_saver": False,
}


# --- process sampling (psutil optional) --------------------------------


def _psutil_process():
    """A psutil Process, or None when psutil is not installed."""
    try:
        import psutil

        return psutil.Process()
    except Exception:
        return None


def _proc_rss_mb() -> float | None:
    """RSS in MiB from /proc/self/status (Linux fallback)."""
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    kb = float(line.split()[1])
                    return round(kb / 1024.0, 2)
    except (OSError, ValueError, IndexError):
        pass
    return None


class ProcessSampler:
    """RSS + CPU percent for this process.

    psutil when available; otherwise /proc RSS + getrusage CPU
    deltas. ``cpu_percent`` is None until a second sample exists
    (a delta needs a previous reading), which is honest — the
    first sample has no interval to measure over.
    """

    def __init__(self, clock: callable = time.monotonic):
        self._clock = clock
        self._psutil = _psutil_process()
        if self._psutil is not None:
            # Prime psutil's non-blocking cpu_percent: the first
            # call always returns 0.0, so it is discarded.
            try:
                self._psutil.cpu_percent(interval=None)
            except Exception:
                self._psutil = None
        self._prev_cpu_s: float | None = None
        self._prev_wall: float | None = None

    def sample(self) -> dict:
        """``{"rss_mb": float | None, "cpu_percent": float | None}``."""
        rss: float | None = None
        cpu: float | None = None
        if self._psutil is not None:
            try:
                rss = round(self._psutil.memory_info().rss / (1024 * 1024), 2)
            except Exception:
                rss = None
            try:
                cpu = round(float(self._psutil.cpu_percent(interval=None)), 2)
            except Exception:
                cpu = None
        if rss is None:
            rss = _proc_rss_mb()
        if cpu is None:
            cpu = self._rusage_cpu_percent()
        return {"rss_mb": rss, "cpu_percent": cpu}

    def _rusage_cpu_percent(self) -> float | None:
        """CPU % since the previous call, via getrusage deltas."""
        try:
            usage = resource.getrusage(resource.RUSAGE_SELF)
            cpu_s = usage.ru_utime + usage.ru_stime
        except (OSError, ValueError):
            return None
        now = self._clock()
        prev_cpu, prev_wall = self._prev_cpu_s, self._prev_wall
        self._prev_cpu_s, self._prev_wall = cpu_s, now
        if prev_cpu is None or prev_wall is None:
            return None
        wall = now - prev_wall
        if wall <= 0:
            return None
        return round(max(0.0, cpu_s - prev_cpu) / wall * 100.0, 2)


def read_battery() -> float | None:
    """Battery %, or None when no sensor is available (honest)."""
    try:
        from evals.battery import read_battery_percent

        return read_battery_percent()
    except Exception:
        return None


# --- summary math ------------------------------------------------------


def _values(samples: list[dict], key: str) -> list[float]:
    return [float(s[key]) for s in samples
            if s.get(key) is not None]


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _peak(values: list[float]) -> float | None:
    if not values:
        return None
    return round(max(values), 2)


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(pct / 100.0 * len(ordered)) - 1))
    return round(ordered[index], 2)


def summarize(samples: list[dict]) -> dict:
    """Peak/mean RSS + CPU and latency percentiles over ``samples``."""
    rss = _values(samples, "rss_mb")
    cpu = _values(samples, "cpu_percent")
    latency = _values(samples, "turn_latency_ms")
    return {
        "samples": len(samples),
        "rss_mb": {"peak": _peak(rss), "mean": _mean(rss)},
        "cpu_percent": {"peak": _peak(cpu), "mean": _mean(cpu)},
        "turn_latency_ms": {
            "mean": _mean(latency),
            "p95": _percentile(latency, 95),
            "peak": _peak(latency),
        },
    }


# --- soak profile (fictional "Alex", temp dir only) --------------------


def setup_soak_profile(profile_dir: str) -> str:
    """Create the fictional Alex profile dir and point the env at it.

    Returns the profile dir. Sets ``PETER_PROFILE_DIR``,
    ``PETER_DB_PATH`` and ``PETER_FILES_DIR`` so nothing in the run
    touches the real ``~/.peter`` or ``~/peter-files`` — plus the
    two paths that ignore the profile dir: ``PETER_TRACE_FILE=""``
    disables the trace log (default ``~/.peter/traces.jsonl``) and
    ``PETER_SECONDBRAIN_DB`` moves the second-brain index into the
    temp dir (default ``~/.peter/secondbrain.db``).
    """
    os.makedirs(profile_dir, exist_ok=True)
    config_path = os.path.join(profile_dir, "config.json")
    with open(config_path, "w", encoding="utf-8") as handle:
        json.dump(SOAK_CONFIG, handle, indent=2)
    os.environ["PETER_PROFILE_DIR"] = profile_dir
    os.environ["PETER_DB_PATH"] = os.path.join(profile_dir, "peter.db")
    os.environ["PETER_FILES_DIR"] = os.path.join(profile_dir, "peter-files")
    os.environ["PETER_TRACE_FILE"] = ""
    os.environ["PETER_SECONDBRAIN_DB"] = os.path.join(
        profile_dir, "secondbrain.db")
    os.environ["PETER_DASHBOARD_TOKEN_FILE"] = os.path.join(
        profile_dir, "dashboard_token")
    return profile_dir


def build_assistant(profile_dir: str):
    """A text-mode Assistant on the fictional Alex profile.

    Replies are captured, not printed: a 24–72 h run must not
    flood stdout with every reply.
    """
    from peter.assistant import Assistant
    from peter.config import Config

    config = Config.load(None, project_root=ROOT)
    assistant = Assistant(config, ROOT, text_mode=True)
    replies: list[str] = []
    assistant.say = replies.append  # type: ignore[method-assign]
    assistant._soak_replies = replies  # type: ignore[attr-defined]
    return assistant


def make_turn_fn(assistant, queries: list[str]):
    """Cycle ``queries`` through ``assistant.handle``; one per call."""
    from peter import skills

    state = {"index": 0}

    def run_turn() -> str:
        query = queries[state["index"] % len(queries)]
        state["index"] += 1
        try:
            assistant.handle(query)
        except skills.StopAssistant:
            # A "stop" reply ends the assistant, not the soak — but
            # our query list has no stop query; treat it as a clean
            # stop request rather than a crash.
            raise _CleanStop(query)
        return query

    return run_turn


class _CleanStop(Exception):
    """The assistant asked to stop (e.g. a stop query) — not a crash."""


# --- core loop ---------------------------------------------------------


class SoakConfig:
    """Validated soak parameters (see :func:`parse_args`)."""

    def __init__(self, duration_s: float, interval_s: float,
                 output_path: str, samples_path: str | None = None,
                 max_turns: int = 0, label: str = "SOAK",
                 queries: list[str] | None = None,
                 profile_dir: str | None = None):
        if duration_s <= 0:
            raise ValueError("duration must be positive")
        if interval_s <= 0:
            raise ValueError("interval must be positive")
        if max_turns < 0:
            raise ValueError("max_turns must be >= 0 (0 = unlimited)")
        self.duration_s = float(duration_s)
        self.interval_s = float(interval_s)
        self.output_path = output_path
        self.samples_path = samples_path or _default_samples_path(output_path)
        self.max_turns = int(max_turns)
        self.label = label
        self.queries = list(queries) if queries else list(DEFAULT_QUERIES)
        self.profile_dir = profile_dir


def _default_samples_path(output_path: str) -> str:
    stem, _ext = os.path.splitext(output_path)
    return stem + ".samples.jsonl"


def parse_args(argv: list[str] | None = None) -> SoakConfig:
    """CLI parsing. Duration is just a number — no cap below 72 h."""
    parser = argparse.ArgumentParser(
        description="Long-duration soak harness for the Peter assistant.")
    parser.add_argument("--duration", type=float, default=3600,
                        help="Soak duration in seconds (default 3600). "
                             "24h = 86400, 72h = 259200; no upper cap.")
    parser.add_argument("--interval", type=float, default=60,
                        help="Seconds between samples (default 60).")
    parser.add_argument("--output", default="evals/reports/soak.json",
                        help="Summary JSON report path.")
    parser.add_argument("--samples", default=None,
                        help="JSONL samples path (default: <output>.samples.jsonl).")
    parser.add_argument("--max-turns", type=int, default=0,
                        help="Stop after this many turns (0 = unlimited).")
    parser.add_argument("--label", default="SOAK",
                        help="Run label written into the report "
                             "('SOAK' or 'SMOKE').")
    parser.add_argument("--queries-file", default=None,
                        help="File with one soak query per line "
                             "(default: built-in local-only queries).")
    parser.add_argument("--profile-dir", default=None,
                        help="Profile dir to use (default: a fresh temp dir).")
    args = parser.parse_args(argv)
    queries = None
    if args.queries_file:
        with open(args.queries_file, encoding="utf-8") as handle:
            queries = [line.strip() for line in handle if line.strip()]
        if not queries:
            parser.error("--queries-file has no queries")
    return SoakConfig(duration_s=args.duration, interval_s=args.interval,
                      output_path=args.output, samples_path=args.samples,
                      max_turns=args.max_turns, label=args.label,
                      queries=queries, profile_dir=args.profile_dir)


def _interruptible_sleep(seconds: float, stop_event: threading.Event,
                         sleep: callable = time.sleep) -> None:
    """Sleep in <=1 s slices so a stop request lands promptly."""
    remaining = seconds
    while remaining > 0 and not stop_event.is_set():
        step = min(remaining, 1.0)
        sleep(step)
        remaining -= step


def run_soak(cfg: SoakConfig, *, turn_fn=None, sampler=None,
             clock: callable = time.monotonic,
             sleep: callable = time.sleep,
             battery_fn=read_battery,
             stop_event: threading.Event | None = None,
             crash_log: str | None = None,
             now_iso: callable = lambda: time.strftime("%Y-%m-%dT%H:%M:%S")) -> dict:
    """Run the soak loop; write samples JSONL + summary JSON.

    ``turn_fn`` runs one assistant turn and returns the query string
    (a real assistant turn when None is supplied by the caller via
    ``make_turn_fn``; tests inject a fake). Returns the summary dict.
    """
    stop_event = stop_event or threading.Event()
    sampler = sampler or ProcessSampler(clock=clock)
    if crash_log is None:
        crash_log = os.path.join(tempfile.gettempdir(),
                                 "peter-soak-crashes.jsonl")
    started_iso = now_iso()
    started = clock()
    deadline = started + cfg.duration_s
    battery_before = battery_fn()

    samples: list[dict] = []
    turns_run = 0
    turns_failed = 0
    stop_reason = "duration"

    samples_dir = os.path.dirname(os.path.abspath(cfg.samples_path))
    os.makedirs(samples_dir, exist_ok=True)
    with open(cfg.samples_path, "w", encoding="utf-8") as samples_file:
        while not stop_event.is_set():
            if cfg.max_turns and turns_run >= cfg.max_turns:
                stop_reason = "max-turns"
                break
            if clock() >= deadline:
                break
            turn_started = clock()
            query = None
            try:
                query = turn_fn() if turn_fn is not None else None
            except _CleanStop as exc:
                stop_reason = f"assistant-stop ({exc})"
                break
            except Exception as exc:  # a failed turn is data, not fatal
                turns_failed += 1
                record_crash(crash_log, ["soak-turn", str(query or "")],
                             -1, turns_run, error=f"{type(exc).__name__}: {exc}")
            latency_ms = round((clock() - turn_started) * 1000, 1)
            turns_run += 1
            sample = sampler.sample()
            sample.update({
                "ts": now_iso(),
                "elapsed_s": round(clock() - started, 1),
                "turn": turns_run,
                "query": query,
                "turn_latency_ms": latency_ms,
                "crashes": len(read_crashes(crash_log)),
                "battery_percent": battery_fn(),
            })
            samples.append(sample)
            samples_file.write(json.dumps(sample, ensure_ascii=False) + "\n")
            samples_file.flush()
            _interruptible_sleep(cfg.interval_s, stop_event, sleep=sleep)
            if stop_event.is_set():
                stop_reason = "signal"

    ended = clock()
    battery_after = battery_fn()
    stats = summarize(samples)
    summary = {
        "kind": "peter-soak",
        "label": cfg.label,
        "profile": f"{SOAK_USER_NAME} (fictional soak profile)",
        "started": started_iso,
        "ended": now_iso(),
        "duration_requested_s": cfg.duration_s,
        "duration_actual_s": round(ended - started, 1),
        "is_long_duration_run": cfg.duration_s >= DAY_S,
        "turns_run": turns_run,
        "turns_failed": turns_failed,
        "crashes": len(read_crashes(crash_log)),
        "crash_log": crash_log,
        "stop_reason": stop_reason,
        "interval_s": cfg.interval_s,
        "samples_file": cfg.samples_path,
        "samples": stats,
        "battery": {
            "available": battery_before is not None or battery_after is not None,
            "before_percent": battery_before,
            "after_percent": battery_after,
            "drain_percent": (
                round(battery_before - battery_after, 2)
                if battery_before is not None and battery_after is not None
                else None),
            "note": ("no battery sensor on this machine"
                     if battery_before is None and battery_after is None
                     else "measured around the soak"),
        },
    }
    if cfg.label.upper() == "SMOKE":
        summary["note"] = (
            "SMOKE run only — a short harness check, explicitly NOT a "
            "24-72h run. A real 24-72h run needs a device and is still open.")
    out_dir = os.path.dirname(os.path.abspath(cfg.output_path))
    os.makedirs(out_dir, exist_ok=True)
    with open(cfg.output_path, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    return summary


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: build the Alex profile, run, report."""
    cfg = parse_args(argv)
    stop_event = threading.Event()

    def _request_stop(signum, _frame):
        print(f"\nsoak: signal {signum} — stopping cleanly…", flush=True)
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _request_stop)
        except (ValueError, OSError):
            pass  # not on the main thread (tests) — stop_event still works

    profile_dir = cfg.profile_dir or tempfile.mkdtemp(prefix="peter-soak-")
    setup_soak_profile(profile_dir)
    crash_log = os.path.join(profile_dir, "crashes.jsonl")
    try:
        assistant = build_assistant(profile_dir)
    except Exception as exc:
        print(f"soak: could not build the assistant: {exc}", file=sys.stderr)
        return 1
    turn_fn = make_turn_fn(assistant, cfg.queries)
    print(f"soak: {cfg.label} run, {cfg.duration_s:g}s, interval "
          f"{cfg.interval_s:g}s, profile {SOAK_USER_NAME} (fictional) "
          f"in {profile_dir}", flush=True)
    summary = run_soak(cfg, turn_fn=turn_fn, stop_event=stop_event,
                       crash_log=crash_log)
    print(f"soak: done — {summary['turns_run']} turns, "
          f"{summary['crashes']} crashes, peak RSS "
          f"{summary['samples']['rss_mb']['peak']} MiB, "
          f"report: {cfg.output_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
