#!/usr/bin/env python3
"""Profile the agent-loop hot path (Phase 8, 3I.74).

Runs a fixed set of text-mode commands through the real Assistant
(local skills only — no model, no network) under ``cProfile`` and
prints the hottest functions plus end-to-end timings, before/after
comparable. Only a MEASURED regression gets fixed: if the profile
shows no hot spot above its budget, the report says so and nothing
is changed for the sake of it.

Usage:
    python scripts/profile_agent_loop.py [--runs N] [--out FILE]

The report is printed to stdout; ``--out`` also writes the
cProfile stats file (``pstats``-readable).
"""

from __future__ import annotations

import argparse
import cProfile
import io
import os
import pstats
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

#: Fixed, side-effect-free commands (local skills only).
COMMANDS = [
    "what is the time",
    "what is 12 plus 30",
    "convert 5 km to miles",
    "tell me a joke",
    "what is the date today",
    "hello",
    "remember that Alex likes tea",
    "what do you remember about tea",
]


def build_assistant():
    """Text-mode Assistant on a throwaway profile (never the real one)."""
    from peter.assistant import Assistant
    from peter.config import Config

    profile_tmp = tempfile.mkdtemp(prefix="profile-agent-loop-")
    project_tmp = tempfile.mkdtemp(prefix="profile-agent-loop-")
    os.environ["PETER_PROFILE_DIR"] = profile_tmp
    os.environ["PETER_TRACE_FILE"] = ""
    config = Config.load(os.path.join(ROOT, "config.example.json"))
    config.llm_enabled = False
    assistant = Assistant(config, project_tmp, text_mode=True)
    said: list[str] = []
    assistant.say = said.append
    return assistant, said


def run_once(assistant, said, commands):
    """One pass over the commands; returns per-command ms."""
    timings = []
    for command in commands:
        said.clear()
        started = time.monotonic()
        assistant.handle(command)
        timings.append(round((time.monotonic() - started) * 1000, 1))
    return timings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", default=None,
                        help="also write cProfile stats to FILE")
    args = parser.parse_args(argv)

    assistant, said = build_assistant()
    # Warm-up (imports, first-use caches) so the profile measures the
    # steady state, not first import.
    run_once(assistant, said, COMMANDS[:2])

    profiler = cProfile.Profile()
    profiler.enable()
    all_timings = []
    for _ in range(args.runs):
        all_timings.append(run_once(assistant, said, COMMANDS))
    profiler.disable()

    flat = [t for run in all_timings for t in run]
    print(f"Commands: {len(COMMANDS)} x {args.runs} runs "
          f"(local skills, no model, no network)")
    print(f"Per-command ms: mean {sum(flat) / len(flat):.1f}, "
          f"median {sorted(flat)[len(flat) // 2]:.1f}, "
          f"max {max(flat):.1f}")
    for command, timing in zip(COMMANDS, all_timings[0]):
        print(f"  {timing:7.1f} ms  {command}")
    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream)
    stats.sort_stats("cumulative")
    stats.print_stats(15)
    print(stream.getvalue())
    if args.out:
        profiler.dump_stats(args.out)
        print(f"Stats written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
