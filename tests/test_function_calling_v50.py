"""PETER 5.0 Phase 3 task 3.6 — function calling grows 14 -> 34 tools.

Twenty new tools, each mapping onto REAL existing capability (see
``peter/function_calling.py`` TOOLS header for the backend map).
Nothing here runs against a model or the network: model accuracy
is measured by ``scripts/probe_tools_v50.py`` and reported in
``evals/reports/tools-2026-12-02.json``. These tests pin the
schemas, the validator, the confirmation rule, the parser and the
routing — everything that must hold for the probe numbers to mean
anything.

Deliberately NOT a tool: ``send_sms`` — there is no send-SMS
backend (the laptop has no SMS; the phone skill only
reads/replies), so no tool may claim it.
"""

import datetime
import os

import pytest

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")

from peter.function_calling import (  # noqa: E402
    CONVERT_UNITS,
    DATE_MAX_DAYS_AHEAD,
    GROUPED_TOOL_SCHEMAS,
    MAX_TOOL_CALL_ATTEMPTS_PER_TURN,
    MULTI_TOOL_DESCRIPTIONS,
    MULTI_TOOL_TOOLS,
    QUIZ_SUBJECTS,
    TOOLS,
    TRANSLATE_LANGUAGES,
    _GROUPED_TOOL_GROUPS,
    _clean_date,
    build_grouped_tool_prompt,
    build_multi_tool_prompt,
    describe_proposal,
    is_consequential,
    is_tool_intent,
    parse_tool_call,
    tool_for_intent,
    validate_tool_call,
)

#: The 20 tools task 3.6 adds, in MULTI_TOOL_TOOLS order.
NEW_TOOLS = (
    "add_deadline", "list_deadlines", "add_habit", "list_habits",
    "mark_habit_done", "take_note", "get_diary", "start_quiz",
    "call_contact", "get_calendar_events", "create_calendar_event",
    "set_brightness", "open_file", "get_system_status",
    "get_wifi_status", "get_train_status", "get_pnr_status",
    "get_cricket_score", "convert_units", "translate_text",
)

#: The 7 new consequential tools (write, change a setting, or
#: contact someone) — these must go through confirmation.
NEW_CONSEQUENTIAL = (
    "add_deadline", "add_habit", "mark_habit_done", "take_note",
    "set_brightness", "create_calendar_event", "call_contact",
)

#: The 13 new read-only tools.
NEW_READ_ONLY = tuple(t for t in NEW_TOOLS if t not in NEW_CONSEQUENTIAL)

#: Valid calls for every new tool, in post-validation form.
#: Dates are computed relative to today so the tests stay valid
#: (the validator rejects past dates).
_TODAY = datetime.date.today()
_FUTURE = (_TODAY + datetime.timedelta(days=30)).isoformat()
_TOMORROW = (_TODAY + datetime.timedelta(days=1)).isoformat()

VALID_NEW_CALLS = {
    "add_deadline": {"subject": "DBMS assignment", "date": _FUTURE},
    "list_deadlines": {},
    "add_habit": {"name": "read books"},
    "list_habits": {},
    "mark_habit_done": {"name": "reading"},
    "take_note": {"text": "buy milk tomorrow"},
    "get_diary": {},
    "start_quiz": {"subject": "python"},
    "call_contact": {"name": "Alex"},
    "get_calendar_events": {},
    "create_calendar_event": {"title": "dentist", "date": _FUTURE,
                              "time": "09:00"},
    "set_brightness": {"level": 80},
    "open_file": {"name": "timetable"},
    "get_system_status": {},
    "get_wifi_status": {},
    "get_train_status": {"train_no": "12951", "date": _TODAY.isoformat()},
    "get_pnr_status": {"pnr": "1234567890"},
    "get_cricket_score": {},
    "convert_units": {"value": 5.0, "from_unit": "km",
                      "to_unit": "miles"},
    "translate_text": {"text": "hello", "language": "hindi"},
}


def test_thirty_four_tools_total() -> None:
    """14 original + 20 new = 34. The count is the task's bar."""
    assert len(TOOLS) == 34
    assert len(MULTI_TOOL_TOOLS) == 34
    assert len(NEW_TOOLS) == 20
    assert len(set(MULTI_TOOL_TOOLS)) == 34  # no duplicates


