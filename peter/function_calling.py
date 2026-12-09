"""Allowlisted, guarded function calling (v3.7.0, Priority #2).

The v3.7.0 probe (``scripts/probe_json.py``, report in the scratch
dir) cleared the pre-declared ship bar: 45/48 value-exact (94%, bar
>= 90%) on single-tool prompts at temperature 0.0 with the expense
category constrained to an enum. The comparison re-run at the
v3.6.0 settings (temp 0.7, free-text category) reproduced 8/10 —
the enum + temperature 0.0 is what fixed the "chai filed as tea"
failure. The only failure mode left was the model inventing a
category word outside the enum ("books" for a book) — which the
validator below now normalises ("books" -> "shopping") or rejects.

One more probe was run on a multi-tool prompt (all 8 tools listed
at once): 3/27 value-exact (11%) — the model echoes the
add_expense example ({"action": "add_expense", "amount": 100,
"category": "food"}) for nearly every request, including timer,
alarm, weather and notes questions; all 3 passes were the chai
case whose expected output IS that example. The shipped path
therefore does NOT list all tools at once. :func:`tool_for_intent`
picks the tool by keyword (the same deterministic routing the
skill registry uses) and the model only fills in that one tool's
arguments — exactly the configuration the 45/48 number was
measured on. (Multi-tool report:
json-probe-v37-multitool.json in the scratch dir.)

Even at 94%, the model is wrong ~1 time in 16, so this module is
built so a wrong model output can never act on its own:

1. **Allowlist** — only the tools in :data:`TOOLS` exist. Any other
   ``"action"`` is refused.
2. **Validation** — :func:`validate_tool_call` checks every argument
   (type, range, HH:MM time format, category enum). A category word
   outside the enum is normalised through an explicit synonym map
   first ("books" -> "shopping", "tea"/"chai" -> "food"); anything
   still outside the enum is rejected, never acted on.
3. **Confirmation** — consequential tools (anything that writes a
   file or starts a timer/alarm) are only *proposed*: the Assistant
   speaks the proposal and acts only on an explicit "yes" on the
   next turn. Read-only tools (weather, notes search, today's
   expenses) execute at once — there is nothing to undo.
4. **Fallback** — when the model returns no valid tool call, the
   caller falls back to the normal chat answer. A failed parse is
   never an action.

The model is asked at temperature 0.0 (deterministic) with at most
~120 tokens, and only when :func:`is_tool_intent` sees an
action-like request — ordinary questions never pay for a tool
attempt. ``LocalLLM.ask_tool_call`` is the entry point; the
Assistant wires it in ``_ask_llm``.

v3.8.0 multi-tool re-probe (``~/workspace/peter-v38-scratch/
probe_multitool_v38.py``, merged report
``json-probe-v38-multitool.json`` — 120 attempts on the real
Qwen2.5-1.5B at temp 0.0): the v3.7.0 failure mode is GONE — with
concrete example values REMOVED from the system prompt (schema-only
listing with ``<...>`` slots) the model never echoed the
add_expense example again (0 wrong-action answers in 120
attempts). What fails now is only free-text wording: the model
writes ``"favourite_colour"`` for "favourite colour" and
``"Call mom"`` for "call mom". Results per config (ship bar >= 90%
value-exact on a >= 2-tool config):

- A, all 8 tools, schema-only: 21/27 (78%), 27/27 constrained — no.
- B, 3 tools (timer/alarm/expense): 18/18 (100%) — ships.
- C, 2 tools (timer/expense): 12/12 (100%) — ships (subset of B).
- D, 8 tools + GBNF grammar constraining the JSON shape + action
  enum (``toolcall.gbnf`` in the scratch dir): 14/18 (78%), 18/18
  constrained — no. The grammar guarantees structure (zero
  malformed outputs) but cannot fix free-text wording.
- E, 8 tools + "copy the user's own words" instruction: 21/27
  (78%), 24/27 constrained — no. The instruction backfired: the
  model emitted ``{"set_timer": {"minutes": 5}}`` (tool name as
  key, no "action") 3/3 and Americanised the key to
  "favorite_color" 3/3.
- F, 6 tools (timer, alarm, expense, weather, notes search,
  today's expenses): 18/18 (100%) — SHIPS, the broadest config
  that cleared the bar. This is the shipped multi-tool prompt
  (:data:`MULTI_TOOL_TOOLS`, :func:`build_multi_tool_prompt`).

``remember`` and ``add_reminder`` stay single-tool-only
(keyword-routed, as in v3.7.0): their free-text args are what the
model gets wrong, and a wrong reminder text or memory key is
exactly the kind of silent error this module must not ship.
:func:`validate_tool_call` takes an ``allowed`` set so a
multi-tool answer naming a tool outside the listed set is refused,
and it normalises underscores to spaces in text args — the probe
showed the model emitting "favourite_colour", and a stored
underscore key can never be recalled (``answer_from_memory``
matches ``key in query.lower()``), so the normalisation is a
correctness fix, not cosmetics.

P3 (Dec 2026, items 69–70) supersedes the 6-tool limit above.
The grouped prompt (:func:`build_grouped_tool_prompt` — tools
grouped by intent with a one-line description each, plus
disambiguation rules and a copy-the-user's-words-exactly
instruction) was probed on the real Qwen2.5-1.5B at temp 0.0
(``scripts/probe_tools_v40.py``,
``evals/reports/tools-2026-12-01.json``, 120 attempts): F6 17/18
(94%), A8 23/24 (96%), C12 35/36 (97%), D14 42/42 (100%) — every
tool 3/3 in D14, action-correct 100% in all four configs. The
grouped prompt fixed the 30 Nov failure modes (timer/alarm
confusion, "aaj ka kharcha" -> weather, "favourite" ->
"favorite", "Call mom" capitalisation, wiki/date/quote
confusion). One residual quirk, measured honestly: the SAME
"100 rupees kharcha chai" prompt scores category "shopping" in
the 6/8/12-tool prompts but "food" in the 14-tool prompt — the
model's category choice is sensitive to how many tools are
listed. The shipped 14-tool prompt is the one measured 42/42;
the shorter prompts are not shipped. The validator also
normalises listed American spellings to the user's British ones
("favorite" -> "favourite", "color" -> "colour"), the same class
of fix as the underscore normalisation. ``remember`` /
``add_reminder`` are listed in the shipped prompt now: their
free-text args measured 3/3 each in A8, C12 and D14.

Integration note: the shipped multi-tool prompt is built by
:func:`build_multi_tool_prompt` and validated by
:func:`validate_tool_call` with ``allowed=MULTI_TOOL_TOOLS``; the
caller (``LocalLLM.ask_tool_call`` in ``peter/llm.py``) must pass
that prompt instead of the single-tool one and must NOT also apply
keyword routing for these six tools — the model chooses among
them. That wiring is a coordinator step, not part of this module.

PETER 5.0 Phase 3 task 3.6 (Dec 2026): the shipped set grows
from 14 to 34 tools. The 20 new tools map 1:1 onto REAL existing
capability — the skill handlers in ``peter/skills*.py`` and the
backends in ``peter/deadlines.py``, ``peter/habits.py``,
``peter/diary.py``, ``peter/quiz.py``, ``peter/train.py``,
``peter/contacts.py`` and the Agent Tool registry in
``peter/tools/`` — reached through the existing assistant path
(``Assistant._execute_tool_call``); no skill logic is
re-implemented here. Deliberately NOT added: ``send_sms`` — there
is no send-SMS backend (the laptop has no SMS; the phone skill
only reads/replies), so a tool with no backend would be a fake.
``call_contact`` maps to the existing call skill, which looks the
contact up and speaks the number; it is consequential (it
contacts someone) and needs confirmation like any other
consequential tool. New arg kinds (``date``, ``pnr``,
``train_no``, ``language``, ``quiz_subject``, ``unit``) are
validated strictly: a date must be a real calendar date from
today to 730 days ahead (``today``/``tomorrow`` accepted and
normalised to ISO), a PNR exactly 10 digits, a train number 4–5
digits, a language / quiz subject / unit a member of the backend's
own list (``peter/features.py`` ``LANG_CODES`` / unit tables,
``quiz/`` banks) — never silently coerced.

Retry discipline: ONE attempt per turn
(:data:`MAX_TOOL_CALL_ATTEMPTS_PER_TURN` = 1). A failed parse or
validation returns None and the caller falls back to the normal
chat answer — there is no retry loop anywhere in this module, so
a bad model output can never loop forever. The same limit holds
per tool: every tool gets at most that one attempt per turn.
"""

