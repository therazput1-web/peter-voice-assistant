"""Permission boundaries (PETER 5.0 Section 10, item 10.26).

The boundaries are formalised in ``docs/permission-boundaries.md``;
these tests enforce them in code, so a registry change, a
function-calling change, or a doc edit that drifts from the other
two fails here instead of silently widening what Peter may do.

- The registry holds exactly 79 tools with valid permissions.
- The sensitive set is exactly the five tools the doc names; a
  new sensitive tool fails until the doc and the gates cover it.
- ``Tool.read_only`` matches the permission sets for every tool.
- The function-calling table (34 tools) agrees with the registry
  on what is consequential, tool by tool, including the two
  deliberate read-view exceptions.
- The doc lists every sensitive tool and every forbidden rule.
"""

import importlib
import os
import pkgutil

from peter.function_calling import TOOLS as FC_TOOLS
from peter.function_calling import is_consequential
from peter.tools import registry
from peter.tools.registry import PERMISSIONS

#: The sensitive tools, exactly as documented in
#: docs/permission-boundaries.md. A new sensitive tool must be
#: added here, in the doc, and behind the PIN gates — together.
SENSITIVE_TOOLS = {
    "call", "device_control", "pairing", "screen_control",
    "sms_autopilot",
}

#: Function-calling tool -> (registry tool, expected consequential).
#: Most pairs agree mechanically with ``Tool.read_only``; the two
#: read VIEW exceptions are marked False even though their registry
#: counterparts are not read-only (a read of a write tool is still
#: a read).
FC_TO_REGISTRY = {
    "set_timer": ("timer", True),
    "set_alarm": ("alarm", True),
    "add_expense": ("expenses", True),
    "get_expenses_today": ("expenses", False),
    "remember": ("remember", True),
    "weather": ("weather", False),
    "search_notes": ("search_notes", False),
    "add_reminder": ("schedule_reminder", True),
    "get_time": ("time", False),
    "get_date": ("date", False),
    "tell_joke": ("joke", False),
    "get_news": ("news", False),
    "get_quote": ("quote", False),
    "wiki_search": ("wiki", False),
    "add_deadline": ("deadline_add", True),
    "list_deadlines": ("deadlines_list", False),
    "add_habit": ("habit_add", True),
    "list_habits": ("habits_list", False),
    "mark_habit_done": ("habit_add", True),
    "take_note": ("take_note", True),
    "get_diary": ("diary", False),
    "start_quiz": ("quiz", False),
    "convert_units": ("convert", False),
    "translate_text": ("translate", False),
    "get_cricket_score": ("cricket", False),
    "get_train_status": ("train", False),
    "get_pnr_status": ("train", False),
    "open_file": ("open_file", False),
    "set_brightness": ("brightness", True),
    "get_system_status": ("system_status", False),
    "get_wifi_status": ("wifi", False),
    "get_calendar_events": ("calendar", False),
    "create_calendar_event": ("calendar", True),
    "call_contact": ("call", True),
}

#: Read-view exceptions: consequential=False although the registry
#: counterpart is not read-only.
READ_VIEW_EXCEPTIONS = {"get_expenses_today", "get_calendar_events"}


def _load_registry() -> None:
    import peter.tools as pkg

    for module in pkgutil.iter_modules(pkg.__path__):
        importlib.import_module(f"peter.tools.{module.name}")


def _doc_text() -> str:
    path = os.path.join(os.path.dirname(__file__), "..", "docs",
                        "permission-boundaries.md")
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def test_registry_holds_79_tools_with_valid_permissions() -> None:
    _load_registry()
    tools = registry.all_tools()
    assert len(tools) == 79
    names = [t.name for t in tools]
    assert len(names) == len(set(names))
    for tool in tools:
        assert tool.permissions, f"{tool.name} declares no permissions"
        for permission in tool.permissions:
            assert permission in PERMISSIONS, (
                f"{tool.name} declares unknown permission "
                f"{permission!r}")


def test_sensitive_tools_are_exactly_the_documented_set() -> None:
    _load_registry()
    found = {t.name for t in registry.all_tools()
             if "sensitive" in t.permissions}
    assert found == SENSITIVE_TOOLS


def test_read_only_matches_permissions_for_every_tool() -> None:
    _load_registry()
    for tool in registry.all_tools():
        expected = not ({"write", "execute", "sensitive"}
                        & set(tool.permissions))
        assert tool.read_only is expected, (
            f"{tool.name}: read_only={tool.read_only} but permissions="
            f"{tool.permissions}")


def test_function_calling_agrees_with_registry() -> None:
    _load_registry()
    assert len(FC_TOOLS) == 34
    assert set(FC_TOOLS) == set(FC_TO_REGISTRY)
    for fc_name, (registry_name, expected) in FC_TO_REGISTRY.items():
        tool = registry.get_tool(registry_name)
        assert tool is not None, f"registry tool missing: {registry_name}"
        assert is_consequential(fc_name) is expected, (
            f"{fc_name}: consequential={is_consequential(fc_name)} "
            f"but documented {expected}")
        if fc_name not in READ_VIEW_EXCEPTIONS:
            assert (not tool.read_only) is expected, (
                f"{fc_name} vs {registry_name}: registry read_only="
                f"{tool.read_only} disagrees with consequential="
                f"{expected}")


def test_doc_lists_every_sensitive_tool() -> None:
    doc = _doc_text()
    for name in SENSITIVE_TOOLS:
        assert f"`{name}`" in doc, f"sensitive tool {name} missing from doc"


def test_doc_states_the_forbidden_rules() -> None:
    doc = _doc_text()
    for phrase in (
            "auto-approve",
            "never sees the PIN",
            "no\n  auto-approve mode",
            "deliberately absent",
            "double confirmation",
            "grounding check",
    ):
        assert phrase in doc, f"forbidden rule missing from doc: {phrase!r}"


def test_doc_tool_counts_match_registry() -> None:
    """The per-category counts in the doc match the live registry."""
    _load_registry()
    doc = _doc_text()
    tools = registry.all_tools()
    assert "79 tools" in doc
    by_perms = {}
    for tool in tools:
        by_perms.setdefault(tuple(sorted(tool.permissions)), []).append(tool)
    assert len(by_perms[("read",)]) == 38
    assert len(by_perms[("network", "read")]) == 12
    assert len(by_perms[("read", "write")]) == 17
    assert "(38)" in doc and "(12)" in doc and "(17)" in doc
