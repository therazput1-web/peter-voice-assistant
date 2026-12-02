"""Peter v3.8.0 — multi-tool function calling (Worker A) tests.

Everything here runs against fakes and literals — no model, no
network. Real-model numbers come from the probe reports. The
v3.8.0 numbers came from
``~/workspace/peter-v38-scratch/probe_multitool_v38.py`` and the
merged report ``json-probe-v38-multitool.json`` (120 attempts on
the real Qwen2.5-1.5B at temp 0.0): config F (6 tools) 18/18
value-exact, config B (3 tools) 18/18, config C (2 tools) 12/12 —
all three cleared the pre-declared >= 90% ship bar. The 8-tool
configs did not (A 21/27, D 14/18 with GBNF grammar, E 21/27).

P3 (Dec 2026, items 69–70) supersedes the 6-tool ship: the
grouped prompt (``build_grouped_tool_prompt``) measured
``evals/reports/tools-2026-12-01.json`` (120 attempts, real
Qwen2.5-1.5B, temp 0.0): F6 17/18, A8 23/24, C12 35/36, D14
42/42 — the shipped set is now the 14-tool D14 config. These
tests pin the shipped code to exactly what was probed: the prompt
text must be byte-identical to the measured one, the validator
must refuse tools outside the listed set, and text args must be
normalised the way the probe showed the model needs.

PETER 5.0 Phase 3 task 3.6 (Dec 2026) supersedes the 14-tool
ship: the grouped prompt now lists 34 tools (config D34,
``scripts/probe_tools_v50.py``,
``evals/reports/tools-2026-12-02.json``). The 14-tool D14 prompt
is kept above as the historical literal for the 1 Dec 2026
measurement; the shipped prompt is the 34-tool one.
"""

import json
import os
import sys

import pytest

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, REPO_ROOT)

from peter.function_calling import (  # noqa: E402
    MULTI_TOOL_SCHEMAS,
    MULTI_TOOL_TOOLS,
    build_multi_tool_prompt,
    parse_tool_call,
    validate_tool_call,
)
from peter.llm import LocalLLM  # noqa: E402

#: The shipped 14-tool grouped prompt, verbatim as probed (42/42
#: value-exact, config D14). Kept as a literal so the test does not
#: depend on the probe report being present — but it must stay
#: identical to the report's ``configs.D14.system_prompt``.
PROBED_F_PROMPT = (
    "You are Peter, a voice assistant. You have these tools. Reply "
    "with ONLY one JSON object, no other text. Choose the tool that "
    "fits the request and fill in its arguments.\n"
    "\nTime:\n"
    "- set_timer (countdown in minutes from now): "
    "{\"action\": \"set_timer\", \"minutes\": <number 1 to 600>}\n"
    "- set_alarm (wake-up alarm at a clock time): "
    "{\"action\": \"set_alarm\", \"time\": \"<HH:MM 24-hour>\"}\n"
    "- get_time (the current time): {\"action\": \"get_time\"}\n"
    "- get_date (today's date): {\"action\": \"get_date\"}\n"
    "\nMoney:\n"
    "- add_expense (record money the user spent): "
    "{\"action\": \"add_expense\", \"amount\": <number>, \"category\": "
    "\"<one of: food, transport, shopping, bills, entertainment, "
    "other>\"}\n"
    "- get_expenses_today (how much money the user spent today): "
    "{\"action\": \"get_expenses_today\"}\n"
    "\nMemory:\n"
    "- remember (remember a fact about the user): "
    "{\"action\": \"remember\", \"key\": \"<text>\", \"value\": \"<text>\"}\n"
    "- add_reminder (remind the user at a clock time to do "
    "something): {\"action\": \"add_reminder\", \"text\": \"<text>\", "
    "\"time\": \"<HH:MM 24-hour>\"}\n"
    "\nInformation:\n"
    "- weather (current weather in a city the user names): "
    "{\"action\": \"weather\", \"city\": \"<city name>\"}\n"
    "- search_notes (search the user's notes): "
    "{\"action\": \"search_notes\", \"query\": \"<text>\"}\n"
    "- wiki_search (look up what something is or who someone is): "
    "{\"action\": \"wiki_search\", \"query\": \"<text>\"}\n"
    "- get_news (the latest news headlines): {\"action\": \"get_news\"}\n"
    "- get_quote (a motivational quote): {\"action\": \"get_quote\"}\n"
    "- tell_joke (tell a joke): {\"action\": \"tell_joke\"}\n"
    "\nRules:\n"
    "- \"wake me\", \"alarm\" and \"jagao\" mean set_alarm (a clock "
    "time), never set_timer. A timer is a countdown in minutes "
    "from now.\n"
    "- \"aaj ka kharcha\", \"how much did I spend\" and \"kitna "
    "kharcha\" mean get_expenses_today, which takes no arguments "
    "— never weather.\n"
    "- \"aaj ka din\" means get_date. \"motivate me\" and \"inspire "
    "me\" mean get_quote, never a reminder and never a joke.\n"
    "- Copy text arguments EXACTLY as the user wrote them: the same "
    "words, the same spelling (favourite, not favorite), the same "
    "small letters. Never join words with underscores.\n"
    "- Hinglish words: kharcha = money spent, aaj = today, "
    "mausam = weather, batao = tell me, sunao = tell me."
)