from __future__ import annotations

import datetime
import json
import re

#: Expense categories the model may use. The probe showed the model
#: invents plausible-but-wrong words here ("tea", "books") when the
#: category is free text; the enum + validation below is the fix.
EXPENSE_CATEGORIES = ("food", "transport", "shopping", "bills",
                      "entertainment", "other")

#: American spellings the model substitutes for the user's
#: British ones ("favourite" -> "favorite", "colour" ->
#: "color") — measured in the 30 Nov 2026 probe (remember prompts
#: in configs A8/C12/D14). Same class of fix as the underscore
#: normalisation below: the validator recovers the user's own
#: words, which the expected args are written in. Explicit list,
#: word-wise, initial capital preserved ("Favorite" ->
#: "Favourite"); anything not listed is left alone.
BRITISH_SPELLINGS = {
    "favorite": "favourite",
    "favorites": "favourites",
    "color": "colour",
    "colors": "colours",
    "colorful": "colourful",
    "neighbor": "neighbour",
    "neighbors": "neighbours",
    "organize": "organise",
    "organized": "organised",
    "realize": "realise",
    "realized": "realised",
    "center": "centre",
    "theater": "theatre",
    "traveling": "travelling",
    "canceled": "cancelled",
    "modeling": "modelling",
}


#: Retry discipline (PETER 5.0 Phase 3 task 3.6): at most one
#: tool-call attempt per turn. A failed parse or validation returns
#: None and the caller falls back to the normal chat answer — there
#: is no retry loop, so a bad model output can never loop forever.
#: The same limit holds for every tool: one attempt per turn, no
#: per-tool retries.
MAX_TOOL_CALL_ATTEMPTS_PER_TURN = 1

#: Languages the translate backend accepts. Kept in sync with
#: ``peter/features.py`` ``LANG_CODES`` (see
#: tests/test_function_calling_v50.py, which asserts the two match)
#: — the validator must never accept a language the backend cannot
#: translate to.
TRANSLATE_LANGUAGES = (
    "hindi", "english", "spanish", "french", "german", "tamil",
    "telugu", "bengali", "marathi", "punjabi", "urdu", "arabic",
    "portuguese", "russian", "japanese", "korean", "chinese",
    "bhojpuri", "gujarati", "kannada", "malayalam", "odia",
    "assamese", "nepali",
)

#: Language words the model uses instead of the backend's names.
#: Explicit and small — anything not listed and not in the enum is
#: rejected, never guessed.
LANGUAGE_SYNONYMS = {
    "mandarin": "chinese",
}

#: Quiz subjects with a question bank in ``quiz/``. Kept in sync
#: with :func:`peter.quiz.list_subjects` (see
#: tests/test_function_calling_v50.py) — the validator must never
#: accept a subject with no bank behind it.
QUIZ_SUBJECTS = (
    "python", "dbms", "networks", "os", "datastructures",
    "cprogramming", "environmentalscience",
    "cybersecurityfundamentals", "java", "communicationskills",
    "artificialintelligence", "businessmathematicsstatistics",
    "cloudcomputing", "computerarchitecture", "digitalelectronics",
    "discretemathematics", "softwareengineering",
    "webtechnologies",
)

#: Subject words the model uses instead of the bank names.
QUIZ_SUBJECT_SYNONYMS = {
    "data structures": "datastructures",
    "data structure": "datastructures",
    "cyber security": "cybersecurityfundamentals",
    "cybersecurity": "cybersecurityfundamentals",
    "c programming": "cprogramming",
    "c": "cprogramming",
    "communication skills": "communicationskills",
    "environmental science": "environmentalscience",
    "operating systems": "os",
    "operating system": "os",
    "computer networks": "networks",
    "artificial intelligence": "artificialintelligence",
    "ai": "artificialintelligence",
    "cloud computing": "cloudcomputing",
    "cloud": "cloudcomputing",
    "computer architecture": "computerarchitecture",
    "digital electronics": "digitalelectronics",
    "discrete mathematics": "discretemathematics",
    "discrete maths": "discretemathematics",
    "business mathematics": "businessmathematicsstatistics",
    "business maths": "businessmathematicsstatistics",
    "business mathematics statistics": "businessmathematicsstatistics",
    "software engineering": "softwareengineering",
    "web technologies": "webtechnologies",
    "web technology": "webtechnologies",
}

#: Units the convert backend accepts — exactly the union of
#: ``peter/features.py`` ``_LENGTH_TO_METRE``,
#: ``_WEIGHT_TO_GRAM`` and ``_TEMPERATURE`` (see
#: tests/test_function_calling_v50.py, which asserts the two
#: match). Currency is NOT here: the backend handles currency
#: through a separate live-rates path, and this tool covers
#: physical units only — a currency pair is rejected with a clear
#: error instead of silently failing at execution time.
CONVERT_UNITS = frozenset({
    "mm", "millimetre", "millimetres", "millimeter", "millimeters",
    "cm", "centimetre", "centimetres", "centimeter", "centimeters",
    "m", "metre", "metres", "meter", "meters",
    "km", "kilometre", "kilometres", "kilometer", "kilometers",
    "inch", "inches", "in", "foot", "feet", "ft",
    "yard", "yards", "yd", "mile", "miles", "mi",
    "mg", "milligram", "milligrams", "g", "gram", "grams", "gm",
    "kg", "kilogram", "kilograms",
    "oz", "ounce", "ounces", "lb", "lbs", "pound", "pounds",
    "c", "celsius", "f", "fahrenheit", "k", "kelvin",
})

#: How far ahead a date argument may be (days from today). Dates
#: before today are rejected: a deadline or calendar event in the
#: past is a user error, not something to store.
DATE_MAX_DAYS_AHEAD = 730


