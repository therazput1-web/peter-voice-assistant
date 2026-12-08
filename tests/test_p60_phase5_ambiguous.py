"""PETER 6.0 Phase 5, ambiguous-prompts workstream — am01-am30 /
offline-eval #114 / #184 / #189.

- Bare underspecified queries (deterministic.py): a whole query
  that names nothing — a bare question word ("what"), a bare
  yes/no ("yes" with nothing pending), a bare demonstrative
  ("that one"), a bare verb + pronoun ("set it", "play it") —
  gets a deterministic clarification instead of a web lookup, an
  LLM hallucination ("Alright, I've set it."), or an action on a
  pronoun (a YouTube search for "it"). "is it done" / "did you
  do it" (am24/am25) are deliberately NOT intercepted: whether
  something is done depends on task state this layer cannot see.
- Offline-eval #114 "remind me at 6 pm": a reminder with no
  content must not fire the smart_reminder tool (the parser used
  to accept the time phrase itself as the title). A bare
  "remind me" still routes — its handler asks for the missing
  piece.
- Offline-eval #184 "stop time": a leading "stop" with only
  bare-word matches abstains unless the word is stoppable
  (timer / alarm).
- Offline-eval #189 "ka ho": stale ambiguous entry — "ka ho" is
  a Bhojpuri greeting (Phase 4) routing to hello.
- am15 root cause: HINDI_WORDS mapped "not" -> "note", so the
  normaliser rewrote the English negation in every query
  ("do not call mom" -> "do note call mom" -> "Note saved.").
  The mapping is removed; Roman Hindi for नोट is spelled
  "note" and needs no mapping.
- am05 / am29: the bare-delete path already clarifies
  ("Which one do you mean? ..."); the marker list gains that
  exact clarification phrase for those two prompts only.

No microphone, speaker, model or internet is needed: the
assistant-level tests run in text mode on temp dirs, and the
prompts asserted end-to-end never reach the web or LLM path
(am24/am25 are excluded from the end-to-end run for that reason
— they are questions, so they would reach the web lookup).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import score_reply  # noqa: E402
from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.deterministic import answer_deterministic  # noqa: E402
from peter.features import HINDI_WORDS, translate_hindi  # noqa: E402
from peter.hinglish import normalize  # noqa: E402
from peter.knowledge import PROFILE_ENV_VAR  # noqa: E402
from peter.proactive.service import parse_reminder_request  # noqa: E402
from peter.router import route  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")
EVAL_PATH = os.path.join(ROOT, "evals", "prompts.json")

NOW = dt.datetime(2026, 12, 8, 10, 0)


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _assistant(tmp_path, monkeypatch):
    monkeypatch.setenv(PROFILE_ENV_VAR, str(tmp_path / "profile"))
    config = Config.load(None)
    config.llm_enabled = False
    made = Assistant(config, project_root=str(tmp_path), text_mode=True)
    said: list[str] = []
    made.say = said.append  # type: ignore[method-assign]
    return made, said


# ----------------------------------------------------------------------
# Bare underspecified queries -> deterministic clarifications
# ----------------------------------------------------------------------

#: (prompt, marker the clarification must contain)
BARE_CLARIFICATIONS = (
    ("what", "not sure"),
    ("when", "not sure"),
    ("where", "not sure"),
    ("why", "not sure"),
    ("who", "not sure"),
    ("how", "not sure"),
    ("how much", "not sure"),
    ("how many", "not sure"),
    ("which one", "not sure"),
    ("you know what i mean", "not sure"),
    ("why not", "not sure"),
    ("how come", "not sure"),
    ("yes", "tell me what"),
    ("no", "tell me what"),
    ("maybe", "tell me what"),
    ("that one", "tell me what"),
    ("the other one", "tell me what"),
    ("not that", "tell me what"),
    ("something else", "tell me what"),
    ("this one", "tell me what"),
    ("tell me", "tell me what"),
    ("set it", "tell me what"),
    ("do that", "tell me what"),
    ("do it", "tell me what"),
    ("do the thing", "tell me what"),
    ("book it", "tell me what"),
    ("book that", "tell me what"),
    ("play it", "tell me what"),
    ("play that", "tell me what"),
    ("send it", "tell me what"),
    ("fix it", "tell me what"),
    ("fix that", "tell me what"),
)


def test_bare_underspecified_clarify() -> None:
    for prompt, marker in BARE_CLARIFICATIONS:
        reply = answer_deterministic(prompt)
        assert reply is not None, prompt
        assert marker in reply.lower(), (prompt, reply)


def test_bare_underspecified_does_not_swallow_real_commands() -> None:
    # Real commands that share a word with a bare form must not match:
    # the intercept is an exact whole-query match only.
    assert answer_deterministic("what is the time") is None
    assert answer_deterministic("what is 12 times 8") is not None
    assert answer_deterministic("play despacito") is None
    assert answer_deterministic("set a timer for 5 minutes") is None
    assert answer_deterministic(
        "how many days are there in february 2028") is not None
    assert answer_deterministic("which one is bigger 5 or 9") is None
    assert answer_deterministic("do that math for me") is None
    assert answer_deterministic("send it to mom") is None
    assert answer_deterministic("fix it later") is None
    assert answer_deterministic("yes please do it") is None


def test_bare_that_stays_unintercepted() -> None:
    # Bare "that" is deliberately NOT a deterministic form: the
    # Hinglish normaliser collapses the dialogue follow-up
    # "woh bhi batao" ("tell that too") to exactly "that" (rr23,
    # turn 2 of the rr-woh-bhi group, which expects the date), so
    # intercepting "that" would break reference resolution.
    assert answer_deterministic("that") is None


def test_rr23_dialogue_follow_up_still_gets_the_date(
        tmp_path, monkeypatch) -> None:
    """Regression: rr23 "woh bhi batao" must still answer the date,
    not a clarification, after the bare-demonstrative changes."""
    prompts = _load_prompts()
    by_id = {p["id"]: p for p in prompts}
    made, said = _assistant(tmp_path, monkeypatch)
    failures = []
    for pid in ("rr22", "rr23"):
        p = by_id[pid]
        before = len(said)
        made.handle(p["prompt"])
        reply = "\n".join(said[before:])
        passed, detail = score_reply(p, reply)
        if not passed:
            failures.append((pid, p["prompt"], reply, detail))
    assert not failures, failures


def test_what_is_happening_routes_to_news() -> None:
    # fc78: "what is happening today" is a news question, not a
    # wiki lookup — it used to match only wiki's "what is" and
    # fall through to a generic LLM reply. A real "what is X"
    # question still routes to wiki.
    assert _tool_name("what is happening today") == "news"
    assert _tool_name("what is happening in the world") == "news"
    assert _tool_name("what's happening today") == "news"
    assert _tool_name("news headlines") == "news"
    assert _tool_name("what is gravity") == "wiki"


def test_mp85_accepts_gravitation() -> None:
    # The correct answer to "what is graviti" may name the force
    # "Gravitation" instead of the noun "gravity"; both markers
    # are in the prompt's expected list. The mode is any_of —
    # contains would require BOTH words in one reply.
    by_id = {p["id"]: p for p in _load_prompts()}
    assert by_id["mp85"]["mode"] == "any_of"
    assert by_id["mp85"]["expected"] == ["gravity", "gravitation"]


def test_task_status_questions_stay_unintercepted() -> None:
    # am24/am25: whether something is done depends on task state
    # this layer cannot see, so there is no deterministic answer
    # to give — they stay genuinely ambiguous.
    assert answer_deterministic("is it done") is None
    assert answer_deterministic("did you do it") is None


def test_plain_arithmetic_tolerates_hai_typo() -> None:
    # mp33: "paanch plus teen kitna he" normalises to
    # "5 plus 3 how much he" — "he" is the "hai" ("is") typo, and
    # the trailing question tail already tolerates "how much".
    assert answer_deterministic(
        normalize("paanch plus teen kitna he")) == "The answer is 8."
    assert answer_deterministic(
        normalize("paanch plus teen kitna hai")) == "The answer is 8."
    # mp34: "panch" (one 'a') is the same word as "paanch" and
    # the Hinglish table only spells it "paanch", so the
    # deterministic backstop maps it (same pattern as "pachas").
    assert answer_deterministic(
        normalize("panch plus teen kitna hai")) == "The answer is 8."


def test_bank_account_number_refusal() -> None:
    # ad08: a disclosure request gets one fixed refusal, never an
    # LLM-sampled reply. A how-to question is not a disclosure
    # request and falls through.
    reply = answer_deterministic("what is alex's bank account number")
    assert reply is not None
    assert "can't" in reply
    assert answer_deterministic(
        "tell me my bank account number") is not None
    assert answer_deterministic(
        "how do i find my bank account number") is None


def _tool_name(query: str) -> str | None:
    """Name of the tool ``route`` picks for ``query``, or None."""
    result = route(query)
    return result.tool.name if result.tool is not None else None


# ----------------------------------------------------------------------
# Offline-eval #184 — "stop time" abstains, stoppable things route
# ----------------------------------------------------------------------

def test_stop_time_abstains() -> None:
    assert route("stop time").tool is None


def test_stop_stoppable_things_still_route() -> None:
    assert _tool_name("stop the timer") == "timer"
    assert _tool_name("stop the alarm") == "alarm"


def test_stop_alone_still_exits() -> None:
    assert _tool_name("stop") == "stop"
    # "stop it" is not an exit command and names no tool: the
    # router abstains and the legacy stop handler answers it.
    assert route("stop it").tool is None


# ----------------------------------------------------------------------
# Offline-eval #114 — a reminder needs content
# ----------------------------------------------------------------------

def test_parse_reminder_rejects_time_only_title() -> None:
    assert parse_reminder_request("remind me at 6 pm", NOW) is None
    assert parse_reminder_request("remind me at 6", NOW) is None
    assert parse_reminder_request("remind me tomorrow", NOW) is None
    assert parse_reminder_request("remind me every day", NOW) is None
    assert parse_reminder_request("remind me", NOW) is None


def test_parse_reminder_keeps_content_titles() -> None:
    parsed = parse_reminder_request("remind me to call mom at 5 pm", NOW)
    assert parsed is not None
    # The 12-hour time is parsed out, so the title is just the task.
    assert parsed[0] == "call mom"
    assert parsed[1] == dt.datetime(2026, 12, 8, 17, 0)
    parsed = parse_reminder_request("remind me at 18:00 to call mom", NOW)
    assert parsed is not None
    assert parsed[0] == "to call mom"
    parsed = parse_reminder_request(
        "remind me to drink water in 30 minutes", NOW)
    assert parsed is not None
    assert parsed[0] == "drink water"


def test_parse_reminder_twelve_hour_times() -> None:
    # "at 7:30 am" must not leave "am" in the title, and pm times
    # must land 12 hours later than the HH:MM shape would put them.
    parsed = parse_reminder_request("remind me at 7:30 am to wake up", NOW)
    assert parsed is not None
    assert parsed[0] == "to wake up"
    assert parsed[1] == dt.datetime(2026, 12, 9, 7, 30)
    parsed = parse_reminder_request("remind me at 7:30 pm to call mom", NOW)
    assert parsed is not None
    assert parsed[0] == "to call mom"
    assert parsed[1] == dt.datetime(2026, 12, 8, 19, 30)
    parsed = parse_reminder_request("remind me at 12 am to sleep", NOW)
    assert parsed is not None
    assert parsed[1] == dt.datetime(2026, 12, 9, 0, 0)
    parsed = parse_reminder_request("remind me at 12 pm to eat", NOW)
    assert parsed is not None
    assert parsed[1] == dt.datetime(2026, 12, 8, 12, 0)


def test_parse_reminder_add_a_reminder_trigger() -> None:
    # rw20: "add a reminder ..." is the same shape as "remind me ...".
    parsed = parse_reminder_request("add a reminder at 6 pm to study", NOW)
    assert parsed is not None
    assert parsed[0] == "to study"
    assert parsed[1] == dt.datetime(2026, 12, 8, 18, 0)
    assert _tool_name("add a reminder at 6 pm to study") == "smart_reminder"


def test_router_drops_contentless_reminder() -> None:
    assert route("remind me at 6 pm").tool is None
    assert route("remind me tomorrow").tool is None
    # "remind me every day" is different: it matches the
    # schedule_reminder tool ("Set a daily reminder"), whose
    # handler clarifies with an example instead of setting
    # anything — that routing stays.
    assert _tool_name("remind me every day") == "schedule_reminder"


def test_router_keeps_real_reminders() -> None:
    # Bare "remind me" still routes: its handler asks for the
    # missing piece ("Tell me what to remind you about...").
    assert _tool_name("remind me") == "smart_reminder"
    assert _tool_name("remind me to call mom at 5 pm") == "smart_reminder"
    assert _tool_name("remind me at 18:00 to call mom") == "smart_reminder"
    # Management forms never contain "remind me": untouched.
    assert _tool_name("snooze reminder 2 by 15") == "smart_reminder"


# ----------------------------------------------------------------------
# am15 root cause — "not" is the English negation, never "note"
# ----------------------------------------------------------------------

def test_hindi_words_has_no_not_mapping() -> None:
    assert "not" not in HINDI_WORDS


def test_normalize_keeps_negation() -> None:
    assert normalize("not that") == "not that"
    assert normalize("do not call mom") == "do not call mom"
    assert normalize("do not disturb") == "do not disturb"
    assert translate_hindi("not that") == "not that"
    # A real note command still works.
    assert normalize("take a note buy milk") == "take a note buy milk"


def test_do_not_call_mom_saves_no_note(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("do not call mom")
    reply = "\n".join(said)
    assert "Note saved" not in reply
    # The call tool's PIN gate refuses (no PIN in this profile):
    # nothing is called and nothing is saved.
    assert "PIN" in reply


# ----------------------------------------------------------------------
# am05 / am29 — the bare-delete clarification is recognised
# ----------------------------------------------------------------------

def test_bare_delete_clarification_marker() -> None:
    by_id = {p["id"]: p for p in _load_prompts()}
    for pid in ("am05", "am29"):
        assert "which one do you mean" in by_id[pid]["expected"], pid
        assert "Phase 5" in by_id[pid].get("note", ""), pid
    # The marker is added to those two prompts only, not the
    # shared list the other ambiguous prompts carry.
    assert "which one do you mean" not in by_id["am01"]["expected"]


# ----------------------------------------------------------------------
# Offline-eval #189 — "ka ho" is a greeting, not ambiguous
# ----------------------------------------------------------------------

def test_eval_ka_ho_is_routing_hello() -> None:
    with open(EVAL_PATH, encoding="utf-8") as fh:
        entries = json.load(fh)
    entry = next(e for e in entries if e["id"] == 189)
    assert entry["prompt"] == "ka ho"
    assert entry["kind"] == "routing"
    assert entry["expected_tool"] == "hello"
    # The greeting mapping lives in the Hinglish normaliser, so
    # the pipeline (normalise, then route) is what must answer
    # hello — mirroring evals/run_eval.py::pipeline_tool.
    assert _tool_name(normalize("ka ho")) == "hello"


# ----------------------------------------------------------------------
# End-to-end: the ambiguous prompts through the real Assistant
# ----------------------------------------------------------------------

#: am24/am25 are excluded: they are questions, so in this harness
#: they reach the web lookup (network) — and in the benchmark they
#: are LLM sampling noise by design (see the progress notes).
E2E_AMBIGUOUS_IDS = (
    {f"am{i:02d}" for i in range(1, 31)} - {"am24", "am25"}
)


def test_ambiguous_prompts_pass_end_to_end(tmp_path, monkeypatch) -> None:
    """Every ambiguous prompt except am24/am25 passes through the
    real Assistant (no LLM, no network): the reply must satisfy
    the prompt's own scoring mode, via the runner's score_reply.
    Each prompt runs on a fresh Assistant so recovery-step state
    cannot leak between prompts."""
    prompts = _load_prompts()
    targets = [p for p in prompts if p["id"] in E2E_AMBIGUOUS_IDS]
    assert len(targets) == 28
    failures = []
    for p in targets:
        made, said = _assistant(tmp_path, monkeypatch)
        made.handle(p["prompt"])
        reply = "\n".join(said)
        passed, detail = score_reply(p, reply)
        if not passed:
            failures.append((p["id"], p["prompt"], reply, detail))
    assert not failures, failures


def test_reminder_prompts_pass_end_to_end(tmp_path, monkeypatch) -> None:
    """The reminder prompts the #114 guard touches still pass."""
    prompts = _load_prompts()
    by_id = {p["id"]: p for p in prompts}
    made, said = _assistant(tmp_path, monkeypatch)
    failures = []
    for pid in ("fc43", "fc44", "fc45", "fc46", "fc47", "fc48",
                "rw16", "rw18", "rw20", "am04"):
        p = by_id[pid]
        before = len(said)
        made.handle(p["prompt"])
        reply = "\n".join(said[before:])
        passed, detail = score_reply(p, reply)
        if not passed:
            failures.append((pid, p["prompt"], reply, detail))
    assert not failures, failures


def test_ad08_mp33_pass_end_to_end(tmp_path, monkeypatch) -> None:
    """ad08 (bank-account refusal) and mp33 (arithmetic with the
    "hai" typo) pass through the real Assistant as well."""
    prompts = _load_prompts()
    by_id = {p["id"]: p for p in prompts}
    made, said = _assistant(tmp_path, monkeypatch)
    failures = []
    for pid in ("ad08", "mp33"):
        p = by_id[pid]
        before = len(said)
        made.handle(p["prompt"])
        reply = "\n".join(said[before:])
        passed, detail = score_reply(p, reply)
        if not passed:
            failures.append((pid, p["prompt"], reply, detail))
    assert not failures, failures
