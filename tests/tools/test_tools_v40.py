"""Declarative tool registry, Phase 5 (1D.1–1D.5, 3D.21–3D.28) + Phase 7: 76 tools.

Every tool declares a schema (name, description, keywords, examples,
permissions) and a handler. The router scores them; the agent loop
executes them; the GBNF grammar lists them.
"""

from peter.gbnf import generate
from peter.router import route
from peter.tools import all_tools
from peter.tools.registry import PERMISSIONS


def test_registry_has_76_tools() -> None:
    assert len(all_tools()) == 77


def test_every_tool_has_schema_and_handler() -> None:
    names = set()
    for tool in all_tools():
        assert tool.name not in names, f"duplicate tool: {tool.name}"
        names.add(tool.name)
        assert tool.description
        assert tool.keywords
        assert tool.examples
        assert tool.handler is not None
        for permission in tool.permissions:
            assert permission in PERMISSIONS
        schema = tool.schema()
        assert schema["name"] == tool.name
        # P2 item 42: "execute" counts exactly like "write" — a tool
        # that runs an external program is never read-only, even
        # when it stores nothing itself.
        assert schema["read_only"] == (
            "write" not in tool.permissions
            and "execute" not in tool.permissions
            and "sensitive" not in tool.permissions
        )


def test_write_tools_need_confirmation_semantics() -> None:
    from peter.tools import get_tool

    assert get_tool("remember").read_only is False
    assert get_tool("expenses").read_only is False
    assert get_tool("call").read_only is False  # sensitive
    assert get_tool("time").read_only is True
    assert get_tool("weather").read_only is True


def test_router_routes_new_tools() -> None:
    cases = {
        "set a timer for 5 minutes": "timer",
        "set an alarm for 6:30": "alarm",
        "latest news": "news",
        "convert 5 km to miles": "convert",
        "meaning of serendipity": "dictionary",
        "motivate me": "quote",
        "open file report": "open_file",
        "remember that my favourite colour is blue": "remember",
        "what do you remember": "recall",
        "what can you do": "help",
        "show my history": "history",
        "show my reminders": "reminders",
        "check my internet speed": "speed_test",
        "directions to Delhi": "directions",
        "translate bonjour to Hindi": "translate",
        "cricket score": "cricket",
        "which wifi am i on": "wifi",
        "search my notes for DBMS": "search_notes",
        "100 rupees kharcha chai": "expenses",
        "assignment DBMS 10 December yaad rakhna": "deadline_add",
        "my deadlines": "deadlines_list",
        "my habits": "habits_list",
        "aaj ka diary": "diary",
        "quiz": "quiz",
        "call mom": "call",
        "system status": "system_status",
        "take a note buy milk": "take_note",
        "morning briefing": "morning_briefing",
        "train status": "train",
        "create html page shopping list": "coding",
        "make a pdf notes": "coding",
    }
    for query, expected in cases.items():
        result = route(query)
        assert result.tool is not None, f"no route for {query!r}"
        assert result.tool.name == expected, (
            f"{query!r}: got {result.tool.name}, want {expected}"
        )


def test_gbnf_lists_every_tool() -> None:
    grammar = generate()
    for tool in all_tools():
        assert f'"{tool.name}"' in grammar
