"""PETER 5.0 Section 10, item 10.19 — execution budgets.

Per-task budgets (``peter/budgets.py``): max steps, max wall-clock
time, max tool calls (retries included), enforced by the agent
loop. A runaway task is stopped at the budget with status
``"budget_exceeded"`` and a reason naming the exhausted dimension.

Budgets are configurable per loop and never silently disabled: a
dimension is ``None`` only by an explicit opt-out, and a zero or
negative value is rejected. The tracker is created fresh per run
and NOT reset by a resume, so a runaway task cannot escape its
budget by being paused and resumed.
"""

import time

import pytest

from peter.agent import AgentLoop
from peter.budgets import (
    DEFAULT_BUDGET,
    BudgetTracker,
    ExecutionBudget,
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


def _three_tools():
    return [_tool("time", ("time",)),
            _tool("joke", ("joke",)),
            _tool("date", ("date",))]


def _loop(tools, **kwargs):
    kwargs.setdefault("auto_confirm", True)
    return AgentLoop(ctx=FakeCtx(), tools=tools, **kwargs)


THREE_STEPS = "tell me the time and tell me a joke and tell me the date"


# --- budget values ----------------------------------------------------------


def test_default_budget_values() -> None:
    assert DEFAULT_BUDGET.max_steps == 5
    assert DEFAULT_BUDGET.max_wall_s == 300.0
    assert DEFAULT_BUDGET.max_tool_calls == 15
    assert "max_steps=5" in DEFAULT_BUDGET.describe()


def test_invalid_budget_values_are_rejected_not_silently_unlimited() -> None:
    with pytest.raises(ValueError):
        ExecutionBudget(max_steps=0)
    with pytest.raises(ValueError):
        ExecutionBudget(max_wall_s=0)
    with pytest.raises(ValueError):
        ExecutionBudget(max_wall_s=-1)
    with pytest.raises(ValueError):
        ExecutionBudget(max_tool_calls=0)


def test_explicit_none_disables_only_that_dimension() -> None:
    budget = ExecutionBudget(max_steps=None, max_wall_s=None,
                             max_tool_calls=None)
    tracker = BudgetTracker(budget)
    assert tracker.check(100) == (True, "")
    assert tracker.calls_remaining() is None
    assert tracker.calls_exceeded() is False
    assert budget.describe() == "no limits"


def test_tracker_reports_each_exhausted_dimension() -> None:
    tracker = BudgetTracker(ExecutionBudget(max_steps=2))
    assert tracker.check(1) == (True, "")
    ok, reason = tracker.check(2)
    assert ok is False and "step budget" in reason
    tracker = BudgetTracker(ExecutionBudget(max_wall_s=0.01))
    time.sleep(0.05)
    ok, reason = tracker.check(0)
    assert ok is False and "wall-clock budget" in reason
    tracker = BudgetTracker(ExecutionBudget(max_tool_calls=1))
    tracker.note_call()
    assert tracker.calls_remaining() == 0
    ok, reason = tracker.check(0)
    assert ok is False and "tool-call budget" in reason


# --- loop enforcement -------------------------------------------------------


def test_step_budget_stops_a_runaway_task() -> None:
    calls: dict[str, int] = {}

    def _counting(name):
        def _handler(ctx, query):
            calls[name] = calls.get(name, 0) + 1
            ctx.say(f"{name} done")

        return _handler

    loop = _loop([
        _tool("time", ("time",), handler=_counting("time")),
        _tool("joke", ("joke",), handler=_counting("joke")),
        _tool("date", ("date",), handler=_counting("date")),
    ], budget=ExecutionBudget(max_steps=2))
    run = loop.run(THREE_STEPS)
    assert run.status == "budget_exceeded"
    assert "step budget" in run.clarification
    assert calls == {"time": 1, "joke": 1}  # the third step never ran
    assert [s.tool for s in run.steps] == ["time", "joke"]


def test_tool_call_budget_stops_a_runaway_task() -> None:
    calls: dict[str, int] = {}

    def _counting(name):
        def _handler(ctx, query):
            calls[name] = calls.get(name, 0) + 1
            ctx.say(f"{name} done")

        return _handler

    loop = _loop([
        _tool("time", ("time",), handler=_counting("time")),
        _tool("joke", ("joke",), handler=_counting("joke")),
        _tool("date", ("date",), handler=_counting("date")),
    ], budget=ExecutionBudget(max_tool_calls=2))
    run = loop.run(THREE_STEPS)
    assert run.status == "budget_exceeded"
    assert "tool-call budget" in run.clarification
    assert calls == {"time": 1, "joke": 1}
    assert [s.tool for s in run.steps] == ["time", "joke"]


def test_wall_clock_budget_stops_a_slow_task() -> None:
    def _slow(ctx, query):
        time.sleep(0.2)
        ctx.say(f"{query} done")

    loop = _loop([
        _tool("time", ("time",), handler=_slow),
        _tool("joke", ("joke",), handler=_slow),
    ], budget=ExecutionBudget(max_wall_s=0.05))
    run = loop.run("tell me the time and tell me a joke")
    assert run.status == "budget_exceeded"
    assert "wall-clock budget" in run.clarification
    assert len(run.steps) == 1  # the second step never ran


def test_call_budget_blocks_a_retry() -> None:
    calls = {"n": 0}

    def _flaky(ctx, query):
        calls["n"] += 1
        raise RuntimeError("blip")

    loop = _loop([_tool("time", ("time",), handler=_flaky)],
                 budget=ExecutionBudget(max_tool_calls=1))
    run = loop.run("what is the time")
    assert run.status == "budget_exceeded"
    assert "tool-call budget" in run.clarification
    assert calls["n"] == 1  # the retry was refused, not run


def test_budget_survives_pause_and_resume() -> None:
    loop = _loop(_three_tools(),
                 budget=ExecutionBudget(max_tool_calls=2))

    def _pausing_joke(ctx, query):
        loop.pause()
        ctx.say("joke done")

    loop.tools[1] = _tool("joke", ("joke",), handler=_pausing_joke)
    run = loop.run(THREE_STEPS)
    assert run.status == "paused"
    assert [s.tool for s in run.steps] == ["time", "joke"]
    resumed = loop.resume_run(run)
    # The resume did NOT reset the call count: 2 calls were spent,
    # the third step would be the third call, over the budget.
    assert resumed.status == "budget_exceeded"
    assert "tool-call budget" in resumed.clarification
    assert [s.tool for s in resumed.steps] == ["time", "joke"]


def test_explicitly_unlimited_budget_runs_normally() -> None:
    loop = _loop(_three_tools(),
                 budget=ExecutionBudget(None, None, None))
    run = loop.run(THREE_STEPS)
    assert run.status == "done"
    assert len(run.steps) == 3


def test_default_budget_allows_a_normal_run() -> None:
    loop = _loop(_three_tools())
    run = loop.run(THREE_STEPS)
    assert run.status == "done"
    assert len(run.steps) == 3
