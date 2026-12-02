"""PETER 5.0 Section 10, item 10.15 — parallel agent execution.

Bounded parallel execution of INDEPENDENT agent steps
(``peter/parallel.py`` + ``AgentLoop.run_parallel``):

- Independent = every step's tool is read-only. A ``write`` /
  ``execute`` / ``sensitive`` step changes shared state or needs
  the user's confirmation, so it is never parallelised — the loop
  falls back to sequential ``run()``.
- The batch is bounded: a configurable worker cap and a timeout.
  A failure (exception or timeout) in one step is recorded on
  that step only — it never cancels or corrupts the others.
- Parallel steps cannot chain (each runs with empty
  ``previous_replies``) and do not speak through the shared ctx
  (replies are captured per step and replayed in plan order from
  the run record).
- A step the batch could not verify is retried sequentially with
  the loop's retry policy; a timed-out step is never retried
  (fail-fast, G4).
"""

import threading
import time

import pytest

from peter.agent import AgentLoop
from peter.parallel import (
    DEFAULT_MAX_WORKERS,
    ParallelExecutor,
    steps_are_independent,
)
from peter.tools.registry import Tool


class FakeCtx:
    """Minimal ctx: records what handlers say, answers t() plainly."""

    def __init__(self):
        self.said: list[str] = []
        self.config = None
        self.project_root = "/tmp"

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key + (f" {kwargs}" if kwargs else "")


def _tool(name, keywords, permissions=("read",), handler=None):
    def _default(ctx, query):
        ctx.say(f"{name} done for {query}")

    return Tool(name=name, description=f"{name} tool", keywords=keywords,
                permissions=permissions, handler=handler or _default)


# --- ParallelExecutor -------------------------------------------------------


def test_executor_empty_list_returns_empty() -> None:
    assert ParallelExecutor().run_all([]) == []


def test_executor_preserves_input_order() -> None:
    executor = ParallelExecutor(max_workers=4)
    outcomes = executor.run_all([lambda: "a", lambda: "b", lambda: "c"])
    assert [o.value for o in outcomes] == ["a", "b", "c"]
    assert all(o.ok for o in outcomes)


def test_executor_failure_in_one_does_not_corrupt_others() -> None:
    def _boom():
        raise RuntimeError("boom")

    executor = ParallelExecutor(max_workers=2)
    outcomes = executor.run_all([lambda: "ok-1", _boom, lambda: "ok-3"])
    assert [o.ok for o in outcomes] == [True, False, True]
    assert outcomes[0].value == "ok-1"
    assert outcomes[2].value == "ok-3"
    assert "RuntimeError: boom" in outcomes[1].error
    assert [o.index for o in outcomes] == [0, 1, 2]


def test_executor_timeout_is_recorded_and_returns_quickly() -> None:
    def _hang():
        time.sleep(1.0)
        return "too late"

    executor = ParallelExecutor(max_workers=2, timeout_s=0.2)
    started = time.monotonic()
    outcomes = executor.run_all([_hang, lambda: "fast"])
    elapsed = time.monotonic() - started
    assert elapsed < 2.0
    assert outcomes[0].ok is False and outcomes[0].error == "timeout"
    assert outcomes[1].ok is True and outcomes[1].value == "fast"


def test_executor_worker_cap_is_enforced() -> None:
    current = {"n": 0}
    peak = {"n": 0}
    lock = threading.Lock()

    def _work():
        with lock:
            current["n"] += 1
            peak["n"] = max(peak["n"], current["n"])
        time.sleep(0.05)
        with lock:
            current["n"] -= 1
        return "done"

    executor = ParallelExecutor(max_workers=2, timeout_s=10.0)
    outcomes = executor.run_all([_work] * 6)
    assert all(o.ok for o in outcomes)
    assert peak["n"] <= 2
    assert peak["n"] == 2  # both workers were actually used


def test_executor_rejects_bad_config() -> None:
    with pytest.raises(ValueError):
        ParallelExecutor(max_workers=0)
    with pytest.raises(ValueError):
        ParallelExecutor(timeout_s=0)


def test_steps_are_independent_only_for_read_only() -> None:
    assert steps_are_independent([]) == (True, "")
    read = _tool("time", ("time",))
    write = _tool("remember", ("remember",),
                  permissions=("read", "write"))
    assert steps_are_independent([(read, 0.9)]) == (True, "")
    ok, reason = steps_are_independent([(read, 0.9), (write, 0.9)])
    assert ok is False and "remember" in reason


# --- AgentLoop.run_parallel -------------------------------------------------


def _loop(tools, **kwargs):
    kwargs.setdefault("auto_confirm", True)
    return AgentLoop(ctx=FakeCtx(), tools=tools, **kwargs)