REPORT_PATH = os.path.join(
    REPO_ROOT, "evals", "reports", "tools-2026-12-01.json",
)

#: The shipped 34-tool grouped prompt, verbatim as probed
#: (PETER 5.0 Phase 3 task 3.6, config D34 — see
#: ``evals/reports/tools-2026-12-02.json``). Kept as a literal so
#: the test does not depend on the probe report being present —
#: but it must stay identical to the report's
#: ``configs.D34.system_prompt``. Generated from
#: ``build_multi_tool_prompt()``; regenerate it (never hand-edit)
#: if the prompt ever changes, and re-probe.
PROBED_D34_PROMPT = (
    'You are Peter, a voice assistant. You have these tools. Reply with ONLY one JSON object, no other text. Choose the tool that fits the request and fill in its arguments.\n'
    '\n'
    'Time:\n'
    '- set_timer (countdown in minutes from now): {"action": "set_timer", "minutes": <number 1 to 600>}\n'
    '- set_alarm (wake-up alarm at a clock time): {"action": "set_alarm", "time": "<HH:MM 24-hour>"}\n'
    '- get_time (the current time): {"action": "get_time"}\n'
    '- get_date (today\'s date): {"action": "get_date"}\n'
    '\n'
    'Money:\n'
    '- add_expense (record money the user spent): {"action": "add_expense", "amount": <number>, "category": "<one of: food, transport, shopping, bills, entertainment, other>"}\n'
    '- get_expenses_today (how much money the user spent today): {"action": "get_expenses_today"}\n'
    '\n'
    'Memory:\n'
    '- remember (remember a fact about the user): {"action": "remember", "key": "<text>", "value": "<text>"}\n'
    '- add_reminder (remind the user at a clock time to do something): {"action": "add_reminder", "text": "<text>", "time": "<HH:MM 24-hour>"}\n'
    '\n'
    'Study:\n'
    '- add_deadline (add a deadline for an assignment or exam on a date): {"action": "add_deadline", "subject": "<text>", "date": "<YYYY-MM-DD date, or today, or tomorrow>"}\n'
    '- list_deadlines (show the user\'s upcoming deadlines): {"action": "list_deadlines"}\n'
    '- add_habit (add a new daily habit to track): {"action": "add_habit", "name": "<text>"}\n'
    '- list_habits (show the user\'s habits): {"action": "list_habits"}\n'
    '- mark_habit_done (mark a habit as done for today): {"action": "mark_habit_done", "name": "<text>"}\n'
    '- take_note (write down a short note): {"action": "take_note", "text": "<text>"}\n'
    '- get_diary (today\'s diary summary): {"action": "get_diary"}\n'
    '- start_quiz (start a quiz on a subject): {"action": "start_quiz", "subject": "<one of: python, dbms, networks, os, datastructures, cprogramming, environmentalscience, cybersecurityfundamentals, java, communicationskills, artificialintelligence, businessmathematicsstatistics, cloudcomputing, computerarchitecture, digitalelectronics, discretemathematics, softwareengineering, webtechnologies>"}\n'
    '\n'
    'Communication:\n'
    '- call_contact (call a contact by name): {"action": "call_contact", "name": "<contact name>"}\n'
    '- get_calendar_events (what is on the user\'s calendar): {"action": "get_calendar_events"}\n'
    '- create_calendar_event (add an event to the calendar on a date at a time): {"action": "create_calendar_event", "title": "<text>", "date": "<YYYY-MM-DD date, or today, or tomorrow>", "time": "<HH:MM 24-hour>"}\n'
    '\n'
    'Device:\n'
    '- set_brightness (set the screen brightness from 0 to 100): {"action": "set_brightness", "level": <number 0 to 100>}\n'
    '- open_file (open a file by its name): {"action": "open_file", "name": "<file name>"}\n'
    '- get_system_status (system status including battery): {"action": "get_system_status"}\n'
    '- get_wifi_status (which Wi-Fi network the device is on): {"action": "get_wifi_status"}\n'
    '\n'
    'Travel:\n'
    '- get_train_status (live running status of a train by its number): {"action": "get_train_status", "train_no": "<4-5 digit train number>", "date": "<YYYY-MM-DD date, or today, or tomorrow>"}\n'
    '- get_pnr_status (PNR status for a 10-digit PNR number): {"action": "get_pnr_status", "pnr": "<10 digit PNR number>"}\n'
    '\n'
    'Information:\n'
    '- weather (current weather in a city the user names): {"action": "weather", "city": "<city name>"}\n'
    '- search_notes (search the user\'s notes): {"action": "search_notes", "query": "<text>"}\n'
    '- wiki_search (look up what something is or who someone is): {"action": "wiki_search", "query": "<text>"}\n'
    '- get_news (the latest news headlines): {"action": "get_news"}\n'
    '- get_quote (a motivational quote): {"action": "get_quote"}\n'
    '- tell_joke (tell a joke): {"action": "tell_joke"}\n'
    '- get_cricket_score (the live cricket score): {"action": "get_cricket_score"}\n'
    '\n'
    'Utilities:\n'
    '- convert_units (convert a number from one unit to another): {"action": "convert_units", "value": <number>, "from_unit": "<unit>", "to_unit": "<unit>"}\n'
    '- translate_text (translate text into another language): {"action": "translate_text", "text": "<text>", "language": "<one of: hindi, english, spanish, french, german, tamil, telugu, bengali, marathi, punjabi, urdu, arabic, portuguese, russian, japanese, korean, chinese, bhojpuri, gujarati, kannada, malayalam, odia, assamese, nepali>"}\n'
    '\n'
    'Rules:\n'
    '- "wake me", "alarm" and "jagao" mean set_alarm (a clock time), never set_timer. A timer is a countdown in minutes from now.\n'
    '- "aaj ka kharcha", "how much did I spend" and "kitna kharcha" mean get_expenses_today, which takes no arguments — never weather.\n'
    '- "aaj ka din" means get_date. "motivate me" and "inspire me" mean get_quote, never a reminder and never a joke.\n'
    '- Copy text arguments EXACTLY as the user wrote them: the same words, the same spelling (favourite, not favorite), the same small letters. Never join words with underscores.\n'
    '- Hinglish words: kharcha = money spent, aaj = today, mausam = weather, batao = tell me, sunao = tell me.\n'
    '- "deadline", "assignment due" and "exam on" mean add_deadline (a date), never add_reminder. A reminder is a clock time to do something; a deadline is a date something is due.\n'
    '- "show", "list" and "my" with deadlines or habits mean list_deadlines or list_habits, which take no arguments — never add_deadline or add_habit.\n'
    '- "mark done", "did my habit" and "completed my habit" mean mark_habit_done, never add_habit.\n'
    '- "diary" and "day summary" mean get_diary, which takes no arguments — never search_notes. "take a note", "note down" and "write a note" mean take_note.\n'
    '- "call" followed by a name means call_contact. "remind me to call" means add_reminder, never call_contact.\n'
    '- "add to calendar" and "calendar event" mean create_calendar_event (needs a date and a time). "what is on my calendar" means get_calendar_events, which takes no arguments.\n'
    '- "PNR" with a 10-digit number means get_pnr_status. A train number (4-5 digits) with "status" or "where is" means get_train_status — never get_pnr_status.\n'
    '- "convert" with a number and two units means convert_units. "translate" with text and a language means translate_text. A quiz subject must be one of the listed subjects exactly.\n'
    '- Dates are YYYY-MM-DD, or the words "today" and "tomorrow". Brightness is a number from 0 to 100.'
)

