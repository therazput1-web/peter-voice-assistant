"""PETER 4.1 P6 item 142 — performance/memory profiling baseline.

The profiler (``scripts/profile_agent_loop.py``) already existed;
what was missing was a recorded run and any test pinning that the
run works. These tests pin the *mechanics* — the profiler runs,
reports all eight commands, and the baseline report in
``evals/reports/profile-2026-12-01.json`` is well-formed — and
deliberately assert NO performance thresholds: this is the first
recorded baseline, so a threshold set from one run would be
invented. Threshold candidates live in the report's
``regression_definition`` as discussion items only.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

from scripts.profile_agent_loop import COMMANDS

REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT = REPO_ROOT / "evals" / "reports" / "profile-2026-12-01.json"


def _run_profiler(runs: int = 1) -> str:
    proc = subprocess.run(
        [sys.executable,
         str(REPO_ROOT / "scripts" / "profile_agent_loop.py"),
         "--runs", str(runs)],
        capture_output=True, text=True, timeout=180,
        cwd=str(REPO_ROOT))
    assert proc.returncode == 0, proc.stderr[-2000:]
    return proc.stdout


def test_profiler_runs_and_reports_all_commands() -> None:
    stdout = _run_profiler(runs=1)
    match = re.search(
        r"Per-command ms: mean ([\d.]+), median ([\d.]+), max ([\d.]+)",
        stdout)
    assert match, "profiler must print the per-command summary line"
    mean, median, maximum = (float(g) for g in match.groups())
    assert mean > 0 and median > 0 and maximum >= median
    for command in COMMANDS:
        assert command in stdout, f"missing per-command line: {command}"


def test_baseline_report_is_well_formed() -> None:
    assert REPORT.is_file(), "baseline report missing — run the profiler"
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    assert report["tool"] == "scripts/profile_agent_loop.py"
    assert report["date"] == "2026-12-01"
    workload = report["workload"]
    assert workload["commands"] == COMMANDS
    assert workload["runs"] == 5
    assert workload["total_commands"] == 40
    per_command = report["per_command_ms"]
    assert per_command["mean"] > 0
    assert per_command["median"] > 0
    assert per_command["max"] >= per_command["median"]
    assert len(per_command["first_run"]) == 8
    assert report["memory"]["peak_rss_mib"] > 0
    top = report["cprofile"]["top_cumulative"]
    assert top, "cProfile top functions must be recorded"
    assert all(entry["cumtime_s"] >= 0 for entry in top)
    assert any("append_history" in entry["function"] for entry in top), (
        "history persistence was the hottest real work in the baseline")
    assert report["findings"], "baseline must record what was found"
    assert "No thresholds are asserted yet" in report[
        "regression_definition"]["note"]


def test_baseline_report_numbers_match_a_fresh_run() -> None:
    """The recorded baseline is reproducible in shape, not in value.

    A fresh 1-run profile must report the same eight commands with
    the same summary shape. Values are NOT compared: timings vary
    with VM load (the recorded 5-run mean was 7.3 ms; a loaded
    machine measures more). Comparing values would turn a noisy
    machine into a failing test.
    """
    stdout = _run_profiler(runs=1)
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    assert report["workload"]["commands"] == COMMANDS
    assert "Per-command ms:" in stdout
