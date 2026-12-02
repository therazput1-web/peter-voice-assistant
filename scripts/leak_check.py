#!/usr/bin/env python3
"""Leak-check runner (PETER 5.0 Section 10, item 10.29).

Runs a real Peter workload repeatedly under the tracemalloc
harness in :mod:`peter.leak_detection` and prints a JSON verdict:

    python scripts/leak_check.py [--iterations 200] [--threshold 1024]

Workloads (``--workload``):

* ``store`` (default) — the real database round-trip Peter does
  on every turn: open the store in a temp dir, write + read a
  meta key, add + list a reminder, close. Exercises
  ``peter.store.PeterStore``, the SQLite connection lifecycle
  and the reminder tables.
* ``router`` — the real provider-routing path with a fake local
  provider that answers instantly: ``ProviderRouter.ask`` through
  retry + circuit breaker, plus a ``RateLimitTracker`` record /
  status cycle. Exercises ``peter.providers`` and
  ``peter.reliability.RateLimitTracker``.
* ``minimal`` — a no-op workload, for calibrating the harness
  itself (its slope must be ~0 B/iter).

Exit code 0 when no leak is found, 1 when the slope exceeds the
threshold, 2 on a usage error. The workload never touches the
network, the real profile dir, or the live database — everything
runs in a temporary directory that is removed afterwards.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from peter.leak_detection import (DEFAULT_THRESHOLD_BYTES_PER_ITER,  # noqa: E402
                                  detect_leaks)


def make_store_workload(tmpdir: str):
    """Repeated real store round-trips in ``tmpdir``."""
    from peter.store import PeterStore

    db_path = os.path.join(tmpdir, "leak-check.db")
    state = {"n": 0}

    def workload() -> None:
        state["n"] += 1
        store = PeterStore(db_path)
        try:
            store.meta_set("leak_check_last", str(state["n"]))
            assert store.meta_get("leak_check_last") == str(state["n"])
            store.add_reminder("leak check", "2030-01-01 00:00:00")
            store.list_reminders(active_only=False)
        finally:
            store.close()

    return workload


def make_router_workload():
    """Repeated real provider-router turns with a fake provider."""
    from peter.providers import ProviderRouter
    from peter.reliability import RateLimitTracker

    class _InstantLocal:
        name = "local"

        def ask(self, prompt: str) -> str:
            return f"local answer to {prompt}"

    router = ProviderRouter(_InstantLocal(), sleep=lambda _s: None)
    tracker = RateLimitTracker()
    state = {"n": 0}

    def workload() -> None:
        state["n"] += 1
        answer = router.ask("what is the time")
        assert answer.startswith("local answer")
        tracker.record_429("gemini", retry_after=1)
        tracker.status()
        tracker.record_success("gemini")

    return workload


WORKLOADS = ("store", "router", "minimal")


def build_workload(name: str, tmpdir: str):
    """A workload callable for ``name`` (``ValueError`` if unknown)."""
    if name == "store":
        return make_store_workload(tmpdir)
    if name == "router":
        return make_router_workload()
    if name == "minimal":
        return lambda: None
    raise ValueError(f"unknown workload {name!r} (expected one of {WORKLOADS})")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: run the harness, print JSON, exit on verdict."""
    parser = argparse.ArgumentParser(
        description="Leak-check a real Peter workload under tracemalloc.")
    parser.add_argument("--workload", default="store", choices=WORKLOADS)
    parser.add_argument("--iterations", type=int, default=200)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--threshold", type=float,
                        default=DEFAULT_THRESHOLD_BYTES_PER_ITER,
                        help="Fail when growth exceeds this many "
                             "bytes/iteration (default 1024).")
    args = parser.parse_args(argv)
    if args.iterations <= 0 or args.warmup < 0 or args.threshold < 0:
        parser.error("iterations must be > 0, warmup >= 0, threshold >= 0")
    with tempfile.TemporaryDirectory(prefix="peter-leak-check-") as tmpdir:
        try:
            workload = build_workload(args.workload, tmpdir)
        except ValueError as exc:
            parser.error(str(exc))
        report = detect_leaks(
            workload, iterations=args.iterations, warmup=args.warmup,
            threshold_bytes_per_iter=args.threshold)
    report["workload"] = args.workload
    report["kind"] = "peter-leak-check"
    print(json.dumps(report, indent=2))
    return 1 if report["leaked"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
