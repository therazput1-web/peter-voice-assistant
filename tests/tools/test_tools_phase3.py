"""Phase 3 computer tools in the registry (3B.6–3B.12).

The seven new tools are registered, route from natural queries,
and behave honestly headless. The agent loop verifies computer
steps against real state (3B.12) and asks for clarification when a
step cannot be verified.
"""

from __future__ import annotations

import pytest

from peter.agent import AgentLoop
from peter.router import route
from peter.tools import all_tools, get_tool


class _Ctx:
    def __init__(self):
        self.replies: list[str] = []

    def say(self, text: str) -> None:
        self.replies.append(str(text))


def test_registry_has_50_tools() -> None:
    assert len(all_tools()) == 77
    for name in ("desktop", "desktop_control", "browser_automation",
                 "file_intelligence", "coding_agent", "vision",
                 "automation"):
        assert get_tool(name) is not None


def test_computer_tool_permissions() -> None:
    assert get_tool("desktop").read_only is True
    assert get_tool("file_intelligence").read_only is True
    assert get_tool("vision").read_only is True
    assert get_tool("desktop_control").read_only is False
    assert get_tool("coding_agent").read_only is False
    assert get_tool("automation").read_only is False
    assert "network" in get_tool("browser_automation").permissions


@pytest.mark.parametrize("query,tool", [
    ("list windows", "desktop"),
    ("desktop status", "desktop"),
    ("focus window notes", "desktop_control"),
    ("launch firefox", "desktop_control"),
    ("browser open example.com", "browser_automation"),
    ("browser read", "browser_automation"),
    ("search files for notes", "file_intelligence"),
    ("find duplicates", "file_intelligence"),
    ("generate file hello.py", "coding_agent"),
    ("run tests", "coding_agent"),
    ("describe screen", "vision"),
    ("propose actions for open my notes", "vision"),
    ("list tasks", "automation"),
    ("replay task morning", "automation"),
])
def test_router_routes_computer_tools(query, tool) -> None:
    result = route(query)
    assert result.tool is not None, f"no tool routed for {query!r}"
    assert result.tool.name == tool, (
        f"{query!r} routed to {result.tool.name}, expected {tool}")


def test_desktop_tool_reports_headless_honestly(monkeypatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    ctx = _Ctx()
    get_tool("desktop").handler(ctx, "list windows")
    assert ctx.replies
    assert "not available" in ctx.replies[0]


def test_vision_tool_describes_headless_screen(monkeypatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    ctx = _Ctx()
    get_tool("vision").handler(ctx, "describe screen")
    assert ctx.replies
    assert "No window titles" in ctx.replies[0]


def test_file_intelligence_tool_searches_tmp_files(tmp_path, monkeypatch) -> None:
    files = tmp_path / "files"
    files.mkdir()
    (files / "todo.txt").write_text("Buy mangoes\nCall Alex\n",
                                    encoding="utf-8")
    monkeypatch.setenv("PETER_FILES_DIR", str(files))
    ctx = _Ctx()
    get_tool("file_intelligence").handler(ctx, "search files for todo")
    assert "todo.txt" in ctx.replies[0]
    ctx = _Ctx()
    get_tool("file_intelligence").handler(ctx, "find duplicates")
    assert "No duplicate" in ctx.replies[0]


def test_coding_agent_tool_generates_a_file(tmp_path, monkeypatch) -> None:
    files = tmp_path / "files"
    files.mkdir()
    monkeypatch.setenv("PETER_FILES_DIR", str(files))
    ctx = _Ctx()
    get_tool("coding_agent").handler(ctx, "generate file hello.py")
    assert "Generated" in ctx.replies[0]
    assert (files / "hello.py").exists()


def test_automation_tool_records_and_replays(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_AUTOMATIONS_FILE",
                       str(tmp_path / "automations.json"))
    ctx = _Ctx()
    get_tool("automation").handler(
        ctx, "record task morning with time: what is the time")
    assert "Recorded task 'morning'" in ctx.replies[0]
    ctx = _Ctx()
    get_tool("automation").handler(ctx, "list tasks")
    assert "morning (1 steps)" in ctx.replies[0]


def test_browser_tool_uses_mock_driver_when_forced(monkeypatch) -> None:
    import peter.tools.browser_automation as tool_module

    monkeypatch.setenv("PETER_BROWSER_DRIVER", "mock")
    tool_module._DRIVER = None
    ctx = _Ctx()
    get_tool("browser_automation").handler(ctx, "browser open example.com")
    assert "Opened https://example.com" in ctx.replies[0]
    tool_module._reset_driver()


def test_agent_loop_verifies_coding_agent_step(tmp_path, monkeypatch) -> None:
    files = tmp_path / "files"
    files.mkdir()
    monkeypatch.setenv("PETER_FILES_DIR", str(files))
    ctx = _Ctx()
    loop = AgentLoop(ctx=ctx, auto_confirm=True)
    run = loop.run("generate file hello.py")
    assert run.status == "done"
    assert run.steps and run.steps[0].verified is True
    assert (files / "hello.py").exists()


def test_agent_loop_clarifies_when_desktop_step_cannot_verify(
        monkeypatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    ctx = _Ctx()
    loop = AgentLoop(ctx=ctx, auto_confirm=True)
    run = loop.run("focus window notes")
    # Headless: the step fails verification, is retried once, then
    # the loop clarifies instead of claiming success.
    assert run.status == "needs_clarification"
    assert all(s.verified is False for s in run.steps)
    assert "did not work" in run.clarification


def test_agent_loop_does_not_verify_honest_unavailable_reply(
        monkeypatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    ctx = _Ctx()
    loop = AgentLoop(ctx=ctx, auto_confirm=True)
    run = loop.run("list windows")
    # The tool answered honestly ("I can't list windows"), but the
    # step did not do what was asked — it must not verify as done.
    assert run.status == "needs_clarification"
    assert all(s.verified is False for s in run.steps)


def test_agent_loop_gates_write_computer_tools() -> None:
    ctx = _Ctx()
    loop = AgentLoop(ctx=ctx, auto_confirm=False)
    run = loop.run("generate file hello.py")
    assert run.status == "awaiting_confirmation"
    assert run.proposal and run.proposal["tool"] == "coding_agent"