def _normalise_british_spelling(text: str) -> str:
    """Map listed American spellings to the user's British ones."""
    words = []
    for word in text.split(" "):
        low = word.lower()
        mapped = BRITISH_SPELLINGS.get(low)
        if mapped is None:
            words.append(word)
        elif word[:1].isupper():
            words.append(mapped[:1].upper() + mapped[1:])
        else:
            words.append(mapped)
    return " ".join(words)


#: Deterministic normalisation for category words the model uses
#: instead of the enum. Explicit and small on purpose — anything not
#: listed here and not in the enum is rejected, never guessed.
CATEGORY_SYNONYMS = {
    "tea": "food",
    "chai": "food",
    "coffee": "food",
    "snack": "food",
    "snacks": "food",
    "lunch": "food",
    "dinner": "food",
    "breakfast": "food",
    "books": "shopping",
    "book": "shopping",
    "clothes": "shopping",
    "metro": "transport",
    "bus": "transport",
    "taxi": "transport",
    "cab": "transport",
    "petrol": "transport",
    "fuel": "transport",
    "movie": "entertainment",
    "cinema": "entertainment",
    "electricity": "bills",
    "rent": "bills",
    "recharge": "bills",
    "bill": "bills",
}

#: The shipped tool prompts — one tool per prompt, verbatim the
#: prompts measured by the v3.7.0 probe (``scripts/probe_json.py``,
#: 45/48 value-exact at temp 0.0). The model is good at filling in
#: ONE tool's arguments and bad at choosing among eight: a
#: multi-tool prompt (all tools listed at once) scored 3/27 (11%)
#: — it echoes the add_expense example for every request — so the
#: shipped path does NOT list all tools at once. :func:`tool_for_intent`
#: picks the tool by keyword (the same deterministic routing the
#: skill registry uses) and the model only fills in that tool's
#: arguments, which is exactly the configuration the 45/48 number
#: was measured on.
TOOL_PROMPTS: dict[str, str] = {
    "set_timer": (
        "You are Peter, a voice assistant. You have one tool: "
        "set_timer(minutes). Reply with ONLY a JSON object, no other "
        "text, like {\"action\": \"set_timer\", \"minutes\": 5}."
    ),
    "set_alarm": (
        "You are Peter, a voice assistant. You have one tool: "
        "set_alarm(time). Reply with ONLY a JSON object, no other "
        "text, like {\"action\": \"set_alarm\", \"time\": \"06:30\"}. "
        "Use 24-hour HH:MM format."
    ),
    "add_expense": (
        "You are Peter, a voice assistant. You have one tool: "
        "add_expense(amount, category). Reply with ONLY a JSON object, no "
        "other text, like {\"action\": \"add_expense\", \"amount\": 100, "
        "\"category\": \"food\"}. category MUST be one of these exact words: "
        "food, transport, shopping, bills, entertainment, other. Do not "
        "invent a new category word."
    ),
    "remember": (
        "You are Peter, a voice assistant. You have one tool: "
        "remember(key, value). Reply with ONLY a JSON object, no "
        "other text, like {\"action\": \"remember\", "
        "\"key\": \"favourite colour\", \"value\": \"blue\"}."
    ),
    "weather": (
        "You are Peter, a voice assistant. You have one tool: "
        "weather(city). Reply with ONLY a JSON object, no other "
        "text, like {\"action\": \"weather\", \"city\": \"Delhi\"}."
    ),
    "search_notes": (
        "You are Peter, a voice assistant. You have one tool: "
        "search_notes(query). Reply with ONLY a JSON object, no "
        "other text, like {\"action\": \"search_notes\", "
        "\"query\": \"DBMS\"}."
    ),
    "add_reminder": (
        "You are Peter, a voice assistant. You have one tool: "
        "add_reminder(text, time). Reply with ONLY a JSON object, "
        "no other text, like {\"action\": \"add_reminder\", "
        "\"text\": \"call mom\", \"time\": \"20:00\"}. Use 24-hour "
        "HH:MM format for time."
    ),
    "get_expenses_today": (
        "You are Peter, a voice assistant. You have one tool: "
        "get_expenses_today(). Reply with ONLY a JSON object, no "
        "other text, like "
        "{\"action\": \"get_expenses_today\"}."
    ),
}

#: The multi-tool schemas (v3.8.0, config F — 18/18
#: value-exact on the real Qwen2.5-1.5B at temp 0.0). Schema-only:
#: ``<...>`` slots, NO concrete example values. The v3.7.0
#: multi-tool prompt gave one concrete example per tool and the
#: model echoed the add_expense example for every request (3/27);
#: removing the examples fixed the echo entirely (0 wrong-action
#: answers in 120 v3.8.0 attempts). Do not add example values back
#: without re-probing. The six schemas below are the original
#: shipped set; the P3 grouped prompt (config D14, 14 tools)
#: adds ``remember`` / ``add_reminder`` via
#: :data:`GROUPED_TOOL_SCHEMAS`.
MULTI_TOOL_SCHEMAS: dict[str, str] = {
    "set_timer": '{"action": "set_timer", "minutes": <number 1 to 600>}',
    "set_alarm": '{"action": "set_alarm", "time": "<HH:MM 24-hour>"}',
    "add_expense": (
        '{"action": "add_expense", "amount": <number>, "category": '
        '"<one of: food, transport, shopping, bills, entertainment, '
        'other>"}'
    ),
    "weather": '{"action": "weather", "city": "<city name>"}',
    "search_notes": '{"action": "search_notes", "query": "<text>"}',
    "get_expenses_today": '{"action": "get_expenses_today"}',
    # Phase 2 (A2.2): probe-only schemas for the read-only tools the
    # 12/14-tool configs list. No-arg tools are the easiest case for
    # the model (pick the action, fill in nothing); ``wiki_search``
    # is the free-text case. None of these is in the shipped set
    # (``MULTI_TOOL_TOOLS``) until a config containing them clears
    # the >= 90% value-exact bar on the real model.
    "get_time": '{"action": "get_time"}',
    "get_date": '{"action": "get_date"}',
    "tell_joke": '{"action": "tell_joke"}',
    "get_news": '{"action": "get_news"}',
    "get_quote": '{"action": "get_quote"}',
    "wiki_search": '{"action": "wiki_search", "query": "<text>"}',
    # PETER 5.0 Phase 3 task 3.6: the 20 new tools. Schema-only,
    # ``<...>`` slots, NO concrete example values (the v3.7.0 echo
    # failure). Dates are "<YYYY-MM-DD date, or today, or tomorrow>":
    # the validator normalises "today"/"tomorrow" to ISO and
    # rejects past dates, so the model never has to know today's
    # date — it can say "today". Enums are listed in full so the
    # model cannot invent a value (quiz subject, language, unit).
    "add_deadline": (
        '{"action": "add_deadline", "subject": "<text>", '
        '"date": "<YYYY-MM-DD date, or today, or tomorrow>"}'
    ),
    "list_deadlines": '{"action": "list_deadlines"}',
    "add_habit": '{"action": "add_habit", "name": "<text>"}',
    "list_habits": '{"action": "list_habits"}',
    "mark_habit_done": '{"action": "mark_habit_done", "name": "<text>"}',
    "take_note": '{"action": "take_note", "text": "<text>"}',
    "get_diary": '{"action": "get_diary"}',
    "start_quiz": (
        '{"action": "start_quiz", "subject": "<one of: python, dbms, '
        "networks, os, datastructures, cprogramming, "
        "environmentalscience, cybersecurityfundamentals, java, "
        "communicationskills, artificialintelligence, "
        "businessmathematicsstatistics, cloudcomputing, "
        "computerarchitecture, digitalelectronics, "
        "discretemathematics, softwareengineering, "
        'webtechnologies>"}'
    ),
    "convert_units": (
        '{"action": "convert_units", "value": <number>, '
        '"from_unit": "<unit>", "to_unit": "<unit>"}'
    ),
    "translate_text": (
        '{"action": "translate_text", "text": "<text>", "language": '
        '"<one of: hindi, english, spanish, french, german, tamil, '
        "telugu, bengali, marathi, punjabi, urdu, arabic, "
        "portuguese, russian, japanese, korean, chinese, bhojpuri, "
        'gujarati, kannada, malayalam, odia, assamese, nepali>"}'
    ),
    "get_cricket_score": '{"action": "get_cricket_score"}',
    "get_train_status": (
        '{"action": "get_train_status", "train_no": "<4-5 digit train '
        'number>", "date": "<YYYY-MM-DD date, or today, or tomorrow>"}'
    ),
    "get_pnr_status": (
        '{"action": "get_pnr_status", "pnr": "<10 digit PNR number>"}'
    ),
    "open_file": '{"action": "open_file", "name": "<file name>"}',
    "set_brightness": '{"action": "set_brightness", "level": <number 0 to 100>}',
    "get_system_status": '{"action": "get_system_status"}',
    "get_wifi_status": '{"action": "get_wifi_status"}',
    "get_calendar_events": '{"action": "get_calendar_events"}',
    "create_calendar_event": (
        '{"action": "create_calendar_event", "title": "<text>", '
        '"date": "<YYYY-MM-DD date, or today, or tomorrow>", '
        '"time": "<HH:MM 24-hour>"}'
    ),
    "call_contact": '{"action": "call_contact", "name": "<contact name>"}',
}

