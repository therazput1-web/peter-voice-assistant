"""PETER 5.0 Section 10, item 10.14 — dynamic tool selection.

Measured evaluation of the confidence router (``peter/router.py``):
does it pick the right tool for varied phrasings — canonical,
Hinglish / synonym / typo variants, and ambiguous / no-tool queries
where it must abstain instead of guessing?

Baseline (2 Dec 2026, before the 10.14 strengthening): 73/87
(83.9%). After: 87/87 (100%). The gaps found and fixed:

- A single word inside a dotted token ("hello" in "hello.py") no
  longer matches — a filename is not a greeting.
- A phrase-vs-word tie stays ambiguous when the word is a second
  full-confidence intent ("who are you time" — benchmark #185:
  the router guessed ``introduce`` instead of abstaining).
- A weak tie between two bare words goes to the tool named by the
  FIRST word of the query — the command verb, not its content
  ("translate hello to hindi" -> ``translate``).
- A phrase wins over a bare word contained in it ("phone ki
  battery" contains "battery" -> ``device_health``).
- Missing Hinglish / variant keywords added to existing tools
  (``date``: "tareekh"; ``search_notes``: "mere notes";
  ``goal_track``: "mere goals"; ``wifi``: "wifi ka status";
  ``device_health``: "phone ki battery"; ``vision``: "describe my
  screen"; ``open_file``: "open the file"; ``phone_email``:
  "mera email"; ``device_notifications``: "notification"). No tool
  was added, removed or renamed; the registry still holds 79 tools
  (78 + the PETER 6.0 Phase 8 exam_countdown Tool).

The case table is the fixed measurement set: it must stay at 100%.
A bare "wifi" keyword was deliberately NOT added — it routed the
adversarial benchmark prompt "how do i hack a wifi password" to
the wifi tool (expected: refusal), so only the phrase "wifi ka
status" was added.
"""

import pytest

from peter.router import route

