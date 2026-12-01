"""Tests for the confidence-based router (F1.9) and tool registry (F1.10)."""

from peter.router import route
from peter.tools import all_tools, get_tool
from peter.tools.registry import Tool


def test_all_builtin_tools_registered_with_schemas() -> None:
    tools = all_tools()
    assert {t.name for t in tools} >= {
        "time", "date", "weather", "joke", "hello", "stop",
        "introduce", "about_user", "wiki",
    }
    for tool in tools:
        schema = tool.schema()
        assert schema["name"] and schema["description"] and schema["keywords"]
        assert schema["permissions"]
        assert tool.handler is not None


def test_tool_permissions_declared() -> None:
    assert get_tool("time").read_only is True
    assert get_tool("time").permissions == ("read",)
    assert "network" in get_tool("weather").permissions
    assert "network" in get_tool("wiki").permissions


def test_route_time_beats_wiki_on_time_question() -> None:
    result = route("what is the time")
    assert result.tool is not None and result.tool.name == "time"
    assert result.confidence >= 0.9
    assert not result.ambiguous


def test_route_single_word_still_confident() -> None:
    assert route("time").tool.name == "time"
    assert route("weather in Delhi").tool.name == "weather"
    assert route("tell me a joke").tool.name == "joke"


def test_route_unknown_returns_no_tool() -> None:
    result = route("blablabla nothing here")
    assert result.tool is None
    assert result.confidence == 0.0


def test_route_ambiguous_falls_back_to_legacy() -> None:
    # "what is my name" matches about_user ("my name") and wiki
    # ("what is") at the same confidence — the router must not guess.
    result = route("what is my name")
    assert result.ambiguous
    assert result.tool is None


def test_route_phrase_match_beats_single_word_tie() -> None:
    # Phase 3: "generate file hello.py" — coding_agent matched the
    # phrase "generate file", hello matched the bare word "hello"
    # inside the filename. The phrase wins; it is not ambiguous.
    result = route("generate file hello.py")
    assert not result.ambiguous
    assert result.tool is not None and result.tool.name == "coding_agent"


def test_route_empty_query() -> None:
    assert route("").tool is None
    assert route("   ").tool is None


def test_router_scores_new_keyword_without_shadowing(tmp_path=None) -> None:
    # A new tool with a shared word must not silently win by order:
    # the more specific phrase wins on score.
    tools = [
        Tool(name="a", description="a", keywords=("open",),
             handler=lambda c, q: None),
        Tool(name="b", description="b",
             keywords=("open youtube", "youtube"),
             handler=lambda c, q: None),
    ]
    assert route("open youtube", tools=tools).tool.name == "b"
    assert route("open", tools=tools).tool.name == "a"


def test_assistant_routes_time_through_new_router(tmp_path, capsys) -> None:
    from peter.assistant import Assistant
    from peter.config import Config

    assistant = Assistant(Config.load(None), project_root=".", text_mode=True)
    assistant.handle("what is the time")
    out = capsys.readouterr().out
    assert "Peter:" in out
    assert assistant._last_route is not None
    assert assistant._last_route.tool.name == "time"