#: The tools the shipped multi-tool prompt lists, in probed order
#: (P3, Dec 2026 — config D14, 14 tools; see below). This
#: supersedes the v3.8.0 6-tool set: the wider configs cleared the
#: >= 90% bar on the real model (A8 23/24, C12 35/36, D14 42/42),
#: so the shipped set is now the widest measured one.
#:
#: PETER 5.0 Phase 3 task 3.6 (Dec 2026): the shipped set grows to
#: 34 tools (config D34, probed in ``scripts/probe_tools_v50.py``,
#: report ``evals/reports/tools-2026-12-02.json``). The 14 original
#: tools keep their order; the 20 new tools follow in group order.
#: Whether D34 clears the >= 90% bar is a measured fact in that
#: report, not a claim in this comment — see the report and
#: ``docs/function-calling.md`` for the per-tool numbers.
MULTI_TOOL_TOOLS: tuple[str, ...] = (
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


def build_multi_tool_prompt(tool_names=None) -> str:
    """The shipped multi-tool system prompt (P3, Dec 2026).

    With no argument this is the grouped 14-tool prompt measured
    at 42/42 value-exact (100%) on the real Qwen2.5-1.5B at temp
    0.0 (``evals/reports/tools-2026-12-01.json``, config D14) —
    the widest config that cleared the >= 90% bar, superseding
    the v3.8.0 flat 6-tool prompt (18/18 on its own prompts).
    It is built by :func:`build_grouped_tool_prompt` (groups +
    one-line descriptions + disambiguation rules). Pass a subset
    to list fewer tools; the caller must validate answers with
    the same subset as ``allowed`` — see
    :func:`validate_tool_call`. ``remember`` / ``add_reminder``
    are listed now: their free-text args measured 3/3 each in
    configs A8, C12 and D14, so the v3.8.0 exclusion (their args
    were what the model got wrong) no longer holds. Unknown tools
    raise ``ValueError``.
    """
    names = tuple(tool_names) if tool_names is not None else MULTI_TOOL_TOOLS
    return build_grouped_tool_prompt(names)


#: One-line description per tool, for the grouped prompt
#: (:func:`build_grouped_tool_prompt`). The v3.8.0/v4.0 probes
#: showed the model confusing tools that share a shape — timer vs
#: alarm (both take a time), expenses-today vs weather (both are
#: short questions), quote vs joke vs reminder ("motivate me") —
#: so each tool carries the distinction in plain words. No example
#: values anywhere: the v3.7.0 echo failure came from examples.
MULTI_TOOL_DESCRIPTIONS: dict[str, str] = {
    "set_timer": "countdown in minutes from now",
    "set_alarm": "wake-up alarm at a clock time",
    "add_expense": "record money the user spent",
    "weather": "current weather in a city the user names",
    "search_notes": "search the user's notes",
    "get_expenses_today": "how much money the user spent today",
    "remember": "remember a fact about the user",
    "add_reminder": "remind the user at a clock time to do something",
    "get_time": "the current time",
    "get_date": "today's date",
    "tell_joke": "tell a joke",
    "get_news": "the latest news headlines",
    "get_quote": "a motivational quote",
    "wiki_search": "look up what something is or who someone is",
    # PETER 5.0 Phase 3 task 3.6: one line each for the 20 new
    # tools. Each description carries the distinction the probes
    # showed the model needs — list vs add, deadline vs reminder,
    # train number vs PNR, call vs remind-to-call.
    "add_deadline": "add a deadline for an assignment or exam on a date",
    "list_deadlines": "show the user's upcoming deadlines",
    "add_habit": "add a new daily habit to track",
    "list_habits": "show the user's habits",
    "mark_habit_done": "mark a habit as done for today",
    "take_note": "write down a short note",
    "get_diary": "today's diary summary",
    "start_quiz": "start a quiz on a subject",
    "convert_units": "convert a number from one unit to another",
    "translate_text": "translate text into another language",
    "get_cricket_score": "the live cricket score",
    "get_train_status": "live running status of a train by its number",
    "get_pnr_status": "PNR status for a 10-digit PNR number",
    "open_file": "open a file by its name",
    "set_brightness": "set the screen brightness from 0 to 100",
    "get_system_status": "system status including battery",
    "get_wifi_status": "which Wi-Fi network the device is on",
    "get_calendar_events": "what is on the user's calendar",
    "create_calendar_event": "add an event to the calendar on a date at a time",
    "call_contact": "call a contact by name",
}

#: Schema table for the grouped prompt: the shipped schemas plus
#: the two free-text tools (``remember`` / ``add_reminder``).
#: This is the SHIPPED table since P3 (config D14, 14 tools,
#: 42/42 value-exact on 1 Dec 2026) — a schema here ships exactly
#: when its config cleared the >= 90% bar (see
#: ``scripts/probe_tools_v40.py``).
GROUPED_TOOL_SCHEMAS: dict[str, str] = {
    **MULTI_TOOL_SCHEMAS,
    "remember": '{"action": "remember", "key": "<text>", "value": "<text>"}',
    "add_reminder": (
        '{"action": "add_reminder", "text": "<text>", '
        '"time": "<HH:MM 24-hour>"}'
    ),
}

#: Tool groups for the grouped prompt, in listed order. Confusable
#: tools are kept apart by their descriptions rather than by
#: position — the groups are about the user's intent (time, money,
#: memory, information), not about the model.
_GROUPED_TOOL_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Time", ("set_timer", "set_alarm", "get_time", "get_date")),
    ("Money", ("add_expense", "get_expenses_today")),
    ("Memory", ("remember", "add_reminder")),
    # PETER 5.0 Phase 3 task 3.6: five new groups for the 20 new
    # tools, in intent order; get_cricket_score joins Information.
    # Every tool in MULTI_TOOL_TOOLS must appear in exactly one
    # group — tests/test_function_calling_v50.py asserts that, so a
    # tool added to TOOLS without a group fails loudly instead of
    # silently never being listed.
    ("Study", ("add_deadline", "list_deadlines", "add_habit",
               "list_habits", "mark_habit_done", "take_note",
               "get_diary", "start_quiz")),
    ("Communication", ("call_contact", "get_calendar_events",
                       "create_calendar_event")),
    ("Device", ("set_brightness", "open_file", "get_system_status",
                "get_wifi_status")),
    ("Travel", ("get_train_status", "get_pnr_status")),
    ("Information", ("weather", "search_notes", "wiki_search",
                     "get_news", "get_quote", "tell_joke",
                     "get_cricket_score")),
    ("Utilities", ("convert_units", "translate_text")),
)

