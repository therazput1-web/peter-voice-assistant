"""PETER 5.0 Section 10, item 10.21 — zero-trust tool execution.

No tool call is trusted implicitly: every call is checked against
an explicit permission (``peter/zero_trust.py``) before it runs —
an allow-list per context (default-deny), a confirmation gate for
``write`` / ``execute`` / ``sensitive`` tools, and argument
validation (JSON object of scalars, size caps). A call without
permission is refused and logged, never executed. The check runs
after the agent loop's own confirmation / PIN gates and after a
workflow's dependency / condition gates, never instead of them.
"""

import pytest

from peter.agent import AgentLoop
from peter.tools.registry import Tool
from peter.workflows import WorkflowRunner
from peter.zero_trust import (
    ZeroTrustGate,
    ZeroTrustPolicy,
)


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


def _gate(allowed, **policy_kwargs):
    return ZeroTrustGate(ZeroTrustPolicy(
        allowed_tools=frozenset(allowed), **policy_kwargs))


# --- the gate itself --------------------------------------------------------


def test_default_deny_allows_nothing() -> None:
    gate = ZeroTrustGate()
    allowed, reason = gate.check(_tool("time", ("time",)), {},
                                 context="agent")
    assert allowed is False
    assert "not permitted" in reason
    assert gate.refusals[0]["tool"] == "time"
    assert gate.refusals[0]["context"] == "agent"
    # The refusal record carries arg KEYS, never arg values.
    assert "arg_keys" in gate.refusals[0]
    assert "values" not in str(gate.refusals[0])


def test_allowed_tool_passes_and_unknown_tool_is_refused() -> None:
    gate = _gate({"time", "date"})
    assert gate.check(_tool("time", ("time",)), {})[0] is True
    assert gate.check(_tool("joke", ("joke",)), {})[0] is False
    assert gate.check("definitely_not_a_tool", {})[0] is False
    # A tool name resolves through the registry too.
    assert gate.check("time", {})[0] is True
    assert gate.check("date", {})[0] is True


def test_write_tool_needs_confirmation() -> None:
    gate = _gate({"delete_note"})
    write = _tool("delete_note", ("delete",), ("write",))
    assert gate.check(write, {}, confirmed=False)[0] is False
    assert gate.check(write, {}, confirmed=True)[0] is True
    # Read tools never need confirmation.
    gate = _gate({"time"})
    assert gate.check(_tool("time", ("time",)), {},
                      confirmed=False)[0] is True
    # execute / sensitive behave the same way.
    gate = _gate({"run_command", "open_file"})
    assert gate.check(_tool("run_command", ("run",), ("execute",)),
                      {}, confirmed=False)[0] is False
    assert gate.check(_tool("open_file", ("open",), ("sensitive",)),
                      {}, confirmed=False)[0] is False
    assert gate.check(_tool("open_file", ("open",), ("sensitive",)),
                      {}, confirmed=True)[0] is True


def test_bad_arguments_are_refused() -> None:
    gate = _gate({"time"})
    time_tool = _tool("time", ("time",))
    assert gate.check(time_tool, ["not", "a", "dict"])[0] is False
    assert gate.check(time_tool, {"data": {1, 2, 3}})[0] is False
    assert gate.check(time_tool, {1: "non-str key"})[0] is False
    assert gate.check(time_tool, {"__private": "x"})[0] is False
    assert gate.check(time_tool, {"text": "x" * 10001})[0] is False
    assert gate.check(time_tool, {"a": {"b": {"c": {"d": "too deep"}}}},
                      )[0] is False
    assert gate.check(time_tool, {"ok": "small", "num": 3})[0] is True
    # The whole args object has a size cap too.
    big = {f"k{i}": "v" * 100 for i in range(1000)}
    assert gate.check(time_tool, big)[0] is False


def test_policy_rejects_invalid_caps() -> None:
    with pytest.raises(ValueError):
        ZeroTrustPolicy(max_arg_chars=0)
    with pytest.raises(ValueError):
        ZeroTrustPolicy(max_args_bytes=-1)


# --- the agent loop ---------------------------------------------------------