def test_tools_and_multi_tool_sets_stay_identical() -> None:
    """The audit-verified invariant: TOOLS and MULTI_TOOL_TOOLS
    hold the same set of names. A tool in one but not the other
    is either unlistable or unvalidatable — both are bugs."""
    assert set(TOOLS) == set(MULTI_TOOL_TOOLS)
    assert set(NEW_TOOLS) <= set(TOOLS)
    assert set(NEW_TOOLS) <= set(MULTI_TOOL_TOOLS)


def test_every_tool_has_schema_description_and_group() -> None:
    """Every tool is listable: a schema in the grouped prompt, a
    one-line description, and exactly one group. A tool added to
    TOOLS without any of these silently never reaches the model."""
    for name in MULTI_TOOL_TOOLS:
        assert name in GROUPED_TOOL_SCHEMAS, name
        assert name in MULTI_TOOL_DESCRIPTIONS, name
        assert MULTI_TOOL_DESCRIPTIONS[name].strip(), name
        assert f"- {name} (" in build_multi_tool_prompt(), name
    grouped = [t for _, members in _GROUPED_TOOL_GROUPS for t in members]
    assert sorted(grouped) == sorted(MULTI_TOOL_TOOLS)
    assert len(grouped) == len(set(grouped))  # each tool, one group


def test_schema_validity_all_thirty_four_tools() -> None:
    """Schema validity: every tool spec is well-formed — a bool
    consequential flag, an args dict, and only known kinds with
    well-formed constraints. A malformed spec is a validator crash
    waiting for a model answer."""
    known_kinds = {
        "int", "number", "time", "category", "text", "date", "pnr",
        "train_no", "language", "quiz_subject", "unit",
    }
    for name, spec in TOOLS.items():
        assert isinstance(spec["consequential"], bool), name
        assert isinstance(spec["args"], dict), name
        for arg, (kind, constraint) in spec["args"].items():
            assert kind in known_kinds, (name, arg, kind)
            if kind in ("int", "number"):
                lo, hi = constraint
                assert lo < hi, (name, arg)
                assert lo >= 0 or name == "set_brightness", (name, arg)
            elif kind == "text":
                assert isinstance(constraint, int) and constraint > 0, (
                    name, arg)
            else:
                assert constraint is None, (name, arg, kind)
    # No concrete example values in any schema (the v3.7.0 echo
    # failure came from examples like {"amount": 100}).
    prompt = build_multi_tool_prompt()
    assert '"amount": 100' not in prompt
    assert '"minutes": 5' not in prompt
    assert '"city": "Example City"' not in prompt
    assert '"level": 80' not in prompt
    assert '"pnr": "1234567890"' not in prompt


def test_translate_languages_match_backend() -> None:
    """The validator's language enum is the backend's LANG_CODES
    — a language the validator accepts but the backend cannot
    translate to would fail only at execution time."""
    from peter.features import LANG_CODES

    assert set(TRANSLATE_LANGUAGES) == set(LANG_CODES)
    assert len(TRANSLATE_LANGUAGES) == len(set(TRANSLATE_LANGUAGES))


def test_convert_units_match_backend() -> None:
    """The validator's unit set is the backend's own tables —
    length + weight + temperature from peter/features.py. Currency
    is deliberately NOT in it (separate live-rates path)."""
    from peter.features import (
        _LENGTH_TO_METRE,
        _TEMPERATURE,
        _WEIGHT_TO_GRAM,
    )

    backend = set(_LENGTH_TO_METRE) | set(_WEIGHT_TO_GRAM) | _TEMPERATURE
    assert CONVERT_UNITS == backend
    assert "usd" not in CONVERT_UNITS and "inr" not in CONVERT_UNITS
    assert "litres" not in CONVERT_UNITS  # backend has no volume


def test_quiz_subjects_match_banks() -> None:
    """The validator's subject enum is the set of quiz banks on
    disk — a subject with no bank would fail only at execution."""
    from peter.quiz import list_subjects

    banks = list_subjects(os.path.join(REPO_ROOT, "quiz"))
    assert set(QUIZ_SUBJECTS) == set(banks)
    assert len(QUIZ_SUBJECTS) == len(set(QUIZ_SUBJECTS))


def test_valid_new_calls_pass() -> None:
    """Every new tool accepts its well-formed call — a validator
    that rejects good input is as broken as one that accepts bad."""
    for action, args in VALID_NEW_CALLS.items():
        parsed = {"action": action, **args}
        got_action, got_args, error = validate_tool_call(
            parsed, allowed=set(MULTI_TOOL_TOOLS))
        assert error == "", (action, error)
        assert got_action == action
        assert got_args == args, (action, got_args, args)


