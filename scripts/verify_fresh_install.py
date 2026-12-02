#!/usr/bin/env python3
"""Fresh-install verification (PETER 5.0 Section 10, item 10.33).

Installs Peter into a CLEAN temporary venv from this working copy
and proves the install works — the run a new user would do, with
nothing pre-installed:

    python scripts/verify_fresh_install.py [--output evals/reports/fresh-install-2026-12-02.json]

Steps:

1. ``python3 -m venv`` a fresh venv in a temp dir (``--without-pip``
   is never used: a real user gets pip).
2. ``pip install <working copy>`` — the real ``pyproject.toml``
   build, not an editable install, so packaging mistakes surface.
3. ``pip check`` — the installed dependency set is consistent.
4. Import check from OUTSIDE the repo (cwd is a temp dir), so
   ``import peter`` resolves to the INSTALLED package, not the
   working copy: version must be ``5.0.0`` and the ``peter``
   console script must print it.
5. Smoke tests: a fast subset of the suite (reliability, leak
   detection, corruption recovery, network recovery, crash
   recovery) run with the FRESH venv's Python and its freshly
   installed dev dependencies. This step runs with cwd at the
   repo root, so the tested code is the working copy — the fresh
   part here is the interpreter and every dependency. That
   distinction is recorded in the report; it is not hidden.

Writes a JSON report (``kind: "peter-fresh-install"``) and prints
a one-line verdict. Exit 0 only when every step passes. A failed
step stops the run with the failing step named — a half-installed
Peter is not reported as a pass. Nothing is installed outside
the temp dir; the venv is removed afterwards unless ``--keep-venv``
is given. No network calls except pip's own downloads.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPECTED_VERSION = "5.0.0"

#: Fast, dependency-light smoke subset (no model, no network, no
#: hardware). These are the Section 10 reliability tests plus the
#: Phase 8 reliability tests they build on.
SMOKE_TESTS = [
    "tests/test_phase8_reliability.py",
    "tests/test_leak_detection.py",
    "tests/test_db_corruption_recovery.py",
    "tests/test_network_interruption_recovery.py",
    "tests/test_crash_recovery.py",
    "tests/test_verify_release_checksums.py",
]


def _run(cmd: list[str], *, cwd: str | None = None,
         timeout: int = 600) -> dict:
    """Run ``cmd``; return ``{"ok", "returncode", "output"}``."""
    started = time.monotonic()
    try:
        result = subprocess.run(cmd, cwd=cwd, capture_output=True,
                                text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        return {"ok": False, "returncode": -1,
                "output": f"timed out after {timeout}s: {exc}",
                "duration_s": round(time.monotonic() - started, 1)}
    output = (result.stdout or "") + (result.stderr or "")
    return {"ok": result.returncode == 0,
            "returncode": result.returncode,
            "output": output[-4000:],
            "duration_s": round(time.monotonic() - started, 1)}


def verify_fresh_install(*, root: str = ROOT, keep_venv: bool = False,
                         venv_dir: str | None = None) -> dict:
    """Run every fresh-install step; return the report dict."""
    started = time.monotonic()
    steps: list[dict] = []
    tmpdir = tempfile.mkdtemp(prefix="peter-fresh-install-")
    venv = venv_dir or os.path.join(tmpdir, "venv")
    report: dict = {
        "kind": "peter-fresh-install",
        "root": root,
        "expected_version": EXPECTED_VERSION,
        "venv": venv,
        "steps": steps,
        "passed": False,
    }
    try:
        venv_py = os.path.join(venv, "bin", "python")
        venv_pip = [venv_py, "-m", "pip"]

        def _step(name: str, cmd: list[str], **kwargs) -> bool:
            result = _run(cmd, **kwargs)
            steps.append({"name": name, "ok": result["ok"],
                          "returncode": result["returncode"],
                          "duration_s": result["duration_s"],
                          "output_tail": result["output"]})
            return result["ok"]

        if not _step("create-venv",
                     [sys.executable, "-m", "venv", venv]):
            return _finish(report, started)
        if not _step("pip-install-peter",
                     venv_pip + ["install", root]):
            return _finish(report, started)
        if not _step("pip-check",
                     venv_pip + ["check"]):
            return _finish(report, started)
        # Import check from OUTSIDE the repo: the installed package
        # must answer, not the working copy on sys.path.
        if not _step(
                "import-installed-package",
                [venv_py, "-c",
                 "import peter; assert peter.__version__ == "
                 f"'{EXPECTED_VERSION}', peter.__version__; "
                 "print('installed peter', peter.__version__)"],
                cwd=tmpdir):
            return _finish(report, started)
        if not _step("console-script-version",
                     [os.path.join(venv, "bin", "peter"), "--version"],
                     cwd=tmpdir):
            return _finish(report, started)
        if not _step("pip-install-dev-deps",
                     venv_pip + ["install", "-r",
                                 os.path.join(root, "requirements-dev.txt")]):
            return _finish(report, started)
        smoke = _run([venv_py, "-m", "pytest", "-q"] + SMOKE_TESTS,
                     cwd=root, timeout=900)
        steps.append({"name": "smoke-tests", "ok": smoke["ok"],
                      "returncode": smoke["returncode"],
                      "duration_s": smoke["duration_s"],
                      "output_tail": smoke["output"],
                      "note": ("Tests run with cwd at the repo root, so "
                               "the tested code is the working copy; the "
                               "fresh part is the interpreter and every "
                               "dependency.")})
        if not smoke["ok"]:
            return _finish(report, started)
        report["passed"] = True
        return _finish(report, started)
    finally:
        if not keep_venv:
            shutil.rmtree(tmpdir, ignore_errors=True)
        else:
            report["kept_tmpdir"] = tmpdir


def _finish(report: dict, started: float) -> dict:
    report["duration_s"] = round(time.monotonic() - started, 1)
    report["steps_passed"] = sum(1 for s in report["steps"] if s["ok"])
    report["steps_total"] = len(report["steps"])
    return report


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: verify, write the JSON report, print verdict."""
    parser = argparse.ArgumentParser(
        description="Verify a fresh Peter install in a clean venv.")
    parser.add_argument("--output",
                        default="evals/reports/fresh-install-2026-12-02.json")
    parser.add_argument("--keep-venv", action="store_true",
                        help="Keep the temp dir + venv for inspection.")
    args = parser.parse_args(argv)
    report = verify_fresh_install(keep_venv=args.keep_venv)
    out_path = args.output
    out_dir = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    status = "PASS" if report["passed"] else "FAIL"
    failed = [s["name"] for s in report["steps"] if not s["ok"]]
    print(f"fresh-install: {status} "
          f"({report['steps_passed']}/{report['steps_total']} steps, "
          f"{report['duration_s']}s)"
          + (f" — failed: {', '.join(failed)}" if failed else "")
          + f" — report: {out_path}", flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
