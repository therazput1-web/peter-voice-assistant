"""Desktop control Phase 3 tests (item 3B.6 + G20): launch apps,
list processes, confirm-gated kill.
"""

from __future__ import annotations

import os
import subprocess
import sys

from peter.computer import desktop


def test_launch_app_missing_name_reports_honestly() -> None:
    result = desktop.launch_app("definitely-not-a-real-app-xyz")
    assert result["ok"] is False
    assert "no application named" in result["error"]
    assert desktop.launch_app("  ")["ok"] is False


def test_launch_app_starts_a_real_executable() -> None:
    result = desktop.launch_app("true")
    assert result["ok"] is True
    assert result["app"] == "true"
    assert isinstance(result["pid"], int) and result["pid"] > 0


def test_list_processes_includes_this_process() -> None:
    result = desktop.list_processes()
    assert result["ok"] is True
    pids = [p["pid"] for p in result["processes"]]
    assert os.getpid() in pids
    names = [p["name"] for p in result["processes"]]
    assert any(n for n in names)


def test_kill_process_needs_explicit_confirmation() -> None:
    proc = subprocess.Popen([sys.executable, "-c",
                             "import time; time.sleep(30)"])
    try:
        result = desktop.kill_process(proc.pid)
        assert result["ok"] is False
        assert "confirm=True" in result["error"]
        assert proc.poll() is None  # still running
        result = desktop.kill_process(proc.pid, confirm=True)
        assert result["ok"] is True
        assert result["pid"] == proc.pid
        proc.wait(timeout=10)
        assert proc.poll() is not None
    finally:
        if proc.poll() is None:
            proc.kill()


def test_kill_process_refuses_self_and_unknown_pid() -> None:
    result = desktop.kill_process(os.getpid(), confirm=True)
    assert result["ok"] is False
    assert "itself" in result["error"]
    result = desktop.kill_process(999999, confirm=True)
    assert result["ok"] is False
    assert "no process" in result["error"]
    assert desktop.kill_process(0, confirm=True)["ok"] is False
    assert desktop.kill_process(-5, confirm=True)["ok"] is False
