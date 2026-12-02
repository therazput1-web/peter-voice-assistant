"""PETER 5.0 Section 10, item 10.17 — failure recovery.

Fixed scenario set measuring the agent loop's recovery rate. The
35.3% figure in the PETER 5.0 test report (6/17) is a MODEL-level
retry rate (the LLM re-answering wrong answers) — a different
mechanism. This file measures the LOOP-level rate: a fake tool
fails in a controlled way, and the run counts as recovered only
when it finishes ``done`` with verified steps.

Baseline (loop defaults: one retry, no backoff, no fallback):
4/6 recoverable scenarios = 66.7%. Improved policy
(``max_retries=2``, exponential backoff, ``fallbacks``): 6/6 =
100%. Permanent faults must NOT recover in either config —
reporting honestly is the correct outcome there, so they are
excluded from the rate (and asserted separately).

A timed-out step is NOT retried and NOT replanned/fallbacked:
its thread may still be running, so recovery after a hang could
double-execute a side effect. Fail-fast on timeout is the
documented rule (G4), pinned by ``test_step_timeout_is_recorded``.
"""

import time

import pytest

from peter.agent import AgentLoop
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


def _flaky(fail_times, exc=True):
    """Handler that fails ``fail_times`` times, then succeeds."""
    calls = {"n": 0}

    def _handler(ctx, query):
        calls["n"] += 1
        if calls["n"] <= fail_times:
            if exc:
                raise RuntimeError("transient blip")
            ctx.say("sorry, that went wrong")
            return
        ctx.say("It is 06:30 PM.")

    _handler.calls = calls  # type: ignore[attr-defined]
    return _handler


def _always_fail(ctx, query):
    raise RuntimeError("down")


def _always_sorry(ctx, query):
    ctx.say("sorry, that went wrong")


def _recovered(run) -> bool:
    return run.status == "done" and all(
        s.verified for s in run.steps if s.status == "done")


# The fixed scenario set: (name, tools, query, recoverable, loop kwargs).
def _scenarios():
    state = {"n": 0}

    def _verifier(reply, before):
        state["n"] += 1
        return (False, "not yet") if state["n"] == 1 else (True, "ok")

    time_tool = _tool("time", ("time",))
    return [
        ("transient-exception",
         [_tool("time", ("time",), handler=_flaky(1))],
         "what is the time", True, {}),
        ("transient-error-reply",
         [_tool("time", ("time",), handler=_flaky(1, exc=False))],
         "what is the time", True, {}),
        ("transient-verifier-failure",
         [time_tool], "what is the time", True,
         {"verifiers": {"time": _verifier}}),
        ("fails-twice-then-ok",
         [_tool("time", ("time",), handler=_flaky(2))],
         "what is the time", True, {}),
        ("permanent-exception",
         [_tool("time", ("time",), handler=_always_fail)],
         "what is the time", False, {}),
        ("permanent-error-reply",
         [_tool("time", ("time",), handler=_always_sorry)],
         "what is the time", False, {}),
        ("primary-fails-fallback-ok",
         [_tool("time", ("time",), handler=_always_fail),
          _tool("date", ("date",))],
         "what is the time", True, {}),
        ("fallback-also-fails",
         [_tool("time", ("time",), handler=_always_fail),
          _tool("date", ("date",), handler=_always_fail)],
         "what is the time", False, {}),
        ("transient-in-chain",
         [_tool("time", ("time",), handler=_flaky(1)),
          _tool("joke", ("joke",)), _tool("date", ("date",))],
         "tell me the time and tell me a joke and tell me the date",
         True, {}),
    ]


def _run_scenarios(extra_kwargs):
    results = []
    for name, tools, query, recoverable, kwargs in _scenarios():
        merged = dict(kwargs)
        merged.update(extra_kwargs)
        loop = AgentLoop(ctx=FakeCtx(), tools=tools, auto_confirm=True,
                         **merged)
        run = loop.run(query)
        results.append((name, recoverable, _recovered(run), run.status))
    return results


def test_recovery_rate_baseline_is_four_of_six() -> None:
    results = _run_scenarios({})
    recoverable = [r for r in results if r[1]]
    recovered = [r for r in recoverable if r[2]]
    assert (len(recovered), len(recoverable)) == (4, 6)
    # The two misses are exactly the ones needing a stronger policy.
    missed = {r[0] for r in recoverable if not r[2]}
    assert missed == {"fails-twice-then-ok", "primary-fails-fallback-ok"}
    # Permanent faults correctly do not recover.
    for name, recoverable_flag, got, _ in results:
        if not recoverable_flag:
            assert got is False, name