def test_parallel_steps_really_run_concurrently() -> None:
    # A 2-party barrier: both handlers must be running at the same
    # time to pass it. Sequential execution would strand the first
    # handler at the barrier until it times out and fails.
    barrier = threading.Barrier(2, timeout=5)

    def _barrier_step(ctx, query):
        barrier.wait()
        ctx.say(f"{query} done")

    loop = _loop([
        _tool("time", ("time",), handler=_barrier_step),
        _tool("joke", ("joke",), handler=_barrier_step),
    ])
    started = time.monotonic()
    run = loop.run_parallel("tell me the time and tell me a joke",
                            max_workers=2)
    assert time.monotonic() - started < 5.0
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["time", "joke"]
    assert all(s.verified for s in run.steps)


def test_parallel_worker_cap_of_one_serialises_steps() -> None:
    # Same barrier, one worker: the first handler strands at the
    # barrier and its step fails — the cap is real, not advisory.
    barrier = threading.Barrier(2, timeout=2)

    def _barrier_step(ctx, query):
        barrier.wait()
        ctx.say(f"{query} done")

    loop = _loop([
        _tool("time", ("time",), handler=_barrier_step),
        _tool("joke", ("joke",), handler=_barrier_step),
    ])
    run = loop.run_parallel("tell me the time and tell me a joke",
                            max_workers=1)
    assert run.status == "needs_clarification"


def test_parallel_results_are_in_plan_order() -> None:
    def _slow_joke(ctx, query):
        time.sleep(0.2)
        ctx.say("joke done")

    def _fast_time(ctx, query):
        ctx.say("time done")

    loop = _loop([
        _tool("time", ("time",), handler=_fast_time),
        _tool("joke", ("joke",), handler=_slow_joke),
        _tool("date", ("date",)),
    ])
    run = loop.run_parallel(
        "tell me the time and tell me a joke and tell me the date")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["time", "joke", "date"]
    assert run.replies == ["time done", "joke done", "date done for tell me the date"]


def test_parallel_write_step_falls_back_to_sequential() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",)),
        _tool("remember", ("remember",),
              permissions=("read", "write")),
    ])
    run = loop.run_parallel(
        "tell me the time and remember that my favourite colour is blue")
    # Sequential run(): the read step executed, the write step waits
    # for confirmation — it was never parallelised, never executed.
    assert run.status == "awaiting_confirmation"
    assert run.proposal["tool"] == "remember"
    assert [s.tool for s in run.steps] == ["time", "remember"]
    assert run.steps[0].status == "done"
    assert run.steps[1].status == "proposed"


def test_parallel_failure_does_not_corrupt_siblings() -> None:
    def _always_fail(ctx, query):
        raise RuntimeError("down")

    loop = _loop([
        _tool("time", ("time",)),
        _tool("joke", ("joke",), handler=_always_fail),
        _tool("date", ("date",)),
    ])
    run = loop.run_parallel(
        "tell me the time and tell me a joke and tell me the date")
    assert run.status == "needs_clarification"
    assert "joke" in run.clarification
    by_tool = {s.tool: s for s in run.steps}
    assert by_tool["time"].verified is True
    assert by_tool["date"].verified is True
    assert by_tool["joke"].verified is False


def test_parallel_transient_failure_recovers_via_sequential_retry() -> None:
    calls = {"n": 0}

    def _flaky(ctx, query):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient blip")
        ctx.say("joke done")

    loop = _loop([
        _tool("time", ("time",)),
        _tool("joke", ("joke",), handler=_flaky),
        _tool("date", ("date",)),
    ])
    run = loop.run_parallel(
        "tell me the time and tell me a joke and tell me the date")
    assert run.status == "done"
    assert calls["n"] == 2  # batch attempt + one sequential retry
    assert all(s.verified for s in run.steps)


def test_parallel_timeout_is_fail_fast_not_retried() -> None:
    calls = {"n": 0}

    def _hang(ctx, query):
        calls["n"] += 1
        time.sleep(2)
        ctx.say("too late")

    loop = _loop([
        _tool("time", ("time",), handler=_hang),
        _tool("joke", ("joke",)),
    ], step_timeout_s=0.2)
    run = loop.run_parallel("tell me the time and tell me a joke")
    assert run.status == "failed"
    assert run.steps[0].status == "timeout"
    assert calls["n"] == 1  # no retry after a hang
    assert "timed out" in run.clarification


def test_parallel_unknown_query_falls_back_to_sequential() -> None:
    loop = _loop([_tool("time", ("time",))])
    run = loop.run_parallel("blorp zorp fizzle")
    assert run.status == "needs_clarification"


def test_parallel_default_worker_cap_is_four() -> None:
    assert DEFAULT_MAX_WORKERS == 4
    loop = _loop([_tool("time", ("time",)), _tool("joke", ("joke",))])
    run = loop.run_parallel("tell me the time and tell me a joke")
    assert run.status == "done"