#: The PETER 5.0 Phase 3 task 3.6 probe report (D34 + D14
#: regression + validator edge cases). The D34 counts below are
#: filled in from the report once the probe has run — the test
#: asserts the literal matches the report, so a prompt change
#: without a re-probe fails here.
REPORT_PATH_V50 = os.path.join(
    REPO_ROOT, "evals", "reports", "tools-2026-12-02.json",
)


def test_multi_tool_prompt_is_the_probed_prompt() -> None:
    """The shipped prompt must be byte-identical to the measured one.

    A single changed word is a different configuration from the
    one that scored in the probe report — it would need re-probing.
    PETER 5.0 Phase 3 task 3.6: the shipped prompt is now the
    34-tool D34 prompt; the 14-tool D14 prompt is kept above as
    the historical literal for the 1 Dec 2026 measurement.
    """
    assert build_multi_tool_prompt() == PROBED_D34_PROMPT
    # And the literal above must match the actual probe report when
    # the report is present (it is the same measurement). The
    # system prompt must match even while the probe is still
    # running; the counts are only asserted once the config is
    # marked complete — a partial report (probe in progress) must
    # not fail this test.
    if os.path.isfile(REPORT_PATH_V50):
        report = json.load(open(REPORT_PATH_V50, encoding="utf-8"))
        assert report["configs"]["D34"]["system_prompt"] == (
            PROBED_D34_PROMPT)
        if report["configs"]["D34"].get("complete"):
            assert report["configs"]["D34"]["total"] == 102
    # The historical 1 Dec 2026 report still pins the D14 prompt
    # and its numbers (F6 17/18, A8 23/24, C12 35/36, D14 42/42).
    if os.path.isfile(REPORT_PATH):
        report = json.load(open(REPORT_PATH, encoding="utf-8"))
        assert report["configs"]["D14"]["system_prompt"] == PROBED_F_PROMPT
        assert report["configs"]["D14"]["value_exact"] == 42
        assert report["configs"]["D14"]["total"] == 42
        assert report["configs"]["F6"]["value_exact"] == 17
        assert report["configs"]["F6"]["total"] == 18
        assert report["configs"]["A8"]["value_exact"] == 23
        assert report["configs"]["A8"]["total"] == 24
        assert report["configs"]["C12"]["value_exact"] == 35
        assert report["configs"]["C12"]["total"] == 36


