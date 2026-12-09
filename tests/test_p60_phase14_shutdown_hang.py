"""Benchmark worker fast-exit tests (PETER 6.0 Phase 14, workstream 3).

After the worker loads torch / transformers, CPython finalisation
spends ~10 s on a quiet host and ~1–2 min under load before the
process exits — the main thread faults evicted torch CUDA
shared-library pages back from disk while tearing modules down
(see ``~/workspace/peter-phase60-14/shutdown-hang/progress.md`` for
the wchan / major-fault / smaps evidence). The report is already
written by the time ``main()`` returns, so the worker now flushes
its streams and exits directly via ``os._exit`` (``_exit_worker``),
skipping finalisation. The supervisor still exits normally.

What these tests cover (all subprocess-level — ``os._exit`` cannot
be exercised in-process without killing the test runner):
- ``_exit_worker`` preserves the exit code and flushes buffered
  stdout (without the flush, piped output would be lost), and
  still exits when a stream flush raises.
- The real worker CLI (``--no-supervisor`` on the 3-prompt tiny
  set) exits 0 with its summary printed — i.e. the fast-exit path
  does not break the worker outcome. This is a path test, not a
  hang test: the tiny prompts are deterministic and load no model,
  so they never hang; the hang itself is verified by a full
  benchmark run (report mtime -> worker exit), recorded in the
  workstream progress file. No live model calls, no network.
"""

import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(ROOT, "evals", "benchmarks", "run_benchmark.py")

#: Three deterministic prompts (time/date) for the CLI smoke run —
#: the same shape as the Phase 13 tiny set, written to a tmp file
#: so this test is self-contained (no dependency on a workstream
#: directory outside the repo).
TINY_PROMPTS = [
    {"category": "time_date", "id": "b01", "mode": "time", "prompt": "what is the time"},
    {"category": "time_date", "id": "b02", "mode": "date", "prompt": "what is the date today"},
    {"category": "time_date", "id": "b03", "mode": "date", "prompt": "what day is it today"},
]

EXIT_WORKER_CODE = (
    "import sys\n"
    "sys.path.insert(0, {root!r})\n"
    "from evals.benchmarks.run_benchmark import _exit_worker\n"
    "print('before-exit', flush=False)\n"
    "_exit_worker({code})\n"
)


def test_exit_worker_preserves_code_and_flushes() -> None:
    """_exit_worker(3) exits 3 with buffered stdout intact."""
    proc = subprocess.run(
        [sys.executable, "-c", EXIT_WORKER_CODE.format(root=ROOT, code=3)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 3
    # Without the flush inside _exit_worker, this buffered line
    # would be lost when os._exit skips finalisation.
    assert "before-exit" in proc.stdout


def test_exit_worker_survives_broken_stream() -> None:
    """A flush that raises must not stop the fast exit."""
    code = (
        "import sys\n"
        "sys.path.insert(0, {root!r})\n"
        "from evals.benchmarks.run_benchmark import _exit_worker\n"
        "sys.stdout.close()\n"
        "sys.stderr.close()\n"
        "_exit_worker(5)\n"
    ).format(root=ROOT)
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 5


def test_worker_cli_tiny_run_exits_zero_with_summary(tmp_path) -> None:
    """Real worker CLI on the tiny set: exit 0, summary printed.

    Runs the actual ``__main__`` fast-exit path (``--no-supervisor``)
    with ``--no-report`` so no file lands in the shared reports
    history. The 300 s bound is deliberately generous: on a loaded
    host even the imports take minutes, and this test guards the
    exit path (code + flushed output), not the hang's wall time.
    """
    prompts_path = tmp_path / "tiny-prompts.json"
    prompts_path.write_text(json.dumps(TINY_PROMPTS), encoding="utf-8")
    start = time.monotonic()
    proc = subprocess.run(
        [
            sys.executable,
            WORKER,
            "--prompts",
            str(prompts_path),
            "--runs",
            "1",
            "--no-llm",
            "--skip-llm-fallback",
            "--no-report",
            "--no-supervisor",
        ],
        capture_output=True,
        text=True,
        timeout=600,
        cwd=ROOT,
    )
    wall = time.monotonic() - start
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Prompts: 3 attempted" in proc.stdout
    assert "passed: 3" in proc.stdout
    assert wall < 300, f"tiny worker run took {wall:.1f}s"
