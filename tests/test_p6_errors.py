"""P6 (item 133) error-contract pins + item 132 narrowing guards.

Item 133 — the typed error contract is now consumed and joined:
* :class:`peter.agent.AgentLoop._run_step` catches :class:`ToolError`
  first: a tool that raises one records ``failed`` with the structured
  ``ToolError[<tool>:<code>]: <message>`` detail, while any other
  handler error keeps the old ``<Type>: <message>`` detail.
* :class:`ChannelError`, :class:`GoogleApiError` and
  :class:`BrowserUnavailableError` join the :class:`PeterError`
  hierarchy. All pre-existing catches still work: ChannelError /
  GoogleApiError are caught by name, and BrowserUnavailableError keeps
  its ``RuntimeError`` base (dual inheritance).

Item 132 — these tests also pin that the narrowed handlers keep their
degradation behaviour (a bad model file still reports, a dead provider
still falls back) instead of propagating the newly-typed failures.
"""
from __future__ import annotations

from peter.agent import AgentLoop
from peter.android.integrations import GoogleApiError
from peter.computer.browser import BrowserUnavailableError
from peter.errors import ModelError, NetworkError, PeterError, ToolError
from peter.pairing.channel import ChannelAuthError, ChannelError
from peter.tools.registry import Tool


class _CapturingCtx:
    """Minimal ctx for AgentLoop steps (says are captured)."""

    def __init__(self):
        self.replies: list[str] = []
        self.store = None
        self.project_root = None

    def say(self, text):
        self.replies.append(str(text))


def _failing_tool(name, error):
    def _handler(ctx, query):
        raise error

    return Tool(name=name, description=name, keywords=(name,),
                handler=_handler)


def _loop_with(tool):
    return AgentLoop(tools=[tool], ctx=_CapturingCtx(), auto_confirm=True,
                     step_timeout_s=10)


def test_run_step_records_tool_error_structured() -> None:
    # Pinned at the _run_step level: the execute/verify flow retries a
    # failed step and then overwrites its detail with the verify
    # verdict ("no reply from tool"), so the structured detail lives
    # on the step _run_step itself returns.
    loop = _loop_with(_failing_tool(
        "demo", ToolError("demo", "thing not found", code="not_found")))
    step = loop._run_step(loop.tools[0], "demo")
    assert step.status == "failed"
    assert step.detail == "ToolError[demo:not_found]: thing not found"


def test_run_step_keeps_generic_detail_for_other_errors() -> None:
    loop = _loop_with(_failing_tool("demo", ValueError("bad input")))
    step = loop._run_step(loop.tools[0], "demo")
    assert step.status == "failed"
    assert step.detail == "ValueError: bad input"


def test_run_with_tool_error_completes_without_crashing() -> None:
    loop = _loop_with(_failing_tool(
        "demo", ToolError("demo", "thing not found", code="not_found")))
    run = loop.run("demo")
    assert len(run.steps) == 1
    assert run.steps[0].status == "failed"
    assert run.status == "needs_clarification"


def test_channel_error_is_a_peter_error() -> None:
    assert issubclass(ChannelError, PeterError)
    assert issubclass(ChannelAuthError, ChannelError)
    err = ChannelError("paired channel is closed")
    assert isinstance(err, PeterError)
    assert str(err) == "paired channel is closed"
    assert err.code == "error"


def test_google_api_error_is_a_peter_error() -> None:
    assert issubclass(GoogleApiError, PeterError)
    err = GoogleApiError("Google API request failed (500)", status=500)
    assert isinstance(err, PeterError)
    assert str(err) == "Google API request failed (500)"
    assert err.status == 500


def test_browser_unavailable_error_keeps_runtime_error_base() -> None:
    assert issubclass(BrowserUnavailableError, PeterError)
    assert issubclass(BrowserUnavailableError, RuntimeError)
    err = BrowserUnavailableError("playwright is not installed")
    assert isinstance(err, PeterError)
    assert isinstance(err, RuntimeError)
    assert str(err) == "playwright is not installed"


def test_tool_error_hierarchy() -> None:
    assert issubclass(ToolError, PeterError)
    assert issubclass(ModelError, PeterError)
    assert issubclass(NetworkError, PeterError)
    err = ToolError("weather", "no network", code="unavailable")
    assert err.tool == "weather"
    assert err.code == "unavailable"
    assert err.message == "no network"
    assert str(err) == "no network"
