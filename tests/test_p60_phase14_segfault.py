"""Benchmark SIGSEGV fault-handler tests (PETER 6.0 Phase 14, workstream 1).

Phase 13 added the lock + supervisor retry guard but the faulting
native library was never identified: every crashing worker died
silently (exit 139, no frames). Phase 14 makes the CPython fault
handler permanent in the harness — the supervisor passes
``PYTHONFAULTHANDLER=1`` in the worker child's env and the worker
also enables it directly — so a future crash prints the faulting
frames into the log. These tests cover that wiring plus a live
end-to-end check that a real segfaulting worker prints the
faulthandler report (and that the supervisor still retries it).

The faulting library WAS identified by this workstream (see
``~/workspace/peter-phase60-14/segfault/progress.md``): two benchmark
worker threads inside ``llama_cpp/_internals.py:329 decode`` at once
— concurrent ``llama_decode`` on one shared ``llama_cpp.Llama``
context, which llama.cpp does not support. The fix is a per-instance
``RLock`` in :class:`peter.llm.LocalLLM` serialising every call into
the shared instance; the second half of this file tests that lock
with a fake backend (no real model).

No live model calls, no network, no real Assistant.
"""

import contextlib
import faulthandler
import os
import signal
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import evals.benchmarks.run_benchmark as rb  # noqa: E402
from evals.benchmarks.run_benchmark import (  # noqa: E402
    _enable_fault_handler,
    supervise,
)
from peter.llm import LocalLLM  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: A worker child that segfaults for real (ctypes null deref) while
#: the fault handler is on — the stderr must carry the faulthandler
#: report ("Fatal Python error: Segmentation fault" + frames).
SEGFAULT_WITH_HANDLER_CHILD = (
    "import faulthandler, ctypes\n"
    "faulthandler.enable()\n"
    "ctypes.string_at(0)\n"
)


def _fake_child(codes: list[int]):
    """A fake run_child: returns the codes in order, records argv/env."""
    calls: list[dict] = []

    def _run(argv: list[str], env: dict[str, str]) -> int:
        calls.append({"argv": list(argv), "env": dict(env)})
        return codes.pop(0)

    _run.calls = calls  # type: ignore[attr-defined]
    return _run


def test_supervise_passes_faulthandler_env_to_worker(monkeypatch) -> None:
    """The supervisor must set PYTHONFAULTHANDLER=1 in the worker
    env so a crash prints its frames (Phase 14, task 1)."""
    monkeypatch.delenv(rb.FAULT_HANDLER_ENV_VAR, raising=False)
    fake = _fake_child([0])
    assert supervise(["--runs", "1"], max_retries=1, run_child=fake) == 0
    assert len(fake.calls) == 1
    assert fake.calls[0]["env"].get(rb.FAULT_HANDLER_ENV_VAR) == "1"


def test_supervise_passes_faulthandler_env_on_retry(monkeypatch) -> None:
    """The retry attempt gets the handler env too, not just the
    first attempt."""
    monkeypatch.delenv(rb.FAULT_HANDLER_ENV_VAR, raising=False)
    fake = _fake_child([139, 0])
    assert supervise([], max_retries=1, run_child=fake) == 0
    assert len(fake.calls) == 2
    assert all(c["env"].get(rb.FAULT_HANDLER_ENV_VAR) == "1" for c in fake.calls)


def test_supervise_respects_explicit_faulthandler_env(monkeypatch) -> None:
    """An operator who explicitly set PYTHONFAULTHANDLER=0 keeps
    that value — the supervisor defaults it, it does not force it."""
    monkeypatch.setenv(rb.FAULT_HANDLER_ENV_VAR, "0")
    fake = _fake_child([0])
    assert supervise([], max_retries=0, run_child=fake) == 0
    assert fake.calls[0]["env"].get(rb.FAULT_HANDLER_ENV_VAR) == "0"


def test_enable_fault_handler_enables_it() -> None:
    """_enable_fault_handler() turns the handler on in-process."""
    _enable_fault_handler()
    assert faulthandler.is_enabled()


def test_enable_fault_handler_tolerates_fileno_less_stderr(monkeypatch) -> None:
    """Capsys-style stderr (no fileno) must not break the worker.

    Coordinator close-out (Phase 14): ``faulthandler.enable()``
    raises ``io.UnsupportedOperation: fileno`` when ``sys.stderr``
    is pytest's capture object, which broke
    ``test_main_cli_flag_end_to_end`` (it runs the worker
    in-process via ``--no-supervisor`` under capsys). The handler
    must fall back to the real stderr instead of raising.
    """
    import io

    faulthandler.disable()
    monkeypatch.setattr(sys, "stderr", io.StringIO())
    _enable_fault_handler()  # must not raise
    assert faulthandler.is_enabled()
    faulthandler.disable()