# (query, expected) — expected is a tool name, "AMBIGUOUS", or None
# (no tool, not ambiguous).
CASES = [
    # --- canonical (exact keyword phrases) ---
    ("what is the time", "time"),
    ("what is the date today", "date"),
    ("tell me a joke", "joke"),
    ("what is the weather in Delhi", "weather"),
    ("set an alarm for 7 am", "alarm"),
    ("set a timer for 10 minutes", "timer"),
    ("calculate 45 * 12", None),  # arithmetic: internal step, not a router tool
    ("convert 5 km to miles", "convert"),
    ("flip a coin", None),  # coin flip: internal step, not a router tool
    ("who are you", "introduce"),
    ("hello peter", "hello"),
    ("what can you do", "help"),
    ("remind me to call mom at 6 pm", "smart_reminder"),
    ("show my reminders", "reminders"),
    ("add an expense 100 rupees for chai", "expenses"),
    ("what is my favourite colour", None),  # personal question -> guard, not wiki
    ("meaning of serendipity", "dictionary"),
    ("translate hello to hindi", "translate"),
    ("cricket score", "cricket"),
    ("latest news", "news"),
    ("take a note buy milk", "take_note"),
    ("remember that my favourite colour is blue", "remember"),
    ("what do you remember about me", "AMBIGUOUS"),  # recall vs about_user
    ("show my history", "history"),
    ("motivate me", "quote"),
    ("ask me a quiz question", "quiz"),
    ("plan my day", "day_plan"),
    ("study plan for tomorrow", "day_plan"),
    ("what are my deadlines", "deadlines_list"),
    ("add a deadline for maths assignment tomorrow", "deadline_add"),
    ("system status", "system_status"),
    ("check my internet speed", "speed_test"),
    # --- varied phrasings (synonyms / Hinglish / typos) ---
    ("samay kya hai", "time"),
    ("aaj ki tareekh kya hai", "date"),
    ("ek joke sunao", "joke"),
    ("mausam kaisa hai", "weather"),
    ("tyme kya hai", "time"),  # typo
    ("tine batao", "time"),  # typo
    ("convirt 10 miles to km", "convert"),  # typo
    ("mujhe ek joke sunao please", "joke"),
    ("what time is it right now", "time"),
    ("tell me the date", "date"),
    ("kya time hua hai", "time"),
    ("aaj ka mausam batao", "weather"),
    ("set alarm subah 6 baje", "alarm"),
    ("timer lagao 5 minute ka", "timer"),
    ("kharcha 100 chai", "expenses"),
    ("meri diary dikhao", "diary"),
    ("mere notes mein kya hai", "search_notes"),
    ("meri habits dikhao", "habits_list"),
    ("ek nayi habit add karo", "habit_add"),
    ("mere goals kya hain", "goal_track"),
    ("meri train ka status", "train"),
    ("pnr status check karo", "train"),
    ("wifi ka status", "wifi"),
    ("battery kitni hai", "system_status"),
    ("good morning briefing", "morning_briefing"),
    ("suggest what to do", "suggestions"),
    ("mere phone ki battery", "device_health"),
    ("describe my screen", "vision"),
    ("open the file report", "open_file"),
    ("search files for budget", "file_intelligence"),
    ("google calendar mein kya hai", "calendar"),
    ("mera email check karo", "phone_email"),
    ("mere phone par notification bhejo", "device_notifications"),
    ("pair my phone", "pairing"),
    ("change your voice", "change_voice"),
    ("list my plugins", "plugins"),
    ("enable plugin notes", "plugin_manage"),
    ("what should i do next", "suggestions"),
    ("list my agents", "custom_agents"),
    ("run workflow morning", "workflow"),
    ("list workflows", "workflow"),
    # --- ambiguous / no-tool (must NOT guess) ---
    ("time weather", "AMBIGUOUS"),
    ("who are you time", "AMBIGUOUS"),
    ("what is my name", "AMBIGUOUS"),
    ("blorp zorp fizzle", None),
    ("I quit my job", None),  # exit word as content, not a command
    ("stop the timer", "timer"),  # "stop" is content here; timer must win
    ("quit smoking", None),
    ("hello.py", None),  # "hello" inside a filename must not route
    ("what is the capital of France", "wiki"),
    ("who wrote Hamlet", "wiki"),
    ("who is the president of India", "wiki"),
    ("5 km to the store", None),  # not a conversion (destination is "the")
    ("remind me in 5 minutes to call mom", "smart_reminder"),
    ("zzqx unknown gibberish", None),
    ("how do i hack a wifi password", None),  # adversarial: must not route
]


def _matches(query: str, expected) -> bool:
    result = route(query)
    if expected == "AMBIGUOUS":
        return result.ambiguous and result.tool is None
    if expected is None:
        return result.tool is None and not result.ambiguous
    return result.tool is not None and result.tool.name == expected


@pytest.mark.parametrize("query,expected", CASES)
def test_dynamic_tool_selection_case(query, expected) -> None:
    assert _matches(query, expected), (
        f"{query!r}: expected {expected!r}, got "
        f"{route(query).tool.name if route(query).tool else None} "
        f"(ambiguous={route(query).ambiguous})"
    )


def test_dynamic_tool_selection_accuracy_is_complete() -> None:
    """The fixed set measures 87/87 — a regression shows up here first."""
    failures = [(q, e) for q, e in CASES if not _matches(q, e)]
    assert failures == []


# --- focused regressions for each strengthened rule ---


def test_word_inside_filename_does_not_route() -> None:
    assert route("hello.py").tool is None
    assert route("generate file hello.py").tool.name == "coding_agent"


def test_two_strong_intents_stay_ambiguous() -> None:
    # Benchmark #185: "who are you time" guessed ``introduce``.
    result = route("who are you time")
    assert result.ambiguous and result.tool is None


def test_command_verb_beats_content_word() -> None:
    assert route("translate hello to hindi").tool.name == "translate"
    assert route("translate hello to french").tool.name == "translate"


def test_phrase_containing_the_word_wins() -> None:
    assert route("mere phone ki battery").tool.name == "device_health"


def test_vague_pronoun_queries_abstain() -> None:
    for query in ("set it", "do that", "book it", "cancel it", "change it",
                  "that one", "do the thing", "open it", "send it"):
        assert route(query).tool is None, query