def test_valid_new_calls_pass_without_allowed() -> None:
    """Same, on the single-tool path (allowed=None allows every
    tool in TOOLS)."""
    for action, args in VALID_NEW_CALLS.items():
        got_action, _got_args, error = validate_tool_call(
            {"action": action, **args})
        assert error == "" and got_action == action, (action, error)


# ------------------------------------------------------------ validation:
# invalid values are rejected with a clear error, never silently
# coerced to a wrong value.

@pytest.mark.parametrize("bad_date", [
    "2020-01-01",                    # past
    "2026-13-40",                    # not a real date
    "2026-02-30",                    # not a real date
    "10 December 2026",              # not ISO, not today/tomorrow
    "next week",                     # not accepted wording
    "yesterday",                     # not accepted wording
    "",                              # empty
    20261210,                        # not a string
    None,                            # missing (None)
])
def test_add_deadline_rejects_bad_dates(bad_date) -> None:
    action, _args, error = validate_tool_call(
        {"action": "add_deadline", "subject": "DBMS", "date": bad_date})
    assert action is None and error.startswith("bad date")


def test_add_deadline_rejects_far_future_date() -> None:
    far = (_TODAY + datetime.timedelta(
        days=DATE_MAX_DAYS_AHEAD + 1)).isoformat()
    assert validate_tool_call(
        {"action": "add_deadline", "subject": "DBMS", "date": far})[0] is None


def test_add_deadline_rejects_missing_and_empty_subject() -> None:
    assert validate_tool_call(
        {"action": "add_deadline", "date": _FUTURE})[0] is None
    assert validate_tool_call(
        {"action": "add_deadline", "subject": "   ",
         "date": _FUTURE})[0] is None
    assert validate_tool_call(
        {"action": "add_deadline", "subject": "x" * 101,
         "date": _FUTURE})[0] is None  # over the 100-char limit


def test_clean_date_accepts_today_tomorrow_iso() -> None:
    assert _clean_date("today") == _TODAY.isoformat()
    assert _clean_date("tomorrow") == _TOMORROW
    assert _clean_date("  Today  ") == _TODAY.isoformat()
    assert _clean_date(_FUTURE) == _FUTURE
    assert _clean_date("2026-02-30") is None
    assert _clean_date("2020-01-01") is None


@pytest.mark.parametrize("bad_pnr", [
    "12345", "123456789", "12345678901", "123456789a", "abcdefghij",
    "", 12345, None, 12345678901,
])
def test_get_pnr_status_rejects_bad_pnr(bad_pnr) -> None:
    assert validate_tool_call(
        {"action": "get_pnr_status", "pnr": bad_pnr})[0] is None


def test_get_pnr_status_accepts_int_form() -> None:
    assert validate_tool_call(
        {"action": "get_pnr_status", "pnr": 1234567890}) == (
        "get_pnr_status", {"pnr": "1234567890"}, "")


@pytest.mark.parametrize("bad_train", [
    "123", "123456", "12a45", "1295a", "", None, 123,
])
def test_get_train_status_rejects_bad_train_no(bad_train) -> None:
    assert validate_tool_call(
        {"action": "get_train_status", "train_no": bad_train,
         "date": _TODAY.isoformat()})[0] is None


def test_get_train_status_accepts_int_and_4_digit() -> None:
    assert validate_tool_call(
        {"action": "get_train_status", "train_no": 12951,
         "date": "today"}) == (
        "get_train_status",
        {"train_no": "12951", "date": _TODAY.isoformat()}, "")
    assert validate_tool_call(
        {"action": "get_train_status", "train_no": "1234",
         "date": "tomorrow"})[1]["train_no"] == "1234"


@pytest.mark.parametrize("bad_level", [101, 150, -1, -5, "high", "80",
                                       None, True])
def test_set_brightness_rejects_out_of_range(bad_level) -> None:
    assert validate_tool_call(
        {"action": "set_brightness", "level": bad_level})[0] is None


@pytest.mark.parametrize("good_level", [0, 1, 50, 99, 100])
def test_set_brightness_accepts_boundaries(good_level) -> None:
    assert validate_tool_call(
        {"action": "set_brightness", "level": good_level}) == (
        "set_brightness", {"level": good_level}, "")


@pytest.mark.parametrize("bad_language", [
    "klingon", "esperanto", "", None, 42,
])
def test_translate_rejects_unknown_language(bad_language) -> None:
    assert validate_tool_call(
        {"action": "translate_text", "text": "hello",
         "language": bad_language})[0] is None


