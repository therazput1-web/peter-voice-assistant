"""Distinct ``execute`` permission (Phase 4.1, P2 item 42).

``execute`` (runs an external program / drives another app or the
OS) is a separate token from ``write`` (changes Peter's own stored
state) and from ``sensitive`` (needs PIN + confirm). All three
enforcement points read the single ``Tool.read_only`` property, so
an execute-only tool is proposed — never run — by the agent loop
exactly like a write tool.
"""

from peter.agent import AgentLoop
from peter.tools import get_tool
from peter.tools.registry import PERMISSIONS, Tool


class FakeCtx:
    """Minimal ctx: records what handlers say."""

    def __init__(self):
        self.said: list[str] = []

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key + (f" {kwargs}" if kwargs else "")


def _tool(name, keywords, permissions=("read",), handler=None):
    def _default(ctx, query):
        ctx.say(f"{name} done for {query}")

    return Tool(name=name, description=f"{name} tool", keywords=keywords,
                permissions=permissions, handler=handler or _default)


def test_execute_is_a_declared_permission() -> None:
    assert "execute" in PERMISSIONS
    assert PERMISSIONS == ("read", "write", "execute", "network",
                           "sensitive")


def test_unknown_permission_still_rejected() -> None:
    try:
        Tool(name="bad", description="bad", keywords=("bad",),
             permissions=("fly",))
    except ValueError as exc:
        assert "unknown permission" in str(exc)
    else:  # pragma: no cover - the constructor must raise
        raise AssertionError("unknown permission was accepted")


def test_execute_only_tool_is_not_read_only() -> None:
    tool = _tool("run_diag", ("run diag",), permissions=("read", "execute"))
    assert tool.read_only is False
    assert tool.schema()["read_only"] is False


def test_read_only_tool_stays_read_only() -> None:
    assert _tool("time", ("time",)).read_only is True
    network_read = _tool("weather", ("weather",),
                         permissions=("read", "network"))
    assert network_read.read_only is True


def test_execution_tools_declare_execute() -> None:
    # Each already declared "write", so behaviour for them is
    # unchanged — the tag names the execution risk that was already
    # gated. Evidence: coding.terminal_run (subprocess, allow-list),
    # desktop control (launch/kill), browser automation (drives a
    # browser).
    assert "execute" in get_tool("coding").permissions
    assert "execute" in get_tool("desktop_control").permissions
    assert "execute" in get_tool("browser_automation").permissions


def test_write_only_code_tool_is_not_tagged_execute() -> None:
    # coding_agent writes code but never executes it (its own
    # docstring); tagging it would be a lie.
    assert "execute" not in get_tool("coding_agent").permissions


def test_execute_tool_needs_confirmation_in_agent_loop() -> None:
    ctx = FakeCtx()
    calls = []

    def _run(ctx, query):
        calls.append(query)
        ctx.say("ran it")

    loop = AgentLoop(ctx=ctx, tools=[_tool(
        "run_diag", ("run diag",), permissions=("read", "execute"),
        handler=_run)])
    run = loop.run("run diag")
    assert run.status == "awaiting_confirmation"
    assert run.proposal["tool"] == "run_diag"
    assert calls == []  # nothing executed yet


def test_execute_tool_runs_after_confirmation() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[_tool(
        "run_diag", ("run diag",), permissions=("read", "execute"))],
        auto_confirm=True)
    run = loop.run("run diag")
    assert run.status == "done"
    assert run.steps[0].status == "done"
    assert ctx.said
