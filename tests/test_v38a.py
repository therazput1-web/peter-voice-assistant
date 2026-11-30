"""Peter v3.8.0 — multi-tool function calling (Worker A) tests.

Everything here runs against fakes and literals — no model, no
network. Real-model numbers come from
``~/workspace/peter-v38-scratch/probe_multitool_v38.py`` and the
merged report ``json-probe-v38-multitool.json`` (120 attempts on
the real Qwen2.5-1.5B at temp 0.0): config F (6 tools) 18/18
value-exact, config B (3 tools) 18/18, config C (2 tools) 12/12 —
all three cleared the pre-declared >= 90% ship bar. The 8-tool
configs did not (A 21/27, D 14/18 with GBNF grammar, E 21/27).

These tests pin the shipped code to exactly what was probed: the
prompt text must be byte-identical to the measured one, the
validator must refuse tools outside the listed set, and text args
must be normalised the way the probe showed the model needs.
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

#: The config-F system prompt, verbatim as probed (18/18
#: value-exact). Kept as a literal so the test does not depend on
#: the scratch report being present — but it must stay identical
#: to the report's ``configs.F.system_prompt``.
PROBED_F_PROMPT = (
    "You are Peter, a voice assistant. You have these tools. Reply "
    "with ONLY one JSON object, no other text. Choose the tool that "
    "fits the request and fill in its arguments.\n"
    "- set_timer: {\"action\": \"set_timer\", \"minutes\": <number 1 to 600>}\n"
    "- set_alarm: {\"action\": \"set_alarm\", \"time\": \"<HH:MM 24-hour>\"}\n"
    "- add_expense: {\"action\": \"add_expense\", \"amount\": <number>, "
    "\"category\": \"<one of: food, transport, shopping, bills, "
    "entertainment, other>\"}\n"
    "- weather: {\"action\": \"weather\", \"city\": \"<city name>\"}\n"
    "- search_notes: {\"action\": \"search_notes\", \"query\": \"<text>\"}\n"
    "- get_expenses_today: {\"action\": \"get_expenses_today\"}"
)

REPORT_PATH = os.path.join(
    os.path.expanduser("~"), "workspace", "peter-v38-scratch",
    "json-probe-v38-multitool.json",
)


def test_multi_tool_prompt_is_the_probed_prompt():
    """The shipped prompt must be byte-identical to the measured one.

    A single changed word is a different configuration from the
    one that scored 18/18 — it would need re-probing.
    """
    assert build_multi_tool_prompt() == PROBED_F_PROMPT
    # And the literal above must match the actual probe report when
    # the report is present (it is the same measurement).
    if os.path.isfile(REPORT_PATH):
        report = json.load(open(REPORT_PATH, encoding="utf-8"))
        assert report["configs"]["F"]["system_prompt"] == PROBED_F_PROMPT
        assert report["configs"]["F"]["passed"] == 18
        assert report["configs"]["F"]["total"] == 18
        assert report["configs"]["B"]["passed"] == 18
        assert report["configs"]["C"]["passed"] == 12
        assert report["configs"]["A"]["passed"] == 21
        assert report["configs"]["D"]["passed"] == 14
        assert report["configs"]["E"]["passed"] == 21


def test_multi_tool_prompt_lists_six_tools_and_no_examples():
    prompt = build_multi_tool_prompt()
    assert MULTI_TOOL_TOOLS == (
        "set_timer", "set_alarm", "add_expense", "weather",
        "search_notes", "get_expenses_today",
    )
    for name in MULTI_TOOL_TOOLS:
        assert f"- {name}:" in prompt
        assert name in MULTI_TOOL_SCHEMAS
    # The two tools whose free-text args the model gets wrong are
    # NOT listed — they stay single-tool-only (keyword-routed).
    assert "remember" not in prompt
    assert "add_reminder" not in prompt
    # No concrete example values: the v3.7.0 echo failure came from
    # examples like {"amount": 100, "category": "food"}.
    assert '"amount": 100' not in prompt
    assert '"minutes": 5' not in prompt
    assert '"city": "Example City"' not in prompt
    # The category enum is a constraint, not an example value.
    assert "food, transport, shopping, bills, entertainment, other" in prompt


def test_multi_tool_prompt_subsets_reproduce_probed_configs():
    """The config-B trio and config-C pair build their probed prompts."""
    trio = build_multi_tool_prompt(["set_timer", "set_alarm", "add_expense"])
    assert trio.startswith(
        "You are Peter, a voice assistant. You have these tools.")
    assert "- set_timer:" in trio and "- set_alarm:" in trio
    assert "- add_expense:" in trio and "weather" not in trio
    pair = build_multi_tool_prompt(["set_timer", "add_expense"])
    assert "- set_timer:" in pair and "- add_expense:" in pair
    assert "set_alarm" not in pair
    # Unshipped tools cannot be listed: remember/add_reminder are
    # known-bad in multi-tool prompts (probe configs A/D/E).
    with pytest.raises(ValueError):
        build_multi_tool_prompt(["remember"])
    with pytest.raises(ValueError):
        build_multi_tool_prompt(["add_reminder"])
    with pytest.raises(ValueError):
        build_multi_tool_prompt(["send_money"])


def test_validate_tool_call_allowed_subset():
    """A multi-tool answer naming an unlisted tool is refused."""
    allowed = MULTI_TOOL_TOOLS
    assert validate_tool_call(
        {"action": "set_timer", "minutes": 5}, allowed=allowed) == (
        "set_timer", {"minutes": 5}, "")
    assert validate_tool_call(
        {"action": "weather", "city": "Example City"}, allowed=allowed) == (
        "weather", {"city": "Example City"}, "")
    # remember / add_reminder are valid tools in general, but they
    # were NOT listed in the shipped 6-tool prompt.
    assert validate_tool_call(
        {"action": "remember", "key": "favourite colour", "value": "blue"},
        allowed=allowed)[0] is None
    assert validate_tool_call(
        {"action": "add_reminder", "text": "call mom", "time": "20:00"},
        allowed=allowed)[0] is None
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


def test_validate_tool_call_underscore_normalisation():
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


def test_validate_tool_call_regressions_unchanged():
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


def test_multi_tool_outputs_parse_and_validate():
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


def test_parse_tool_call_accepts_nested_single_key_form():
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
# LocalLLM.ask_tool_call must use the multi-tool prompt for the six
# tools (the model chooses; no keyword routing) and keep the
# single-tool prompt for remember / add_reminder.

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


def test_ask_tool_call_multi_tool_model_chooses():
    """The model picks the tool — the keyword hint does not.

    "set a timer..." hints set_timer, but the fake model answers
    get_expenses_today and that is what comes back.
    """
    llm = _llm_with_reply('{"action": "get_expenses_today"}')
    assert llm.ask_tool_call("set a timer for 5 minutes") == (
        "get_expenses_today", {})
    # The request was asked with the 6-tool prompt, not a
    # single-tool prompt.
    assert "You have these tools" in llm._llm.prompts[0]
    assert "- set_timer:" in llm._llm.prompts[0]
    assert "- get_expenses_today:" in llm._llm.prompts[0]


def test_ask_tool_call_multi_tool_normal_case():
    llm = _llm_with_reply('{"action": "set_timer", "minutes": 5}')
    assert llm.ask_tool_call("set a timer for 5 minutes") == (
        "set_timer", {"minutes": 5})


def test_ask_tool_call_multi_tool_refuses_unlisted_tool():
    """A multi-tool answer naming remember is refused (not listed)."""
    llm = _llm_with_reply(
        '{"action": "remember", "key": "x", "value": "y"}')
    assert llm.ask_tool_call("weather in Example City") is None


def test_ask_tool_call_remember_stays_single_tool():
    """remember keeps the keyword-routed single-tool prompt."""
    llm = _llm_with_reply(
        '{"action": "remember", "key": "favourite colour", '
        '"value": "blue"}')
    assert llm.ask_tool_call("remember my favourite colour is blue") == (
        "remember", {"key": "favourite colour", "value": "blue"})
    # Not the multi-tool prompt.
    assert "You have these tools" not in llm._llm.prompts[0]


def test_ask_tool_call_no_intent_returns_none():
    llm = _llm_with_reply('{"action": "set_timer", "minutes": 5}')
    assert llm.ask_tool_call("what is the capital of France") is None
    # The backend was never asked (load never ran).
    assert llm._llm is None