def test_multi_tool_prompt_lists_thirty_four_tools_and_no_examples() -> None:
    prompt = build_multi_tool_prompt()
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
    for name in MULTI_TOOL_TOOLS:
        assert f"- {name} (" in prompt
        assert name in MULTI_TOOL_SCHEMAS or name in (
            "remember", "add_reminder")
    # P3: remember / add_reminder ARE listed now — their free-text
    # args measured 3/3 each in configs A8, C12 and D14, so the
    # v3.8.0 exclusion no longer holds.
    assert "remember" in prompt
    assert "add_reminder" in prompt
    # PETER 5.0 Phase 3 task 3.6: the 20 new tools are listed too.
    for name in ("add_deadline", "list_deadlines", "add_habit",
                 "list_habits", "mark_habit_done", "take_note",
                 "get_diary", "start_quiz", "call_contact",
                 "get_calendar_events", "create_calendar_event",
                 "set_brightness", "open_file", "get_system_status",
                 "get_wifi_status", "get_train_status", "get_pnr_status",
                 "get_cricket_score", "convert_units", "translate_text"):
        assert f"- {name} (" in prompt
    # Groups + descriptions + rules, not a flat list.
    assert "\nTime:\n" in prompt and "\nMoney:\n" in prompt
    assert "\nMemory:\n" in prompt and "\nInformation:\n" in prompt
    assert "\nStudy:\n" in prompt and "\nCommunication:\n" in prompt
    assert "\nDevice:\n" in prompt and "\nTravel:\n" in prompt
    assert "\nUtilities:\n" in prompt
    assert "\nRules:\n" in prompt
    # No concrete example values: the v3.7.0 echo failure came from
    # examples like {"amount": 100, "category": "food"}.
    assert '"amount": 100' not in prompt
    assert '"minutes": 5' not in prompt
    assert '"city": "Example City"' not in prompt
    assert '"level": 80' not in prompt
    assert '"pnr": "1234567890"' not in prompt
    # The category enum is a constraint, not an example value.
    assert "food, transport, shopping, bills, entertainment, other" in prompt