def test_real_segfault_prints_faulthandler_report() -> None:
    """A real SIGSEGV with the handler on prints the faulting
    frames to stderr — the evidence Phase 13's crashes lacked."""
    child = subprocess.run(
        [sys.executable, "-c", SEGFAULT_WITH_HANDLER_CHILD],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert child.returncode == -signal.SIGSEGV
    assert "Fatal Python error: Segmentation fault" in child.stderr
    assert "Current thread" in child.stderr
    assert "string_at" in child.stderr


def test_supervisor_retries_segfaulting_worker_with_handler(tmp_path) -> None:
    """End-to-end through the real run_child_process: a worker that
    segfaults with the handler on is retried, and the crash's
    faulthandler output is visible in the supervisor's log stream
    (here: the child's stderr, captured by the real subprocess.run).
    Uses a tiny fake worker script instead of a full benchmark run.
    """
    worker_path = str(tmp_path / "_p14_faulthandler_worker.py")
    code = (
        "import faulthandler, ctypes, os, sys\n"
        "faulthandler.enable()\n"
        "attempt = int(os.environ.get('PETER_BENCHMARK_ATTEMPT', '0'))\n"
        "print(f'worker attempt {attempt}', flush=True)\n"
        "if attempt == 0:\n"
        "    ctypes.string_at(0)\n"
        "print('worker survived', flush=True)\n"
    )
    with open(worker_path, "w", encoding="utf-8") as handle:
        handle.write(code)
    calls: list[dict] = []

    def _run(argv: list[str], env: dict[str, str]) -> int:
        proc = subprocess.run(
            [sys.executable, worker_path],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        calls.append({"env": dict(env), "stdout": proc.stdout, "stderr": proc.stderr})
        return proc.returncode

    assert supervise([], max_retries=1, run_child=_run) == 0
    assert len(calls) == 2
    assert calls[0]["env"].get(rb.FAULT_HANDLER_ENV_VAR) == "1"
    assert "Fatal Python error: Segmentation fault" in calls[0]["stderr"]
    assert "string_at" in calls[0]["stderr"]
    assert "worker survived" in calls[1]["stdout"]


# ---------------------------------------------------------------------------
# LocalLLM lock (the fix for the identified segfault)
# ---------------------------------------------------------------------------


class _TrackingFakeLlama:
    """Fake backend that records the max simultaneous ``__call__``s.

    Each call "generates" for ~0.05 s (non-stream) or yields 3 chunks
    with ~0.02 s of work each (stream), so threads that enter
    concurrently overlap for real. ``max_active`` is 2+ when two
    threads are inside the backend at once — exactly the condition
    that segfaults the real llama.cpp context.
    """

    instances_created = 0

    def __init__(self, *args, **kwargs):
        type(self).instances_created += 1
        self.calls = 0
        self.max_active = 0
        self._active = 0
        self._guard = threading.Lock()
        self.work_s = 0.05  # simulated generation time per call
        self.chunk_s = 0.02  # simulated generation time per chunk
        self.on_enter = None  # optional callable() inside the call
        self.on_exit = None  # optional callable() as the call ends

    @contextlib.contextmanager
    def _inside(self):
        with self._guard:
            self._active += 1
            self.max_active = max(self.max_active, self._active)
        try:
            yield
        finally:
            with self._guard:
                self._active -= 1

    def __call__(self, prompt, **kwargs):
        self.calls += 1
        if kwargs.get("stream"):
            return self._stream()
        with self._inside():
            if self.on_enter is not None:
                self.on_enter()
            try:
                time.sleep(self.work_s)
            finally:
                if self.on_exit is not None:
                    self.on_exit()
        return {"choices": [{"text": "Fake on-device answer."}]}

    def _stream(self):
        for _ in range(3):
            with self._inside():
                time.sleep(self.chunk_s)
                yield {"choices": [{"text": "word "}]}


class _NoOpLock:
    """A lock that locks nothing — stands in for "the fix removed".

    Used only to prove the concurrency tests below actually detect
    the bug: with this installed as ``LocalLLM._lock`` the same
    threads overlap (max_active == 2).
    """

    def acquire(self, *args, **kwargs):
        return True

    def release(self):
        pass

    def __enter__(self):
        return True

    def __exit__(self, *exc):
        return False


def _llm_with_tracking_fake():
    _TrackingFakeLlama.instances_created = 0
    llm = LocalLLM(model_path="fake.gguf", llama_cls=_TrackingFakeLlama)
    assert llm.load()
    return llm


def test_llm_lock_serialises_concurrent_ask() -> None:
    """Four threads asking at once must never overlap inside the
    backend: the lock serialises them (max_active == 1) and every
    thread still gets its answer."""
    llm = _llm_with_tracking_fake()
    fake = llm._llm
    results: list[str | None] = []

    def _ask():
        results.append(llm.ask("what is the capital of france"))

    threads = [threading.Thread(target=_ask) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
        assert not t.is_alive()
    assert results == ["Fake on-device answer."] * 4
    assert fake.calls == 4
    assert fake.max_active == 1


def test_llm_lock_serialises_concurrent_ask_stream() -> None:
    """Same for the streaming path — the lock is held for the whole
    stream, not just the call that creates it, so two streams can
    never generate at once."""
    llm = _llm_with_tracking_fake()
    fake = llm._llm
    results: list[list[str]] = []

    def _stream():
        results.append(list(llm.ask_stream("what is the capital of france")))

    threads = [threading.Thread(target=_stream) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
        assert not t.is_alive()
    assert results == [["word ", "word ", "word "]] * 4
    assert fake.max_active == 1


def test_llm_lock_released_when_stream_abandoned() -> None:
    """A caller that drops a stream mid-generation (the benchmark
    timeout's abandonment) must not hold the lock forever: closing
    the generator releases it and the next ask proceeds."""
    llm = _llm_with_tracking_fake()
    gen = llm.ask_stream("what is the capital of france")
    assert next(gen) == "word "
    gen.close()  # abandoned mid-stream, like a timed-out attempt
    done: list[str | None] = []

    def _ask():
        done.append(llm.ask("what is the capital of france"))

    worker = threading.Thread(target=_ask)
    worker.start()
    worker.join(timeout=10)
    assert not worker.is_alive(), "lock was not released by generator close"
    assert done == ["Fake on-device answer."]


def test_llm_load_builds_single_instance_concurrently() -> None:
    """Eight threads loading at once build exactly one backend
    instance (double-checked locking), not eight."""
    _TrackingFakeLlama.instances_created = 0
    llm = LocalLLM(model_path="fake.gguf", llama_cls=_TrackingFakeLlama)
    outcomes: list[bool] = []

    def _load():
        outcomes.append(llm.load())

    threads = [threading.Thread(target=_load) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
        assert not t.is_alive()
    assert outcomes == [True] * 8
    assert _TrackingFakeLlama.instances_created == 1


def test_llm_lock_is_per_instance() -> None:
    """Two LocalLLM instances (two llama.cpp contexts) may generate
    concurrently — the lock is per-instance, not global. The second
    instance's call must enter the backend while the first is still
    inside its (0.3 s) call."""
    llm_a = _llm_with_tracking_fake()
    llm_b = _llm_with_tracking_fake()
    fake_a, fake_b = llm_a._llm, llm_b._llm
    shared = {"a_inside": False, "b_saw_a_inside": False}
    a_inside_evt = threading.Event()

    def _a_enter():
        shared["a_inside"] = True
        a_inside_evt.set()

    def _a_exit():
        shared["a_inside"] = False

    def _b_enter():
        shared["b_saw_a_inside"] = shared["a_inside"]

    fake_a.work_s = 0.3
    fake_a.on_enter = _a_enter
    fake_a.on_exit = _a_exit
    fake_b.on_enter = _b_enter

    def _ask_a():
        llm_a.ask("what is the capital of france")

    def _ask_b():
        a_inside_evt.wait(timeout=10)
        llm_b.ask("what is the capital of france")

    ta = threading.Thread(target=_ask_a)
    tb = threading.Thread(target=_ask_b)
    ta.start()
    tb.start()
    ta.join(timeout=30)
    tb.join(timeout=30)
    assert not ta.is_alive() and not tb.is_alive()
    assert shared["b_saw_a_inside"]


def test_concurrent_ask_without_lock_overlaps() -> None:
    """Control: the concurrency test above is not vacuous. With the
    lock replaced by a no-op, the same four threads DO overlap
    inside the backend (max_active == 2) — the condition that
    segfaults the real llama.cpp context."""
    llm = _llm_with_tracking_fake()
    llm._lock = _NoOpLock()  # type: ignore[assignment]
    fake = llm._llm

    def _ask():
        llm.ask("what is the capital of france")

    threads = [threading.Thread(target=_ask) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
        assert not t.is_alive()
    assert fake.max_active >= 2