def test_translate_accepts_synonym_and_case() -> None:
    assert validate_tool_call(
        {"action": "translate_text", "text": "hello",
         "language": "Hindi"})[1] == {"text": "hello",
                                       "language": "hindi"}
    assert validate_tool_call(
        {"action": "translate_text", "text": "hello",
         "language": "mandarin"})[1]["language"] == "chinese"
    assert validate_tool_call(
        {"action": "translate_text", "text": "   ",
         "language": "hindi"})[0] is None  # empty text


@pytest.mark.parametrize("bad_subject", [
    "history", "maths", "geography", "", None, "Python3",
])
def test_start_quiz_rejects_unknown_subject(bad_subject) -> None:
    assert validate_tool_call(
        {"action": "start_quiz", "subject": bad_subject})[0] is None


def test_start_quiz_accepts_synonyms() -> None:
    assert validate_tool_call(
        {"action": "start_quiz", "subject": "Data Structures"}) == (
        "start_quiz", {"subject": "datastructures"}, "")
    assert validate_tool_call(
        {"action": "start_quiz", "subject": "cyber security"}) == (
        "start_quiz", {"subject": "cybersecurityfundamentals"}, "")
    assert validate_tool_call(
        {"action": "start_quiz", "subject": "PYTHON"}) == (
        "start_quiz", {"subject": "python"}, "")


@pytest.mark.parametrize("from_unit,to_unit", [
    ("usd", "inr"), ("inr", "usd"), ("litres", "ml"),
    ("furlongs", "miles"), ("", "km"), (None, "km"),
])
def test_convert_units_rejects_unknown_units(from_unit, to_unit) -> None:
    assert validate_tool_call(
        {"action": "convert_units", "value": 5, "from_unit": from_unit,
         "to_unit": to_unit})[0] is None


@pytest.mark.parametrize("bad_value", [0, -5, 0.0, "five", None, True])
def test_convert_units_rejects_bad_value(bad_value) -> None:
    assert validate_tool_call(
        {"action": "convert_units", "value": bad_value,
         "from_unit": "km", "to_unit": "miles"})[0] is None


def test_convert_units_accepts_temperature_and_case() -> None:
    assert validate_tool_call(
        {"action": "convert_units", "value": 100, "from_unit": "Celsius",
         "to_unit": "Fahrenheit"}) == (
        "convert_units", {"value": 100.0, "from_unit": "celsius",
                          "to_unit": "fahrenheit"}, "")


def test_create_calendar_event_rejects_bad_time_and_date() -> None:
    base = {"title": "dentist", "date": _FUTURE, "time": "09:00"}
    for bad_time in ("25:00", "9:00", "09:60", "morning", "", None):
        assert validate_tool_call(
            {"action": "create_calendar_event", **{**base,
                                                   "time": bad_time}})[0] is None
    assert validate_tool_call(
        {"action": "create_calendar_event", "title": "dentist",
         "date": "2020-01-01", "time": "09:00"})[0] is None
    assert validate_tool_call(
        {"action": "create_calendar_event", "title": "   ",
         "date": _FUTURE, "time": "09:00"})[0] is None


def test_new_no_arg_tools_reject_nothing_but_accept_empty() -> None:
    """No-arg tools validate with no args; extra args are ignored
    by the validator (same as the original 14 — the validator's job
    is allowlist + values, not strict key sets)."""
    for action in ("list_deadlines", "list_habits", "get_diary",
                   "get_cricket_score", "get_system_status",
                   "get_wifi_status", "get_calendar_events"):
        assert validate_tool_call({"action": action}) == (action, {}, "")


def test_new_tools_refused_outside_allowed_set() -> None:
    """A multi-tool answer naming a tool the prompt did not list
    is refused — the allowed-set check covers the new tools too."""
    trio = ("set_timer", "set_alarm", "add_expense")
    for action, args in VALID_NEW_CALLS.items():
        assert validate_tool_call(
            {"action": action, **args}, allowed=set(trio))[0] is None
    assert validate_tool_call(
        {"action": "add_deadline", "subject": "DBMS", "date": _FUTURE},
        allowed=set(MULTI_TOOL_TOOLS))[0] == "add_deadline"


# ------------------------------------------------------------ confirmation:
# consequential tools need the user's yes; read-only tools do not.