def test_multi_tool_prompt_subsets_reproduce_probed_configs() -> None:
    """The config-B trio and config-C pair build their probed prompts."""
    trio = build_multi_tool_prompt(["set_timer", "set_alarm", "add_expense"])
    assert trio.startswith(
        "You are Peter, a voice assistant. You have these tools.")
    assert "- set_timer (" in trio and "- set_alarm (" in trio
    assert "- add_expense (" in trio and "- weather (" not in trio
    pair = build_multi_tool_prompt(["set_timer", "add_expense"])
    assert "- set_timer (" in pair and "- add_expense (" in pair
    assert "- set_alarm (" not in pair  # (the rules mention it by name)
    # P3: remember / add_reminder are listable now (measured 3/3
    # each in A8/C12/D14) — only unknown tools are refused.
    assert "remember" in build_multi_tool_prompt(["remember"])
    assert "add_reminder" in build_multi_tool_prompt(["add_reminder"])
    with pytest.raises(ValueError):
        build_multi_tool_prompt(["send_money"])


def test_validate_tool_call_allowed_subset() -> None:
    """A multi-tool answer naming an unlisted tool is refused."""
    allowed = MULTI_TOOL_TOOLS
    assert validate_tool_call(
        {"action": "set_timer", "minutes": 5}, allowed=allowed) == (
        "set_timer", {"minutes": 5}, "")
    assert validate_tool_call(
        {"action": "weather", "city": "Example City"}, allowed=allowed) == (
        "weather", {"city": "Example City"}, "")
    # P3: remember / add_reminder ARE listed in the shipped prompt
    # now (measured 3/3 each in A8/C12/D14), so they pass
    # with allowed=MULTI_TOOL_TOOLS.
    assert validate_tool_call(
        {"action": "remember", "key": "favourite colour", "value": "blue"},
        allowed=allowed) == (
        "remember", {"key": "favourite colour", "value": "blue"}, "")
    assert validate_tool_call(
        {"action": "add_reminder", "text": "call mom", "time": "20:00"},
        allowed=allowed) == (
        "add_reminder", {"text": "call mom", "time": "20:00"}, "")
    # Without `allowed` (the single-tool routed path) they still pass.
    assert validate_tool_call(
        {"action": "remember", "key": "favourite colour", "value": "blue"})[0] == (
        "remember")
    # Unknown tools are refused with or without `allowed`.
    assert validate_tool_call(
        {"action": "send_money", "amount": 100}, allowed=allowed)[0] is None
    assert validate_tool_call(
        {"action": "send_money", "amount": 100})[0] is None
    # A narrower subset refuses tools outside it, too.
    trio = ("set_timer", "set_alarm", "add_expense")
    assert validate_tool_call(
        {"action": "weather", "city": "Example City"}, allowed=trio)[0] is None
    assert validate_tool_call(
        {"action": "set_timer", "minutes": 5}, allowed=trio)[0] == "set_timer"