def test_recovery_rate_improved_is_six_of_six() -> None:
    results = _run_scenarios(
        {"max_retries": 2, "fallbacks": {"time": "date"}})
    recoverable = [r for r in results if r[1]]
    recovered = [r for r in recoverable if r[2]]
    assert (len(recovered), len(recoverable)) == (6, 6)
    # Permanent faults STILL do not recover under the stronger policy.
    for name, recoverable_flag, got, _ in results:
        if not recoverable_flag:
            assert got is False, name


def test_retry_backoff_is_exponential_and_recorded() -> None:
    delays: list[float] = []
    loop = AgentLoop(
        ctx=FakeCtx(),
        tools=[_tool("time", ("time",), handler=_flaky(2))],
        auto_confirm=True, max_retries=2, retry_backoff_s=0.5,
        retry_sleep=delays.append)
    run = loop.run("what is the time")
    assert run.status == "done"
    # Delay before retry 1 is base, before retry 2 is 2*base.
    assert delays == [0.5, 1.0]


def test_no_backoff_delay_by_default() -> None:
    delays: list[float] = []
    loop = AgentLoop(
        ctx=FakeCtx(),
        tools=[_tool("time", ("time",), handler=_flaky(1))],
        auto_confirm=True, retry_sleep=delays.append)
    run = loop.run("what is the time")
    assert run.status == "done"
    assert delays == []


def test_fallback_step_is_recorded_as_fallback() -> None:
    loop = AgentLoop(
        ctx=FakeCtx(),
        tools=[_tool("time", ("time",), handler=_always_fail),
               _tool("date", ("date",))],
        auto_confirm=True, fallbacks={"time": "date"})
    run = loop.run("what is the time")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["time", "date"]
    assert run.steps[0].verified is False
    assert run.steps[1].verified is True
    assert run.steps[1].detail.startswith("fallback for time:")


def test_fallback_never_runs_a_write_tool() -> None:
    # A fallback that would change state is refused: recovery must
    # not smuggle a write past the confirmation gate.
    loop = AgentLoop(
        ctx=FakeCtx(),
        tools=[_tool("time", ("time",), handler=_always_fail),
               _tool("remember", ("remember",),
                     permissions=("read", "write"))],
        auto_confirm=True, fallbacks={"time": "remember"})
    run = loop.run("what is the time")
    assert run.status == "needs_clarification"
    assert [s.tool for s in run.steps] == ["time"]


def test_fallback_never_runs_the_same_tool_or_unknown_tool() -> None:
    for mapping in ({"time": "time"}, {"time": "nope"}):
        loop = AgentLoop(
            ctx=FakeCtx(),
            tools=[_tool("time", ("time",), handler=_always_fail),
                   _tool("date", ("date",))],
            auto_confirm=True, fallbacks=mapping)
        run = loop.run("what is the time")
        assert run.status == "needs_clarification", mapping
        assert [s.tool for s in run.steps] == ["time"]


def test_fallback_failure_still_clarifies_honestly() -> None:
    loop = AgentLoop(
        ctx=FakeCtx(),
        tools=[_tool("time", ("time",), handler=_always_fail),
               _tool("date", ("date",), handler=_always_fail)],
        auto_confirm=True, fallbacks={"time": "date"})
    run = loop.run("what is the time")
    assert run.status == "needs_clarification"
    assert run.replies == []


def test_timeout_is_not_retried_and_not_fallbacked() -> None:
    calls = {"n": 0}

    def _hang(ctx, query):
        calls["n"] += 1
        time.sleep(2)
        ctx.say("too late")

    loop = AgentLoop(
        ctx=FakeCtx(),
        tools=[_tool("time", ("time",), handler=_hang),
               _tool("date", ("date",))],
        auto_confirm=True, step_timeout_s=0.2, max_retries=2,
        fallbacks={"time": "date"})
    run = loop.run("what is the time")
    assert run.status == "failed"
    assert run.steps[0].status == "timeout"
    assert calls["n"] == 1  # no retry, no fallback after a hang
    assert [s.tool for s in run.steps] == ["time"]


def test_max_retries_zero_means_no_retry() -> None:
    handler = _flaky(1)
    loop = AgentLoop(
        ctx=FakeCtx(), tools=[_tool("time", ("time",), handler=handler)],
        auto_confirm=True, max_retries=0)
    run = loop.run("what is the time")
    assert run.status == "needs_clarification"
    assert handler.calls["n"] == 1


def test_invalid_recovery_policy_is_rejected() -> None:
    with pytest.raises(ValueError):
        AgentLoop(ctx=FakeCtx(), max_retries=-1)
    with pytest.raises(ValueError):
        AgentLoop(ctx=FakeCtx(), retry_backoff_s=-0.5)
