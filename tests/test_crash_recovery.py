"""PETER 5.0 Section 10, item 10.32: crash recovery.

End-to-end tests of the supervisor in ``peter.reliability`` with
REAL child processes (not fakes): a child script that crashes
mid-task is restarted by ``run_supervised`` and resumes from the
state it had already written — restart and state recovery are
observed, not assumed. One test kills the child mid-task with
SIGKILL, the closest this VM gets to a real crash. What is NOT
claimed here: the crash-free rate. It is computed only from real
opted-in sessions (see ``peter.telemetry.crash_free_rate``), and
with no closed sessions yet it is honestly ``None`` — the rate
stays unmeasured until real usage, and the test below pins that
honesty instead of inventing a number.
"""

import os
import sys
import threading
import time

from peter.reliability import run_supervised
from peter.telemetry import crash_free_rate

#: A child that crashes twice, then succeeds. Its state file is
#: the counter it resumes from — the recovery is real state, not
#: a fresh start.
FLAKY_CHILD = '''
import os, sys
state = sys.argv[1]
count = int(open(state).read().strip()) if os.path.exists(state) else 0
count += 1
open(state, "w").write(str(count))
if count <= 2:
    raise SystemExit(1)  # crash mid-task
print("done", count)
'''

#: A child that checkpoints, then hangs until killed. On its next
#: start it reads the checkpoint back and finishes — that is the
#: state recovery after a SIGKILL.
KILLABLE_CHILD = '''
import os, sys, time
state = sys.argv[1]
checkpoint = sys.argv[2]
count = int(open(state).read().strip()) if os.path.exists(state) else 0
count += 1
open(state, "w").write(str(count))
if count == 1:
    open(checkpoint, "w").write("checkpoint-after-3-turns")
    time.sleep(60)  # killed mid-task by the test
assert open(checkpoint).read() == "checkpoint-after-3-turns"
open(checkpoint, "a").write("+resumed")
print("resumed from checkpoint")
'''


def _write_child(tmp_path, name: str, source: str) -> str:
    path = str(tmp_path / name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(source)
    return path


def test_supervised_restart_recovers_state(tmp_path) -> None:
    """A child that crashes twice is restarted twice, resumes from
    its own state file, and finishes cleanly on run 3."""
    child = _write_child(tmp_path, "flaky.py", FLAKY_CHILD)
    state = str(tmp_path / "state.txt")
    crash_log = str(tmp_path / "crashes.jsonl")
    result = run_supervised(
        [sys.executable, child, state], max_restarts=3,
        backoff_base=0.01, backoff_max=0.05, crash_log=crash_log,
        crash_reporting_opt_in=True)
    assert result["exit_code"] == 0
    assert result["restarts"] == 2
    assert result["gave_up"] is False
    assert len(result["crashes"]) == 2
    assert open(state).read() == "3"  # state survived both crashes
    assert len(open(crash_log).read().strip().splitlines()) == 2


def test_supervised_gives_up_after_max_restarts(tmp_path) -> None:
    """A child that always crashes is NOT restarted forever."""
    child = _write_child(tmp_path, "always.py",
                         "import sys; sys.exit(1)\n")
    crash_log = str(tmp_path / "crashes.jsonl")
    result = run_supervised(
        [sys.executable, child], max_restarts=2,
        backoff_base=0.01, backoff_max=0.05, crash_log=crash_log,
        crash_reporting_opt_in=True)
    assert result["exit_code"] == 1
    assert result["restarts"] == 2  # 1 first run + 2 restarts = 3 attempts
    assert result["gave_up"] is True
    assert len(result["crashes"]) == 3
    assert len(open(crash_log).read().strip().splitlines()) == 3


def test_killed_mid_task_restarts_and_resumes(tmp_path) -> None:
    """SIGKILL mid-task: the supervisor restarts the child and the
    child resumes from the checkpoint it wrote before the kill."""
    import psutil

    child = _write_child(tmp_path, "killable.py", KILLABLE_CHILD)
    state = str(tmp_path / "state.txt")
    checkpoint = str(tmp_path / "checkpoint.txt")
    crash_log = str(tmp_path / "crashes.jsonl")
    result_box: dict = {}

    def _run() -> None:
        result_box["result"] = run_supervised(
            [sys.executable, child, state, checkpoint], max_restarts=3,
            backoff_base=0.01, backoff_max=0.05, crash_log=crash_log,
            crash_reporting_opt_in=True)

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    # Wait for the child to checkpoint, then kill it mid-task.
    deadline = time.monotonic() + 15
    killed = False
    while time.monotonic() < deadline:
        if os.path.exists(checkpoint):
            for proc in psutil.process_iter(["pid", "cmdline"]):
                try:
                    cmdline = proc.info.get("cmdline") or []
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
                if any(child in part for part in cmdline):
                    proc.kill()
                    killed = True
                    break
            if killed:
                break
        time.sleep(0.1)
    assert killed, "child never reached its checkpoint"
    thread.join(timeout=30)
    assert not thread.is_alive(), "supervisor did not finish after the kill"
    result = result_box["result"]
    assert result["exit_code"] == 0
    assert result["restarts"] == 1
    assert result["gave_up"] is False
    assert open(state).read() == "2"  # second run resumed, not restarted fresh
    assert open(checkpoint).read() == "checkpoint-after-3-turns+resumed"


def test_crash_free_rate_is_none_with_no_sessions() -> None:
    """No closed sessions yet: the rate is None, never 0% or 100%
    invented from no data. The crash-free rate stays unmeasured
    until real opted-in sessions exist."""
    report = crash_free_rate([])
    assert report["rate"] is None
    assert report["sessions"] == 0
    assert report["closed"] == 0
    assert report["target_met"] is None


def test_crash_free_rate_counts_real_session_markers() -> None:
    """The metric itself works on real session markers: 3 clean
    sessions and 1 crashed session give a 0.75 rate — but the
    target verdict still needs 30 closed sessions."""
    events = []
    for i in range(3):
        events.append({"kind": "session_start", "session_id": f"s{i}"})
        events.append({"kind": "session_end", "session_id": f"s{i}",
                       "status": "clean"})
    events.append({"kind": "session_start", "session_id": "bad"})
    events.append({"kind": "crash", "session_id": "bad"})
    events.append({"kind": "session_end", "session_id": "bad",
                   "status": "crashed"})
    report = crash_free_rate(events)
    assert report["closed"] == 4
    assert report["clean"] == 3
    assert report["crashed"] == 1
    assert report["rate"] == 0.75
    assert report["target_met"] is None  # needs 30 closed sessions