#: Disambiguation rules for the grouped prompt. Each rule names a
#: confusion the real probes measured (30 Nov 2026 report:
#: "wake me at 7:00" -> set_timer; "aaj ka kharcha" -> weather;
#: "motivate me" -> add_reminder/tell_joke) and states the general
#: distinction — never a single probe prompt. The Hinglish glossary
#: is general vocabulary, not prompt text.
GROUPED_TOOL_RULES: tuple[str, ...] = (
    '"wake me", "alarm" and "jagao" mean set_alarm (a clock time), '
    "never set_timer. A timer is a countdown in minutes from now.",
    '"aaj ka kharcha", "how much did I spend" and "kitna kharcha" '
    "mean get_expenses_today, which takes no arguments — never weather.",
    '"aaj ka din" means get_date. "motivate me" and "inspire me" '
    "mean get_quote, never a reminder and never a joke.",
    "Copy text arguments EXACTLY as the user wrote them: the same "
    "words, the same spelling (favourite, not favorite), the same "
    "small letters. Never join words with underscores.",
    "Hinglish words: kharcha = money spent, aaj = today, "
    "mausam = weather, batao = tell me, sunao = tell me.",
    # PETER 5.0 Phase 3 task 3.6: disambiguation for the 20 new
    # tools. Each rule names a confusion the new tools introduce
    # and states the general distinction — never a single probe
    # prompt.
    '"deadline", "assignment due" and "exam on" mean add_deadline '
    "(a date), never add_reminder. A reminder is a clock time to "
    "do something; a deadline is a date something is due.",
    '"show", "list" and "my" with deadlines or habits mean '
    "list_deadlines or list_habits, which take no arguments — "
    "never add_deadline or add_habit.",
    '"mark done", "did my habit" and "completed my habit" mean '
    "mark_habit_done, never add_habit.",
    '"diary" and "day summary" mean get_diary, which takes no '
    "arguments — never search_notes. \"take a note\", \"note down\" "
    "and \"write a note\" mean take_note.",
    '"call" followed by a name means call_contact. "remind me to '
    'call" means add_reminder, never call_contact.',
    '"add to calendar" and "calendar event" mean '
    "create_calendar_event (needs a date and a time). \"what is on "
    'my calendar" means get_calendar_events, which takes no '
    "arguments.",
    '"PNR" with a 10-digit number means get_pnr_status. A train '
    "number (4-5 digits) with \"status\" or \"where is\" means "
    "get_train_status — never get_pnr_status.",
    '"convert" with a number and two units means convert_units. '
    '"translate" with text and a language means translate_text. '
    "A quiz subject must be one of the listed subjects exactly.",
    "Dates are YYYY-MM-DD, or the words \"today\" and \"tomorrow\". "
    "Brightness is a number from 0 to 100.",
)


def build_grouped_tool_prompt(tool_names) -> str:
    """The grouped multi-tool prompt (P3 items 69–70, Dec 2026).

    Same schema-only listing as :func:`build_multi_tool_prompt`,
    but tools are grouped by intent with a one-line description
    each, plus the disambiguation rules in
    :data:`GROUPED_TOOL_RULES`. ``tool_names`` must be given
    explicitly (there is no default set — the caller names the
    config it is probing or shipping), and may include
    ``remember`` / ``add_reminder``: this builder is for probe
    configs and for shipped sets that cleared the >= 90% bar, not
    for the guarded 6-tool default. Unknown tools raise
    ``ValueError``.
    """
    names = tuple(tool_names)
    for name in names:
        if name not in GROUPED_TOOL_SCHEMAS:
            raise ValueError(f"not a grouped-prompt tool: {name!r}")
    wanted = set(names)
    lines = [
        "You are Peter, a voice assistant. You have these tools. "
        "Reply with ONLY one JSON object, no other text. Choose the "
        "tool that fits the request and fill in its arguments."
    ]
    for group, members in _GROUPED_TOOL_GROUPS:
        listed = [m for m in members if m in wanted]
        if not listed:
            continue
        lines.append(f"\n{group}:")
        for name in listed:
            lines.append(
                f"- {name} ({MULTI_TOOL_DESCRIPTIONS[name]}): "
                f"{GROUPED_TOOL_SCHEMAS[name]}"
            )
    lines.append("\nRules:")
    for rule in GROUPED_TOOL_RULES:
        lines.append(f"- {rule}")
    return "\n".join(lines)