def test_loop_refuses_a_tool_that_is_not_permitted() -> None:
    calls = {"joke": 0}

    def _joke(ctx, query):
        calls["joke"] += 1
        ctx.say("a joke")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",), handler=_joke),
    ], auto_confirm=True, zero_trust=_gate({"time"}))
    run = loop.run("what is the time")
    assert run.status == "done"
    run = loop.run("tell me a joke")
    assert run.status == "failed"
    assert "zero-trust" in run.clarification
    assert "not permitted" in run.clarification
    assert calls["joke"] == 0  # never executed
    assert run.steps[0].status == "failed"
    assert "zero-trust refusal" in run.steps[0].detail


def test_loop_parallel_path_falls_back_on_refusal() -> None:
    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
    ], auto_confirm=True, zero_trust=_gate({"time"}))
    run = loop.run_parallel("tell me the time and tell me a joke")
    assert run.status == "failed"
    assert "zero-trust" in run.clarification
    assert run.steps[0].tool == "time"
    assert run.steps[0].status == "done"


def test_loop_confirmation_gate_still_runs_first() -> None:
    # A write tool the gate ALLOWS still stops at awaiting_confirmation
    # when it is not confirmed — the zero-trust check never weakens it.
    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("delete_note", ("delete",), ("write",)),
    ], auto_confirm=False, zero_trust=_gate({"delete_note"}))
    run = loop.run("delete the note")
    assert run.status == "awaiting_confirmation"
    # ... and runs once confirmed.
    loop2 = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("delete_note", ("delete",), ("write",)),
    ], auto_confirm=True, zero_trust=_gate({"delete_note"}))
    assert loop2.run("delete the note").status == "done"


def test_loop_pin_gate_still_runs_first() -> None:
    # A sensitive tool the gate allows, with a locked PIN, stops at
    # awaiting_pin — the PIN gate fires before the zero-trust check.
    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("open_file", ("open",), ("sensitive",)),
    ], auto_confirm=True, zero_trust=_gate({"open_file"}))
    loop.pin_gate = lambda: (False, "PIN locked")
    run = loop.run("open the file")
    assert run.status == "awaiting_pin"
    assert run.steps[0].status == "proposed"


# --- workflows --------------------------------------------------------------


def _workflow_runner(tmp_path, monkeypatch, calls):
    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_WORKFLOW_RUNS_FILE",
                       str(tmp_path / "runs.json"))

    def call_tool(name, args, ctx):
        calls.append(name)
        return f"{name} replied"

    return call_tool


def test_workflow_refused_step_blocks_dependents(tmp_path, monkeypatch) -> None:
    calls = []
    call_tool = _workflow_runner(tmp_path, monkeypatch, calls)
    runner = WorkflowRunner(call_tool=call_tool,
                            zero_trust=_gate({"hello"}))
    data = {"name": "zt-wf", "description": "", "steps": [
        {"tool": "hello", "args": {}, "label": "greet"},
        {"tool": "time", "args": {}, "label": "clock"},
        {"tool": "date", "args": {}, "label": "calendar",
         "depends_on": ["clock"]},
    ]}
    record = runner.run(data, confirmed=True)
    assert record["status"] == "failed"
    statuses = {s["tool"]: s["status"] for s in record["steps"]}
    assert statuses == {"hello": "done", "time": "refused",
                        "date": "blocked"}
    assert calls == ["hello"]  # refused and blocked steps never ran
    time_step = next(s for s in record["steps"] if s["tool"] == "time")
    assert "zero-trust refusal" in time_step["reason"]


def test_workflow_refuses_bad_arguments(tmp_path, monkeypatch) -> None:
    calls = []
    call_tool = _workflow_runner(tmp_path, monkeypatch, calls)
    runner = WorkflowRunner(call_tool=call_tool,
                            zero_trust=_gate({"hello"}))
    data = {"name": "zt-args", "description": "", "steps": [
        {"tool": "hello", "args": {"text": "x" * 10001}},
    ]}
    record = runner.run(data, confirmed=True)
    assert record["status"] == "failed"
    assert record["steps"][0]["status"] == "refused"
    assert calls == []