def test_new_consequential_tools_require_confirmation() -> None:
    for action in NEW_CONSEQUENTIAL:
        assert is_consequential(action) is True, action
    for action in NEW_READ_ONLY:
        assert is_consequential(action) is False, action
    # The full consequential set: 5 original + 7 new = 12.
    assert sorted(a for a, s in TOOLS.items() if s["consequential"]) == sorted(
        ("set_timer", "set_alarm", "add_expense", "remember",
         "add_reminder") + NEW_CONSEQUENTIAL)


def test_describe_proposal_covers_new_consequential_tools() -> None:
    """Every consequential tool gets a specific confirmation
    sentence (not the generic fallback) naming what will happen —
    in English and in Hindi."""
    for action, args in VALID_NEW_CALLS.items():
        if action not in NEW_CONSEQUENTIAL:
            continue
        for lang in ("en", "hi"):
            sentence = describe_proposal(action, args, lang)
            assert sentence != f"Do this: {action} {args}?", action
            assert "?" in sentence, (action, lang)
        # The sentence names the user's own words back to them.
        en = describe_proposal(action, args, "en")
        for value in args.values():
            assert str(value) in en, (action, value, en)


# ------------------------------------------------------------ parser: the
# new tools parse in both the flat and the nested single-key form.

@pytest.mark.parametrize("raw,expected", [
    ('{"action": "add_deadline", "subject": "DBMS assignment", '
     f'"date": "{_FUTURE}"}}',
     ("add_deadline", {"subject": "DBMS assignment",
                       "date": _FUTURE})),
    ('{"action": "get_pnr_status", "pnr": "1234567890"}',
     ("get_pnr_status", {"pnr": "1234567890"})),
    ('{"action": "start_quiz", "subject": "python"}',
     ("start_quiz", {"subject": "python"})),
    ('{"action": "set_brightness", "level": 80}',
     ("set_brightness", {"level": 80})),
    ('{"action": "translate_text", "text": "hello", '
     '"language": "hindi"}',
     ("translate_text", {"text": "hello", "language": "hindi"})),
    ('{"action": "convert_units", "value": 5, "from_unit": "km", '
     '"to_unit": "miles"}',
     ("convert_units", {"value": 5.0, "from_unit": "km",
                        "to_unit": "miles"})),
    ('{"action": "call_contact", "name": "Alex"}',
     ("call_contact", {"name": "Alex"})),
    ('{"action": "list_deadlines"}', ("list_deadlines", {})),
    # Nested single-key form (production backend shape).
    ('{"add_deadline": {"subject": "DBMS", '
     f'"date": "{_FUTURE}"}}}}',
     ("add_deadline", {"subject": "DBMS", "date": _FUTURE})),
    ('{"get_pnr_status": {"pnr": "1234567890"}}',
     ("get_pnr_status", {"pnr": "1234567890"})),
    ('{"set_brightness": {"level": 80}}',
     ("set_brightness", {"level": 80})),
])
def test_parser_handles_new_tools(raw, expected) -> None:
    parsed = parse_tool_call(raw)
    assert validate_tool_call(
        parsed, allowed=set(MULTI_TOOL_TOOLS))[:2] == expected


def test_parser_rejects_unknown_new_tool_names() -> None:
    """A plausible-but-not-shipped tool name is refused, even in
    the nested form."""
    assert validate_tool_call(
        parse_tool_call('{"action": "send_sms", "name": "Alex", '
                        '"message": "hi"}'),
        allowed=set(MULTI_TOOL_TOOLS))[0] is None
    assert validate_tool_call(
        parse_tool_call('{"send_sms": {"name": "Alex"}}'),
        allowed=set(MULTI_TOOL_TOOLS))[0] is None


# ------------------------------------------------------------ routing: the
# new tools are reachable through tool_for_intent / is_tool_intent.

@pytest.mark.parametrize("text,expected", [
    ("add deadline DBMS assignment on 2026-12-10", "add_deadline"),
    ("show my deadlines", "list_deadlines"),
    ("list my deadlines", "list_deadlines"),
    ("add habit read books", "add_habit"),
    ("list my habits", "list_habits"),
    ("mark reading done", "mark_habit_done"),
    ("I did my morning walk habit", "mark_habit_done"),
    ("take a note buy milk", "take_note"),
    ("note down call the bank", "take_note"),
    ("show my diary", "get_diary"),
    ("start a quiz on python", "start_quiz"),
    ("convert 5 km to miles", "convert_units"),
    ("translate hello to hindi", "translate_text"),
    ("cricket score", "get_cricket_score"),
    ("train 12951 status today", "get_train_status"),
    ("check pnr 1234567890", "get_pnr_status"),
    ("open file timetable", "open_file"),
    ("set brightness to 80", "set_brightness"),
    ("system status", "get_system_status"),
    ("battery status", "get_system_status"),
    ("which wifi am I on", "get_wifi_status"),
    ("what is on my calendar", "get_calendar_events"),
    ("add dentist to calendar on 2026-12-10 at 09:00",
     "create_calendar_event"),
    ("call Alex", "call_contact"),
])
def test_tool_for_intent_routes_new_tools(text, expected) -> None:
    assert tool_for_intent(text) == expected