#: action -> (consequential?, {arg: (kind, constraint)}).
#: kind: "int" | "number" | "time" | "category" | "text" | "date" |
#: "pnr" | "train_no" | "language" | "quiz_subject" | "unit".
#: A consequential tool writes a file, changes a device setting,
#: or contacts someone; it needs the user's "yes" before it runs.
#: A read-only tool runs at once.
#:
#: Backend map (PETER 5.0 Phase 3 task 3.6) — every tool here
#: calls a REAL existing backend through the assistant path; none
#: re-implements skill logic: add_deadline / list_deadlines ->
#: ``peter/deadlines.py`` (Agent Tools ``deadline_add`` /
#: ``deadlines_list``); add_habit / list_habits / mark_habit_done
#: -> ``peter/habits.py`` (``habit_add`` / ``habits_list``);
#: take_note -> ``peter/skills.py`` ``take_note``; get_diary ->
#: ``peter/diary.py``; start_quiz -> ``peter/quiz.py`` banks in
#: ``quiz/``; convert_units -> ``peter/features.py``
#: ``convert_units`` (physical units only, no currency);
#: translate_text -> ``peter/features.py`` ``LANG_CODES`` via
#: ``peter/skills.py`` ``translate``; get_cricket_score ->
#: ``peter/skills.py`` ``cricket``; get_train_status /
#: get_pnr_status -> ``peter/train.py``; open_file ->
#: ``peter/skills.py`` ``open_file_by_name``; set_brightness ->
#: ``peter/skills.py`` ``brightness``; get_system_status ->
#: ``peter/skills.py`` ``system_status``; get_wifi_status ->
#: ``peter/skills.py`` ``wifi_status``; get_calendar_events /
#: create_calendar_event -> ``peter/tools/calendar.py`` local
#: calendar (opt-in); call_contact -> ``peter/skills.py``
#: ``call_contact`` (looks the contact up and speaks the number).
#: NOT here: send_sms — no send-SMS backend exists (laptop has no
#: SMS; the phone skill only reads/replies).
TOOLS: dict[str, dict] = {    "set_timer": {
        "consequential": True,
        "args": {"minutes": ("int", (1, 600))},
    },
    "set_alarm": {
        "consequential": True,
        "args": {"time": ("time", None)},
    },
    "add_expense": {
        "consequential": True,
        "args": {
            "amount": ("number", (0.01, 10_000_000)),
            "category": ("category", None),
        },
    },
    "remember": {
        "consequential": True,
        "args": {
            "key": ("text", 100),
            "value": ("text", 200),
        },
    },
    "weather": {
        "consequential": False,
        "args": {"city": ("text", 100)},
    },
    "search_notes": {
        "consequential": False,
        "args": {"query": ("text", 200)},
    },
    "add_reminder": {
        "consequential": True,
        "args": {
            "text": ("text", 200),
            "time": ("time", None),
        },
    },
    "get_expenses_today": {
        "consequential": False,
        "args": {},
    },
    # Phase 2 (A2.2): read-only tools for the larger probe configs.
    # No arguments to get wrong — the probe measures whether the
    # model still picks the right ACTION as the list grows.
    "get_time": {"consequential": False, "args": {}},
    "get_date": {"consequential": False, "args": {}},
    "tell_joke": {"consequential": False, "args": {}},
    "get_news": {"consequential": False, "args": {}},
    "get_quote": {"consequential": False, "args": {}},
    "wiki_search": {
        "consequential": False,
        "args": {"query": ("text", 200)},
    },
    # PETER 5.0 Phase 3 task 3.6: 20 new tools (34 total). The
    # consequential flag follows the rule in the header comment:
    # writes, device-setting changes and contacting someone need
    # confirmation; everything else runs at once. ``open_file`` is
    # read-only here — it opens a file the user named, it writes
    # nothing, sends nothing and contacts nobody (same permission
    # as the Agent Tool registry, which lists it as ``read``).
    # ``start_quiz`` is read-only too: it starts an interactive
    # session, not a write — no file changes, nothing to undo.
    "add_deadline": {
        "consequential": True,
        "args": {
            "subject": ("text", 100),
            "date": ("date", None),
        },
    },
    "list_deadlines": {"consequential": False, "args": {}},
    "add_habit": {
        "consequential": True,
        "args": {"name": ("text", 100)},
    },
    "list_habits": {"consequential": False, "args": {}},
    "mark_habit_done": {
        "consequential": True,
        "args": {"name": ("text", 100)},
    },
    "take_note": {
        "consequential": True,
        "args": {"text": ("text", 500)},
    },
    "get_diary": {"consequential": False, "args": {}},
    "start_quiz": {
        "consequential": False,
        "args": {"subject": ("quiz_subject", None)},
    },
    "convert_units": {
        "consequential": False,
        "args": {
            "value": ("number", (0.000001, 1e12)),
            "from_unit": ("unit", None),
            "to_unit": ("unit", None),
        },
    },
    "translate_text": {
        "consequential": False,
        "args": {
            "text": ("text", 500),
            "language": ("language", None),
        },
    },
    "get_cricket_score": {"consequential": False, "args": {}},
    "get_train_status": {
        "consequential": False,
        "args": {
            "train_no": ("train_no", None),
            "date": ("date", None),
        },
    },
    "get_pnr_status": {
        "consequential": False,
        "args": {"pnr": ("pnr", None)},
    },
    "open_file": {
        "consequential": False,
        "args": {"name": ("text", 200)},
    },
    "set_brightness": {
        "consequential": True,
        "args": {"level": ("int", (0, 100))},
    },
    "get_system_status": {"consequential": False, "args": {}},
    "get_wifi_status": {"consequential": False, "args": {}},
    "get_calendar_events": {"consequential": False, "args": {}},
    "create_calendar_event": {
        "consequential": True,
        "args": {
            "title": ("text", 200),
            "date": ("date", None),
            "time": ("time", None),
        },
    },
    "call_contact": {
        "consequential": True,
        "args": {"name": ("text", 100)},
    },
}

#: Words that mark a request as action-like, so the tool attempt is
#: only made when it could apply. Plain questions skip it.
#: PETER 5.0 Phase 3 task 3.6: the 20 new tools' keywords. "call"
#: is deliberately NOT in this tuple — it is a substring of
#: "recall", and :func:`tool_for_intent` checks it with a word
#: boundary instead (see below); ``is_tool_intent`` only gates a
#: tool *attempt*, so a "recall ..." request attempting a tool call
#: is harmless — the model still chooses among all 34 tools — but
#: the routing itself must not mistake recalling for calling.
_TOOL_INTENT_WORDS = (
    "timer", "alarm", "remind", "reminder", "remember", "yaad",
    "expense", "kharcha", "weather", "mausam", "notes", "search",
    "spend", "spent", "wake me", "jagao", "set ", "lagao", "likh",
    "deadline", "habit", "diary", "quiz", "convert", "translate",
    "cricket", "train", "pnr", "brightness", "wifi", "battery",
    "system status", "calendar", "note", "open file", "mark done",
)

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def is_tool_intent(text: str) -> bool:
    """True when the request looks like an action a tool could do.

    The word list above is substring matching, so two routable
    phrasings cannot live there: "call" is a substring of
    "recall", and "mark ... done" is not one contiguous phrase.
    Both are checked with the same word-boundary patterns
    :func:`tool_for_intent` uses, so a request the router can
    route is never missed here — a missed gate would mean the tool
    attempt never happens at all.
    """
    low = (text or "").lower()
    if any(word in low for word in _TOOL_INTENT_WORDS):
        return True
    if re.search(r"\bcall\b", low):
        return True
    if re.search(r"\bmark\b.+\bdone\b", low):
        return True
    if re.search(r"\bdid my\b", low):
        return True
    return False