def test_validate_tool_call_underscore_normalisation() -> None:
    """Underscores in text args become spaces.

    The v3.8.0 probe showed the model emitting "favourite_colour"
    for "favourite colour" (config A: 3/3 seeds). A stored
    underscore key can never be recalled — answer_from_memory
    matches ``key in query.lower()`` — so the validator normalises
    it. The probe's value-exact numbers are unaffected (they score
    the raw model output); this is runtime robustness.
    """
    assert validate_tool_call(
        {"action": "remember", "key": "favourite_colour",
         "value": "blue"}) == (
        "remember", {"key": "favourite colour", "value": "blue"}, "")
    assert validate_tool_call(
        {"action": "weather", "city": "New_Delhi"}) == (
        "weather", {"city": "New Delhi"}, "")
    assert validate_tool_call(
        {"action": "add_reminder", "text": "call_mom", "time": "20:00"}) == (
        "add_reminder", {"text": "call mom", "time": "20:00"}, "")
    assert validate_tool_call(
        {"action": "search_notes", "query": "DBMS_notes"}) == (
        "search_notes", {"query": "DBMS notes"}, "")
    # Already-clean text is untouched; case is preserved (only
    # underscores are normalised — "Example City" must stay "Example City").
    assert validate_tool_call(
        {"action": "weather", "city": "Example City"}) == (
        "weather", {"city": "Example City"}, "")
    assert validate_tool_call(
        {"action": "remember", "key": "exam date",
         "value": "15 December"}) == (
        "remember", {"key": "exam date", "value": "15 December"}, "")
    # Whitespace still collapses as before.
    assert validate_tool_call(
        {"action": "search_notes", "query": "  DBMS   Unit  4 "}) == (
        "search_notes", {"query": "DBMS Unit 4"}, "")


def test_validate_tool_call_regressions_unchanged() -> None:
    """The v3.7.0 validation behaviour still holds with the new args."""
    assert validate_tool_call(
        {"action": "add_expense", "amount": 100, "category": "books"}) == (
        "add_expense", {"amount": 100.0, "category": "shopping"}, "")
    assert validate_tool_call(
        {"action": "add_expense", "amount": 100, "category": "purple"})[0] is None
    assert validate_tool_call(
        {"action": "set_timer", "minutes": 0})[0] is None
    assert validate_tool_call(
        {"action": "set_alarm", "time": "7:00"})[0] is None
    assert validate_tool_call(None)[0] is None
    assert validate_tool_call(
        {"action": "set_timer", "minutes": 5},
        allowed=MULTI_TOOL_TOOLS)[0] == "set_timer"


def test_multi_tool_outputs_parse_and_validate() -> None:
    """End-to-end shape of a shipped multi-tool answer: the model
    chooses the tool (no keyword routing) and validation accepts it
    only when the tool was listed."""
    cases = [
        ('{"action": "set_timer", "minutes": 5}',
         ("set_timer", {"minutes": 5})),
        ('{"action": "weather", "city": "Example City"}',
         ("weather", {"city": "Example City"})),
        ('{"action": "search_notes", "query": "DBMS"}',
         ("search_notes", {"query": "DBMS"})),
        ('{"action": "get_expenses_today"}',
         ("get_expenses_today", {})),
        ('{"action": "add_expense", "amount": 100, "category": "food"}',
         ("add_expense", {"amount": 100.0, "category": "food"})),
    ]
    for raw, expected in cases:
        parsed = parse_tool_call(raw)
        assert validate_tool_call(
            parsed, allowed=MULTI_TOOL_TOOLS)[:2] == expected
    # The v3.7.0 echo failure shape — an add_expense answer to a
    # timer question — is now caught by the caller comparing the
    # answer against the request, not by the validator; the
    # validator's job is only allowlist + values, and an expense
    # answer is a valid expense call.
    assert validate_tool_call(
        parse_tool_call('{"action": "add_expense", "amount": 100, '
                        '"category": "food"}'),
        allowed=MULTI_TOOL_TOOLS)[0] == "add_expense"