def test_tool_for_intent_call_needs_word_boundary() -> None:
    """\"recall\" is not a phone call — it is a memory question
    with no tool of its own, so it routes to nothing and falls
    back to chat. \"remind me to call mom\" is a reminder, not a
    call."""
    assert tool_for_intent("recall my favourite colour") is None
    assert tool_for_intent("recall my notes") == "search_notes"
    assert tool_for_intent("Remind me to call mom at 8 PM.") == (
        "add_reminder")
    assert tool_for_intent("phone Alex") is None  # "phone" is not routed


def test_tool_for_intent_old_routing_unchanged() -> None:
    """The original 14 tools route exactly as before — the new
    branches were added after the old ones, not in front of them."""
    assert tool_for_intent("Set a timer for 5 minutes.") == "set_timer"
    assert tool_for_intent("Wake me up at 6:30 in the morning.") == (
        "set_alarm")
    assert tool_for_intent(
        "Record an expense of 100 rupees for chai.") == "add_expense"
    assert tool_for_intent("How much did I spend today?") == (
        "get_expenses_today")
    assert tool_for_intent(
        "Remember that my exam is on 15 December.") == "remember"
    assert tool_for_intent(
        "What is the weather in Example City?") == "weather"
    assert tool_for_intent("Search my notes for DBMS.") == "search_notes"
    assert tool_for_intent("What is the capital of France?") is None


@pytest.mark.parametrize("text", [
    "add a deadline for DBMS", "show my habits", "mark reading done",
    "take a note", "show my diary", "start a quiz", "convert 5 km",
    "translate hello", "cricket score", "train status", "pnr status",
    "open file timetable", "set brightness", "system status",
    "battery status", "wifi status", "my calendar", "call Alex",
])
def test_is_tool_intent_sees_new_tools(text) -> None:
    assert is_tool_intent(text)


def test_is_tool_intent_still_ignores_plain_questions() -> None:
    assert not is_tool_intent("What is the capital of France?")
    assert not is_tool_intent("Tell me about black holes.")


# ------------------------------------------------------------ prompt: the
# grouped prompt lists all 34 tools with their groups and rules.

def test_grouped_prompt_lists_all_thirty_four_tools() -> None:
    prompt = build_grouped_tool_prompt(MULTI_TOOL_TOOLS)
    for name in MULTI_TOOL_TOOLS:
        assert f"- {name} (" in prompt, name
        assert GROUPED_TOOL_SCHEMAS[name] in prompt, name
    for group in ("Time", "Money", "Memory", "Study", "Communication",
                  "Device", "Travel", "Information", "Utilities"):
        assert f"\n{group}:\n" in prompt, group
    assert "\nRules:\n" in prompt
    # New disambiguation rules are present.
    assert "never add_reminder" in prompt  # deadline vs reminder
    assert "never call_contact" in prompt  # remind-to-call vs call
    assert "never get_pnr_status" in prompt  # train vs PNR


def test_shipped_prompt_is_the_grouped_thirty_four_tool_prompt() -> None:
    prompt = build_multi_tool_prompt()
    assert prompt == build_grouped_tool_prompt(MULTI_TOOL_TOOLS)
    assert prompt.startswith(
        "You are Peter, a voice assistant. You have these tools.")
    for name in MULTI_TOOL_TOOLS:
        assert f"- {name} (" in prompt, name


# ------------------------------------------------------------ retry
# discipline: one attempt per turn, no retry loop.

def test_retry_discipline_is_one_attempt_per_turn() -> None:
    """A failed parse/validation must not loop forever — the module
    allows exactly one tool-call attempt per turn; the caller falls
    back to the chat answer on failure. This constant is the
    discipline, pinned so it cannot drift up silently."""
    assert MAX_TOOL_CALL_ATTEMPTS_PER_TURN == 1
