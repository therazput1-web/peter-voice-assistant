"""P3 items 69–70 — wider function calling: grouped prompt + validator.

Item 69: the registry has 77 tools with schemas but the shipped LLM
prompt only offers 6. The grouped prompt
(:func:`peter.function_calling.build_grouped_tool_prompt`) lists
tools by intent with a one-line description each plus
disambiguation rules, so wider sets can be probed honestly.

Item 70: 90%+ tool-selection accuracy on the reproducible benchmark
(``scripts/probe_tools_v40.py``, real Qwen2.5-1.5B, temp 0.0).
Measured numbers live in the probe report
(``evals/reports/tools-2026-12-01.json``) and in the tracker — not
here. These tests pin the prompt builder and the validator
normalisation only; everything runs against literals, no model,
no network.
"""

import pytest

from peter.function_calling import (
    GROUPED_TOOL_RULES,
    MULTI_TOOL_TOOLS,
    build_grouped_tool_prompt,
    build_multi_tool_prompt,
    validate_tool_call,
)


def test_grouped_prompt_lists_tools_by_group_with_descriptions() -> None:
    prompt = build_grouped_tool_prompt(
        ("set_timer", "set_alarm", "add_expense", "weather",
         "search_notes", "get_expenses_today")
    )
    assert prompt.startswith(
        "You are Peter, a voice assistant. You have these tools.")
    # Groups present, in intent order; each tool carries its
    # one-line description and its schema.
    assert "\nTime:\n" in prompt
    assert "\nMoney:\n" in prompt
    assert "\nInformation:\n" in prompt
    assert "- set_timer (countdown in minutes from now): " in prompt
    assert "- set_alarm (wake-up alarm at a clock time): " in prompt
    assert "- weather (current weather in a city the user names): " in prompt
    assert "- get_expenses_today (how much money the user spent today): " in prompt
    # Groups with no listed tool are omitted entirely.
    assert "\nMemory:\n" not in prompt
    # No concrete example values (the v3.7.0 echo failure).
    assert '"amount": 100' not in prompt
    assert '"minutes": 5' not in prompt
    assert '"city": "Example City"' not in prompt


def test_grouped_prompt_includes_disambiguation_rules() -> None:
    prompt = build_grouped_tool_prompt(
        ("set_timer", "set_alarm", "get_expenses_today", "weather",
         "get_date", "get_quote")
    )
    assert "\nRules:\n" in prompt
    for rule in GROUPED_TOOL_RULES:
        assert rule in prompt
    # The timer/alarm and expenses/weather distinctions are stated.
    assert "never set_timer" in prompt
    assert "never weather" in prompt
    assert "favourite, not favorite" in prompt


def test_grouped_prompt_may_list_free_text_tools_for_probes() -> None:
    """Unlike the shipped builder, the grouped builder may list
    remember / add_reminder — probe configs need them, and a config
    ships only when it clears the >= 90% bar (probe, not this test)."""
    prompt = build_grouped_tool_prompt(
        ("set_timer", "remember", "add_reminder")
    )
    assert "- remember (remember a fact about the user): " in prompt
    assert "- add_reminder (remind the user at a clock time" in prompt
    assert "\nMemory:\n" in prompt


def test_grouped_prompt_rejects_unknown_tools() -> None:
    with pytest.raises(ValueError):
        build_grouped_tool_prompt(["send_money"])
    with pytest.raises(ValueError):
        build_grouped_tool_prompt(["set_timer", "no_such_tool"])


def test_grouped_prompt_covers_all_fourteen_probe_tools() -> None:
    tools = (
        "set_timer", "set_alarm", "add_expense", "weather",
        "search_notes", "get_expenses_today", "remember", "add_reminder",
        "get_time", "get_date", "tell_joke", "wiki_search",
        "get_news", "get_quote",
    )
    prompt = build_grouped_tool_prompt(tools)
    for name in tools:
        assert f"- {name} (" in prompt
    assert "\nTime:\n" in prompt and "\nMoney:\n" in prompt
    assert "\nMemory:\n" in prompt and "\nInformation:\n" in prompt