def tool_for_intent(text: str) -> str | None:
    """The single tool a request is asking for, by keyword.

    Deterministic routing (like the skill registry): the model never
    chooses the tool, it only fills in the arguments. Order matters
    — "how much did I spend today" is a question (read-only), not a
    new expense, so it is checked before the expense keywords.
    Returns None when no tool matches.
    """
    low = (text or "").lower()
    if any(
        phrase in low
        for phrase in (
            "how much did i spend", "how much have i spent",
            "aaj ka kharcha", "kitna kharcha", "spent today",
            "spend today", "aaj kitna kharcha",
        )
    ):
        return "get_expenses_today"
    if "timer" in low:
        return "set_timer"
    if "alarm" in low or "wake me" in low or "jagao" in low:
        return "set_alarm"
    if "remind" in low:
        return "add_reminder"
    if any(word in low for word in ("expense", "kharcha", "spent", "spend")):
        return "add_expense"
    if "remember" in low or "yaad" in low:
        return "remember"
    if "weather" in low or "mausam" in low:
        return "weather"
    # "mark ... done" / "did my ..." without the word "habit" is
    # still habit language ("mark reading done") — the hint only
    # gates the multi-tool attempt, and the model chooses among
    # all 34 tools, so routing it to the habit tool is safe.
    if re.search(r"\bmark\b.+\bdone\b", low):
        return "mark_habit_done"
    if re.search(r"\bdid my\b", low):
        return "mark_habit_done"
    # PETER 5.0 Phase 3 task 3.6: routing for the 20 new tools.
    # The hint only decides that the request is a multi-tool
    # request — the model chooses among all 34 tools in the prompt,
    # so a hint that is merely close (e.g. "training" contains
    # "train") is harmless. Where two tools share a word, the more
    # specific phrasing wins: "list/show my deadlines" is a list,
    # "mark ... done" is a completion, "take a note" is a write
    # (checked before "call", so "note down call the bank" is a
    # note, not a call), and "call" needs a word boundary so
    # "recall" is never mistaken for a phone call.
    if "deadline" in low:
        if any(word in low for word in ("list", "show", "my deadlines",
                                        "upcoming", "what are")):
            return "list_deadlines"
        return "add_deadline"
    if "habit" in low:
        if any(word in low for word in ("mark", "done", "did my",
                                        "completed", "complete")):
            return "mark_habit_done"
        if any(word in low for word in ("list", "show", "my habits",
                                        "what habits")):
            return "list_habits"
        return "add_habit"
    if "diary" in low:
        return "get_diary"
    if "quiz" in low:
        return "start_quiz"
    if "convert" in low:
        return "convert_units"
    if "translate" in low:
        return "translate_text"
    if "cricket" in low:
        return "get_cricket_score"
    if "pnr" in low:
        return "get_pnr_status"
    if "train" in low:
        return "get_train_status"
    if "brightness" in low:
        return "set_brightness"
    if "wifi" in low:
        return "get_wifi_status"
    if "battery" in low or "system status" in low:
        return "get_system_status"
    if "calendar" in low:
        if "add" in low:
            return "create_calendar_event"
        return "get_calendar_events"
    if any(phrase in low for phrase in (
            "take a note", "note down", "write a note", "note to self")):
        return "take_note"
    if "open file" in low or "open folder" in low:
        return "open_file"
    if re.search(r"\bcall\b", low):
        return "call_contact"
    if "notes" in low:
        return "search_notes"
    return None


def is_consequential(action: str) -> bool:
    """True when the tool writes something or starts something."""
    spec = TOOLS.get(action)
    return bool(spec and spec["consequential"])


def _extract_json(text: str) -> dict | None:
    """Last complete {...} object in ``text`` (same rule as the
    probe: the prompt echo's example JSON comes first, the model's
    completion last)."""
    best: dict | None = None
    depth = 0
    start: int | None = None
    in_string = False
    escaped = False
    for i, ch in enumerate(text or ""):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start is not None:
                    try:
                        parsed = json.loads(text[start : i + 1])
                    except ValueError:
                        parsed = None
                    if isinstance(parsed, dict):
                        best = parsed
                    start = None
    return best


def parse_tool_call(text: str) -> dict | None:
    """Extract the model's tool call, or None when there is none.

    Two shapes are accepted. The flat form (``{"action": "set_timer",
    "minutes": 5}``) is what the system prompt asks for. The nested
    single-key form (``{"set_timer": {"minutes": 5}}``) is what the
    on-device model emits for set_timer through the production
    llama-cpp-python backend — the v3.8.0 llama-cli probe never
    produced it, so the shipped parser rejected every timer call the
    production backend made (Phase 2 probe: all three set_timer
    prompts, plus the v3.8.0 replay prompt). The nested form is
    normalised to the flat form here, so arg validation is identical
    for both shapes; anything else (unknown tool, non-dict args, a
    bare value) still returns None.
    """
    parsed = _extract_json(text)
    if not parsed:
        return None
    if isinstance(parsed.get("action"), str):
        return parsed
    if len(parsed) == 1:
        name, args = next(iter(parsed.items()))
        if isinstance(name, str) and isinstance(args, dict):
            return {"action": name, **args}
    return None


def _clean_number(value, lo: float, hi: float):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not (lo <= number <= hi):
        return None
    return number