def test_parse_tool_call_accepts_nested_single_key_form() -> None:
    """The production backend (llama-cpp-python) emits set_timer as
    {"set_timer": {"minutes": 5}}; the v3.8.0 llama-cli probe only
    ever saw the flat form, so the shipped parser rejected every
    timer call in production. The nested form normalises to the flat
    one and validates identically."""
    parsed = parse_tool_call('{\n  "set_timer": {\n    "minutes": 5\n  }\n}')
    assert validate_tool_call(
        parsed, allowed=MULTI_TOOL_TOOLS)[:2] == ("set_timer", {"minutes": 5})
    parsed = parse_tool_call('{"weather": {"city": "Example City"}}')
    assert validate_tool_call(
        parsed, allowed=MULTI_TOOL_TOOLS)[:2] == ("weather", {"city": "Example City"})
    # Nested with bad args still fails validation (same as flat).
    parsed = parse_tool_call('{"set_timer": {"minutes": 0}}')
    assert validate_tool_call(parsed, allowed=MULTI_TOOL_TOOLS)[0] is None
    # Not a tool call: two keys, a bare value, an unknown tool.
    assert parse_tool_call('{"a": 1, "b": 2}') is None
    assert parse_tool_call('{"set_timer": 5}') is None
    assert parse_tool_call('{"send_money": {"amount": 5}}') is not None
    assert validate_tool_call(
        parse_tool_call('{"send_money": {"amount": 5}}'),
        allowed=MULTI_TOOL_TOOLS)[0] is None


# ------------------------------------------------------------- wiring (coordinator)
# LocalLLM.ask_tool_call must use the multi-tool prompt for the
# thirty-four shipped tools (the model chooses; no keyword routing).
# P3: remember / add_reminder joined the multi-tool prompt (their
# free-text args measured 3/3 each in A8/C12/D14), so there is no
# single-tool path left in ask_tool_call — every tool_for_intent
# hint now lands in MULTI_TOOL_TOOLS.

PROMPTS_PATH = os.path.join(
    REPO_ROOT, "tests", "data", "llm_eval_prompts.json")


def _llm_with_reply(reply_text):
    """A LocalLLM whose fake backend always returns ``reply_text``."""
    class _ReplyLlama:
        def __init__(self, **kwargs):
            self.prompts = []

        def __call__(self, prompt, **kwargs):
            self.prompts.append(prompt)
            return {"choices": [{"text": reply_text}]}

    return LocalLLM(model_path=PROMPTS_PATH, llama_cls=_ReplyLlama)


def test_ask_tool_call_multi_tool_model_chooses() -> None:
    """The model picks the tool — the keyword hint does not.

    "set a timer..." hints set_timer, but the fake model answers
    get_expenses_today and that is what comes back.
    """
    llm = _llm_with_reply('{"action": "get_expenses_today"}')
    assert llm.ask_tool_call("set a timer for 5 minutes") == (
        "get_expenses_today", {})
    # The request was asked with the 34-tool prompt, not a
    # single-tool prompt.
    assert "You have these tools" in llm._llm.prompts[0]
    assert "- set_timer (" in llm._llm.prompts[0]
    assert "- get_expenses_today (" in llm._llm.prompts[0]


def test_ask_tool_call_multi_tool_normal_case() -> None:
    llm = _llm_with_reply('{"action": "set_timer", "minutes": 5}')
    assert llm.ask_tool_call("set a timer for 5 minutes") == (
        "set_timer", {"minutes": 5})


def test_ask_tool_call_multi_tool_refuses_unlisted_tool() -> None:
    """A multi-tool answer naming a tool outside the 34 is refused."""
    llm = _llm_with_reply(
        '{"action": "send_money", "amount": 100}')
    assert llm.ask_tool_call("weather in Example City") is None


def test_ask_tool_call_remember_uses_multi_tool_prompt() -> None:
    """P3: remember now goes through the multi-tool prompt (the
    model chooses among the thirty-four), not the single-tool prompt."""
    llm = _llm_with_reply(
        '{"action": "remember", "key": "favourite colour", '
        '"value": "blue"}')
    assert llm.ask_tool_call("remember my favourite colour is blue") == (
        "remember", {"key": "favourite colour", "value": "blue"})
    # The multi-tool prompt, with all thirty-four tools listed.
    assert "You have these tools" in llm._llm.prompts[0]
    assert "- remember (" in llm._llm.prompts[0]
    assert "- add_reminder (" in llm._llm.prompts[0]


def test_ask_tool_call_no_intent_returns_none() -> None:
    llm = _llm_with_reply('{"action": "set_timer", "minutes": 5}')
    assert llm.ask_tool_call("what is the capital of France") is None
    # The backend was never asked (load never ran).
    assert llm._llm is None
