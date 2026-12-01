#!/usr/bin/env python3
"""Regression runner (Phase 8, 3I.68): the full suite + eval gates in
one command.

    python scripts/run_regression.py [--fast] [--benchmark]

* Full pytest suite (the 1,700+ test suite). ``--fast`` skips the
  slowest known-slow tests (``-m "not slow"`` is a no-op today — the
  suite has no ``slow`` marks yet — so ``--fast`` currently runs the
  same suite and says so).
* Offline eval gate: ``evals/run_eval.py`` (200 prompts, value-exact).
* Benchmark gate (``--benchmark`` only, off by default — it spins up
  the on-device model and takes minutes): the public benchmark with
  ``--skip-llm-fallback`` and a 0.90 task-success gate.

Exit code 0 means everything passed; anything else prints which
gate failed. Tests that need the network are marked in their files
and skip honestly offline (the live-network speed test is the known
flaky one — see the failure tracker, ``main.py failures list``).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV_PY = os.path.join(ROOT, "..", "peter-test-venv", "bin", "python")
PYTEST = os.environ.get("PETER_TEST_PYTHON") or (
    VENV_PY if os.path.exists(VENV_PY) else sys.executable)


def _run(label: str, cmd: list[str]) -> int:
    print(f"\n=== {label} ===", flush=True)
    print(f"$ {' '.join(cmd)}", flush=True)
    result = subprocess.run(cmd, cwd=ROOT)
    print(f"--- {label}: exit {result.returncode} ---", flush=True)
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fast", action="store_true",
                        help="Skip the slowest tests (no slow marks exist "
                             "yet — currently the same suite).")
    parser.add_argument("--benchmark", action="store_true",
                        help="Also run the public benchmark gate "
                             "(on-device model, takes minutes).")
    parser.add_argument("--fail-under", type=float, default=0.90,
                        help="Benchmark task-success gate (default 0.90).")
    args = parser.parse_args(argv)

    failures: list[str] = []
    if _run("pytest (full suite)",
            [PYTEST, "-m", "pytest", "-q", "tests/"]) != 0:
        failures.append("pytest")
    if _run("offline eval gate (200 prompts)",
            [PYTEST, "evals/run_eval.py"]) != 0:
        failures.append("offline eval")
    if args.benchmark:
        if _run("public benchmark gate",
                [PYTEST, "evals/benchmarks/run_benchmark.py",
                 "--skip-llm-fallback", "--runs", "1",
                 "--fail-under", str(args.fail_under)]) != 0:
            failures.append("benchmark")
    elif args.fast:
        print("\n--fast: no slow marks exist yet; the full suite ran above.")

    if failures:
        print(f"\nREGRESSION FAILED: {', '.join(failures)}")
        return 1
    print("\nREGRESSION PASSED: pytest + offline eval"
          + (" + benchmark" if args.benchmark else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