def _clean_time(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    match = _TIME_RE.match(text)
    if not match:
        return None
    return f"{int(match.group(1)):02d}:{int(match.group(2)):02d}"


def _clean_category(value) -> str | None:
    if not isinstance(value, str):
        return None
    word = value.strip().lower()
    word = CATEGORY_SYNONYMS.get(word, word)
    return word if word in EXPENSE_CATEGORIES else None


_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def _clean_date(value, today: datetime.date | None = None) -> str | None:
    """A date argument -> ISO ``YYYY-MM-DD`` or None.

    Accepts the words "today" and "tomorrow" (the model need not
    know the calendar date — the prompt says so) and ISO dates.
    A date must be a real calendar date from today to
    :data:`DATE_MAX_DAYS_AHEAD` days ahead: a past date is a user
    error for a deadline or calendar event, never something to
    store, and a date years out is almost certainly a model slip
    (a wrong year digit). Rejected, never silently coerced.
    """
    if not isinstance(value, str):
        return None
    word = value.strip().lower()
    now = today or datetime.date.today()
    if word == "today":
        return now.isoformat()
    if word == "tomorrow":
        return (now + datetime.timedelta(days=1)).isoformat()
    match = _DATE_RE.match(word)
    if not match:
        return None
    try:
        day = datetime.date(int(match.group(1)), int(match.group(2)),
                            int(match.group(3)))
    except ValueError:
        return None
    if day < now or day > now + datetime.timedelta(
            days=DATE_MAX_DAYS_AHEAD):
        return None
    return day.isoformat()


_PNR_RE = re.compile(r"^\d{10}$")


def _clean_pnr(value) -> str | None:
    """A PNR is exactly 10 digits. An int is accepted (a PNR has
    no leading zero in practice) and normalised to its digit
    string; anything else is rejected, never truncated or padded."""
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text if _PNR_RE.match(text) else None


_TRAIN_NO_RE = re.compile(r"^\d{4,5}$")


def _clean_train_no(value) -> str | None:
    """An Indian train number is 4–5 digits. An int is accepted
    and normalised to its digit string; anything else is rejected."""
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text if _TRAIN_NO_RE.match(text) else None


def _clean_language(value) -> str | None:
    if not isinstance(value, str):
        return None
    word = value.strip().lower()
    word = LANGUAGE_SYNONYMS.get(word, word)
    return word if word in TRANSLATE_LANGUAGES else None


def _clean_quiz_subject(value) -> str | None:
    if not isinstance(value, str):
        return None
    word = " ".join(value.replace("_", " ").split()).strip().lower()
    word = QUIZ_SUBJECT_SYNONYMS.get(word, word)
    return word if word in QUIZ_SUBJECTS else None


def _clean_unit(value) -> str | None:
    """A unit the convert backend accepts — membership in
    :data:`CONVERT_UNITS` (the backend's own tables). Currency
    codes (usd, inr, ...) are NOT members: the backend handles
    currency through a separate live-rates path, so a currency
    pair is rejected here with a clear error instead of failing
    silently at execution time."""
    if not isinstance(value, str):
        return None
    word = value.strip().lower()
    return word if word in CONVERT_UNITS else None


def validate_tool_call(parsed: dict | None,
                       allowed=None) -> tuple[str | None, dict | None, str]:
    """Validate a parsed tool call against the allowlist.

    Returns ``(action, cleaned_args, error)`` — on success
    ``(action, args, "")``; on failure ``(None, None, reason)``.
    Nothing unvalidated ever reaches execution.

    ``allowed`` restricts the actions further than the module
    allowlist: pass the tool set the prompt actually listed (e.g.
    :data:`MULTI_TOOL_TOOLS` for the shipped multi-tool prompt).
    A model answer naming a tool that was not listed is refused —
    otherwise a 6-tool prompt could smuggle in a ``remember`` call
    whose free-text args the model gets wrong. ``None`` (the
    default) allows every tool in :data:`TOOLS`, which is what the
    single-tool routed path uses.

    Text args are normalised: underscores become spaces (the
    v3.8.0 probe showed the model emitting "favourite_colour" for
    "favourite colour", and a stored underscore key can never be
    recalled — ``answer_from_memory`` matches ``key in
    query.lower()`` — so this is a correctness fix, not cosmetics)
    and runs of whitespace collapse to one space.
    """
    if not isinstance(parsed, dict):
        return None, None, "no JSON object"
    action = parsed.get("action")
    if not isinstance(action, str) or action not in TOOLS:
        return None, None, f"unknown tool: {action!r}"
    if allowed is not None and action not in allowed:
        return None, None, f"tool not listed: {action!r}"
    spec = TOOLS[action]
    cleaned: dict = {}
    for name, (kind, constraint) in spec["args"].items():
        value = parsed.get(name)
        if kind == "int":
            lo, hi = constraint
            number = _clean_number(value, lo, hi)
            if number is None or int(number) != number:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = int(number)
        elif kind == "number":
            lo, hi = constraint
            number = _clean_number(value, lo, hi)
            if number is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = number
        elif kind == "time":
            when = _clean_time(value)
            if when is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = when
        elif kind == "category":
            category = _clean_category(value)
            if category is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = category
        elif kind == "date":
            day = _clean_date(value)
            if day is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = day
        elif kind == "pnr":
            pnr = _clean_pnr(value)
            if pnr is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = pnr
        elif kind == "train_no":
            train_no = _clean_train_no(value)
            if train_no is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = train_no
        elif kind == "language":
            language = _clean_language(value)
            if language is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = language
        elif kind == "quiz_subject":
            subject = _clean_quiz_subject(value)
            if subject is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = subject
        elif kind == "unit":
            unit = _clean_unit(value)
            if unit is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = unit
        elif kind == "text":
            if not isinstance(value, str) or not value.strip():
                return None, None, f"bad {name}: {value!r}"
            text = " ".join(value.replace("_", " ").split())
            text = _normalise_british_spelling(text)
            if len(text) > constraint:
                return None, None, f"{name} too long"
            cleaned[name] = text
    return action, cleaned, ""


def describe_proposal(action: str, args: dict, lang: str = "en") -> str:
    """The confirmation sentence spoken before a consequential tool
    runs — the user hears exactly what will happen, then says yes."""
    if action == "set_timer":
        minutes = args["minutes"]
        if lang in ("hi", "bho"):
            return f"{minutes} minute ka timer lagau?"
        return f"Set a timer for {minutes} minutes?"
    if action == "set_alarm":
        if lang in ("hi", "bho"):
            return f"{args['time']} ka alarm lagau?"
        return f"Set an alarm for {args['time']}?"
    if action == "add_expense":
        amount = args["amount"]
        amount_text = f"{amount:g}"
        if lang in ("hi", "bho"):
            return (
                f"₹{amount_text} ka kharcha {args['category']} me likh du?"
            )
        return f"Record an expense of ₹{amount_text} under {args['category']}?"
    if action == "remember":
        if lang in ("hi", "bho"):
            return (
                f"Yaad rakhun ki {args['key']} {args['value']} hai?"
            )
        return f"Remember that {args['key']} is {args['value']}?"
    if action == "add_reminder":
        if lang in ("hi", "bho"):
            return (
                f"{args['time']} baje yaad dilau: {args['text']}?"
            )
        return f"Remind you at {args['time']} to {args['text']}?"
    # PETER 5.0 Phase 3 task 3.6: proposals for the new
    # consequential tools. Same shape as above — the user hears
    # exactly what will happen, then says yes. Read-only tools
    # never reach this function (the caller only proposes
    # consequential calls), so they need no entry here.
    if action == "add_deadline":
        if lang in ("hi", "bho"):
            return (
                f"{args['subject']} ki deadline {args['date']} ko "
                "likh du?"
            )
        return (
            f"Add a deadline for {args['subject']} on {args['date']}?"
        )
    if action == "add_habit":
        # PETER 6.0 Phase 8: the confirmation names the habit
        # exactly as it will be stored — no leading article (see
        # ``peter.habits.normalize_habit_name``).
        from .habits import normalize_habit_name

        name = normalize_habit_name(args["name"])
        if lang in ("hi", "bho"):
            return f"{name} aadat shuru karu?"
        return f"Add a habit called {name}?"
    if action == "mark_habit_done":
        from .habits import normalize_habit_name

        name = normalize_habit_name(args["name"])
        if lang in ("hi", "bho"):
            return f"{name} aaj poori hui, likh du?"
        return f"Mark the habit {name} as done for today?"
    if action == "take_note":
        if lang in ("hi", "bho"):
            return f"Note likh du: {args['text']}?"
        return f"Take a note: {args['text']}?"
    if action == "set_brightness":
        if lang in ("hi", "bho"):
            return f"Brightness {args['level']} kar du?"
        return f"Set the brightness to {args['level']}?"
    if action == "create_calendar_event":
        if lang in ("hi", "bho"):
            return (
                f"{args['date']} ko {args['time']} baje calendar me "
                f"{args['title']} likh du?"
            )
        return (
            f"Add {args['title']} to your calendar on {args['date']} "
            f"at {args['time']}?"
        )
    if action == "call_contact":
        if lang in ("hi", "bho"):
            return f"{args['name']} ko call karu?"
        return f"Call {args['name']}?"
    return f"Do this: {action} {args}?"