def test_shipped_prompt_is_the_grouped_thirty_four_tool_prompt() -> None:
    """The shipped set is the 34-tool D34 config (PETER 5.0 Phase 3
    task 3.6 — 14 original + 20 new; see
    ``evals/reports/tools-2026-12-02.json``) — remember /
    add_reminder are listed, and the prompt is the grouped one, not
    the v3.8.0 flat 6-tool prompt. The byte-identical pin lives in
    tests/test_v38a.py; this test asserts the shape here."""
    assert MULTI_TOOL_TOOLS == (
        "set_timer", "set_alarm", "add_expense", "weather",
        "search_notes", "get_expenses_today", "remember", "add_reminder",
        "get_time", "get_date", "tell_joke", "wiki_search",
        "get_news", "get_quote",
        "add_deadline", "list_deadlines", "add_habit", "list_habits",
        "mark_habit_done", "take_note", "get_diary", "start_quiz",
        "call_contact", "get_calendar_events", "create_calendar_event",
        "set_brightness", "open_file", "get_system_status",
        "get_wifi_status", "get_train_status", "get_pnr_status",
        "get_cricket_score", "convert_units", "translate_text",
    )
    assert len(MULTI_TOOL_TOOLS) == 34
    prompt = build_multi_tool_prompt()
    assert "\nTime:\n" in prompt and "\nRules:\n" in prompt
    assert "- remember (" in prompt
    assert "- add_reminder (" in prompt
    for group in ("Study", "Communication", "Device", "Travel",
                  "Utilities"):
        assert f"\n{group}:\n" in prompt, group
    for name in MULTI_TOOL_TOOLS:
        assert f"- {name} (" in prompt, name
    # Subsets still build (e.g. the old config-B trio).
    trio = build_multi_tool_prompt(["set_timer", "set_alarm", "add_expense"])
    assert "- set_timer (" in trio and "- weather (" not in trio
    with pytest.raises(ValueError):
        build_multi_tool_prompt(["send_money"])


def test_validate_british_spelling_normalisation() -> None:
    """The model Americanises the user's British spelling
    ("favourite" -> "favorite", measured 30 Nov 2026 probe). The
    validator recovers the user's own words — same class of fix as
    the shipped underscore normalisation."""
    assert validate_tool_call(
        {"action": "remember", "key": "favorite_color",
         "value": "blue"}) == (
        "remember", {"key": "favourite colour", "value": "blue"}, "")
    assert validate_tool_call(
        {"action": "remember", "key": "favorite food",
         "value": "pizza"}) == (
        "remember", {"key": "favourite food", "value": "pizza"}, "")
    assert validate_tool_call(
        {"action": "add_reminder", "text": "call mom",
         "time": "20:00"}) == (
        "add_reminder", {"text": "call mom", "time": "20:00"}, "")
    # Initial capital is preserved, not forced down.
    assert validate_tool_call(
        {"action": "remember", "key": "Favorite color",
         "value": "Blue"}) == (
        "remember", {"key": "Favourite colour", "value": "Blue"}, "")


def test_british_spelling_leaves_other_words_alone() -> None:
    """Only listed words are mapped; proper nouns, acronyms and
    ordinary words are untouched (case included)."""
    assert validate_tool_call(
        {"action": "weather", "city": "Example City"}) == (
        "weather", {"city": "Example City"}, "")
    assert validate_tool_call(
        {"action": "search_notes", "query": "DBMS"}) == (
        "search_notes", {"query": "DBMS"}, "")
    assert validate_tool_call(
        {"action": "wiki_search", "query": "APJ Abdul Kalam"}) == (
        "wiki_search", {"query": "APJ Abdul Kalam"}, "")
    assert validate_tool_call(
        {"action": "remember", "key": "exam date",
         "value": "15 December"}) == (
        "remember", {"key": "exam date", "value": "15 December"}, "")
    # Underscore normalisation still runs first, then spelling.
    assert validate_tool_call(
        {"action": "weather", "city": "New_Delhi"}) == (
        "weather", {"city": "New Delhi"}, "")


def test_grouped_prompt_schemas_match_shipped_schemas() -> None:
    """The grouped builder lists the same schemas as the shipped
    builder for the six shipped tools — same wording, same slots."""
    from peter.function_calling import GROUPED_TOOL_SCHEMAS

    grouped = build_grouped_tool_prompt(MULTI_TOOL_TOOLS)
    for name in MULTI_TOOL_TOOLS:
        assert GROUPED_TOOL_SCHEMAS[name] in grouped
