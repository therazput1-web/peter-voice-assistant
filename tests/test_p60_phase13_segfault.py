"""Benchmark SIGSEGV mitigation tests (PETER 6.0 Phase 13, workstream 1).

Covers the lockfile serialisation and the supervisor retry-on-segfault
guard added to ``evals/benchmarks/run_benchmark.py`` after Phase 12
saw full-benchmark runs die with SIGSEGV (exit 139) under concurrent
load. No live model calls, no network, no real Assistant: the retry
logic is tested with a fake segfaulting child, the lock with a child
that really dies by SIGSEGV while holding it, and the report field
with a stub assistant.
"""

import os
import signal
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import evals.benchmarks.run_benchmark as rb  # noqa: E402
from evals.benchmarks.run_benchmark import (  # noqa: E402
    benchmark_lock,
    resolve_lock_timeout,
    segfault_retries,
    supervise,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SEGFAULT_CHILD_CODE = (
    "import os, signal, sys\n"
    "sys.path.insert(0, {root!r})\n"
    "from evals.benchmarks.run_benchmark import benchmark_lock\n"
    "lock_dir = sys.argv[1]\n"
    "with open(os.path.join(lock_dir, 'child-ready'), 'w') as handle:\n"
    "    handle.write('ready')\n"
    "with benchmark_lock(lock_dir, timeout_s=0):\n"
    "    os.kill(os.getpid(), signal.SIGSEGV)\n"
)


class StubAssistant:
    """Minimal stand-in for Assistant: canned replies, staged timings."""

    def __init__(self, replies: dict[str, str]):
        self.replies = replies
        self.say = print
        self._last_route_ms = 0.5
        self._last_llm_ms = 0.0

    def handle(self, query: str) -> None:
        self.say(self.replies.get(query, ""))


def test_resolve_lock_timeout_defaults_and_overrides(monkeypatch) -> None:
    monkeypatch.delenv(rb.LOCK_TIMEOUT_ENV_VAR, raising=False)
    assert resolve_lock_timeout() == rb.DEFAULT_LOCK_TIMEOUT_S
    assert resolve_lock_timeout(5) == 5.0
    assert resolve_lock_timeout(0) == 0.0
    monkeypatch.setenv(rb.LOCK_TIMEOUT_ENV_VAR, "42")
    assert resolve_lock_timeout() == 42.0
    assert resolve_lock_timeout(7) == 7.0  # CLI wins over env
    monkeypatch.setenv(rb.LOCK_TIMEOUT_ENV_VAR, "not-a-number")
    with pytest.raises(ValueError):
        resolve_lock_timeout()
    monkeypatch.setenv(rb.LOCK_TIMEOUT_ENV_VAR, "-1")
    with pytest.raises(ValueError):
        resolve_lock_timeout()
    with pytest.raises(ValueError):
        resolve_lock_timeout(-3)


def test_segfault_retries_reads_env(monkeypatch) -> None:
    monkeypatch.delenv(rb.SEGFAULT_ATTEMPT_ENV_VAR, raising=False)
    assert segfault_retries() == 0
    monkeypatch.setenv(rb.SEGFAULT_ATTEMPT_ENV_VAR, "1")
    assert segfault_retries() == 1
    monkeypatch.setenv(rb.SEGFAULT_ATTEMPT_ENV_VAR, "garbage")
    assert segfault_retries() == 0
    monkeypatch.setenv(rb.SEGFAULT_ATTEMPT_ENV_VAR, "-2")
    assert segfault_retries() == 0


def test_benchmark_lock_serialises_and_times_out(tmp_path) -> None:
    reports_dir = str(tmp_path)
    with benchmark_lock(reports_dir, timeout_s=5):
        # A second contender must not run concurrently: with no wait
        # budget it fails fast instead of running alongside.
        with pytest.raises(TimeoutError):
            with benchmark_lock(reports_dir, timeout_s=0):
                pass
    # Once released, the lock is acquirable again.
    with benchmark_lock(reports_dir, timeout_s=0):
        pass


def test_benchmark_lock_released_when_holder_segfaults(tmp_path) -> None:
    """A holder killed by SIGSEGV must not leave a stale lock.

    The child takes the lock, signals readiness, then kills itself
    with SIGSEGV while still holding it; the parent must be able to
    take the lock immediately afterwards (flock is released when the
    holder dies).
    """
    lock_dir = str(tmp_path)
    child = subprocess.run(
        [sys.executable, "-c", SEGFAULT_CHILD_CODE.format(root=ROOT), lock_dir],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert child.returncode == -signal.SIGSEGV
    assert os.path.exists(os.path.join(lock_dir, "child-ready"))
    with benchmark_lock(lock_dir, timeout_s=0):
        pass


def _fake_child(codes: list[int]):
    """A fake run_child: returns the codes in order, records argv/env."""
    calls: list[dict] = []

    def _run(argv: list[str], env: dict[str, str]) -> int:
        calls.append({"argv": list(argv), "attempt": env.get(rb.SEGFAULT_ATTEMPT_ENV_VAR)})
        return codes.pop(0)

    _run.calls = calls  # type: ignore[attr-defined]
    return _run


def test_supervise_retries_once_on_segfault() -> None:
    fake = _fake_child([139, 0])
    assert supervise(["--runs", "1"], max_retries=1, run_child=fake) == 0
    assert len(fake.calls) == 2
    assert fake.calls[0]["attempt"] == "0"
    assert fake.calls[1]["attempt"] == "1"
    assert "--no-supervisor" in fake.calls[0]["argv"]
    assert "--runs" in fake.calls[0]["argv"]


def test_supervise_treats_minus_11_as_segfault() -> None:
    """subprocess reports a SIGSEGV death as -11, not 139."""
    fake = _fake_child([-11, 0])
    assert supervise([], max_retries=1, run_child=fake) == 0
    assert len(fake.calls) == 2


def test_supervise_gives_up_after_retries() -> None:
    fake = _fake_child([139, 139])
    assert supervise([], max_retries=1, run_child=fake) == 139
    assert len(fake.calls) == 2


def test_supervise_no_retry_on_other_exit_codes() -> None:
    fake_ok = _fake_child([0])
    assert supervise([], max_retries=1, run_child=fake_ok) == 0
    assert len(fake_ok.calls) == 1
    fake_fail = _fake_child([1])
    assert supervise([], max_retries=1, run_child=fake_fail) == 1
    assert len(fake_fail.calls) == 1


def test_supervise_zero_retries_means_no_retry() -> None:
    fake = _fake_child([139])
    assert supervise([], max_retries=0, run_child=fake) == 139
    assert len(fake.calls) == 1


def test_supervise_negative_retries_raises() -> None:
    with pytest.raises(ValueError):
        supervise([], max_retries=-1, run_child=_fake_child([0]))


def test_run_records_segfault_retries_in_report(monkeypatch) -> None:
    """run() reports segfault_retries from the supervisor's env var,
    and adds a note when a retry happened — the completed run's
    numbers stay the numbers of the completed run."""
    stub = StubAssistant({"calculate 45 * 12": "The answer is 540."})

    def _fake_make_assistant(no_llm: bool, profile_seed: str = rb.PROFILE_DIR):
        return stub, ()

    monkeypatch.setattr(rb, "make_assistant", _fake_make_assistant)
    monkeypatch.setenv(rb.SEGFAULT_ATTEMPT_ENV_VAR, "1")
    prompt = {
        "id": "t1",
        "category": "arithmetic",
        "mode": "contains",
        "expected": ["540"],
        "prompt": "calculate 45 * 12",
    }
    report = rb.run([prompt], runs=1, no_llm=True, skip_llm_fallback=False)
    assert report["segfault_retries"] == 1
    assert report["summary"]["passed_prompts"] == 1
    assert any("SIGSEGV" in note for note in report["notes"])

    monkeypatch.delenv(rb.SEGFAULT_ATTEMPT_ENV_VAR, raising=False)
    report = rb.run([prompt], runs=1, no_llm=True, skip_llm_fallback=False)
    assert report["segfault_retries"] == 0
    assert not any("SIGSEGV" in note for note in report["notes"])
