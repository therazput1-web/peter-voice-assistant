"""PETER 6.0 Phase 17, workstream 4 — deterministic expansion:
daypart greetings (P1), language switching (P2), stopwatch chain
(P3), chance / fact / text tools (P4), LLM settings trio (P5),
safety / power / routine / quiet (P6), Tamil story + good morning
(P7), Hinglish fact (P8).

- P1: 5 new prompts (gf03, gf04, dv41, dv42, bh106). "good
  evening" / "good afternoon" are new hello triggers in
  peter/skills.py; "शुभ संध्या" / "शुभ प्रभात" are new
  _DEVANAGARI_PHRASES entries and "shubh sandhya" a new _PHRASES
  entry in peter/hinglish.py. All fell through before (fallback
  or a "Did you mean 'good morning'?" suggestion).
- P2: 5 new prompts (lg01-lg05) in the NEW "language" category.
  "speak hindi" / "speak english" / "speak bhojpuri" /
  "bhojpuri mein bolo" already routed; "hindi mein bolo" is
  fixed by a new _PHRASES entry ("mein" -> "in" ate the
  trigger). These mutate ctx.lang, so they sit at the absolute
  end of prompts.json (see test_end_of_file_placement).
- P3: 3 new prompts (rw55-rw57), dialogue "rw-stopwatch". No
  code change: the stopwatch handler in peter/extras.py had
  zero benchmark coverage.
- P4: 5 new prompts (gf05, gf06, of31-of33), prompts only. The
  handlers already answered correctly; only the rows were
  missing. "roll 2 dice" uses digits: "roll two dice" rolls
  ONE die (_first_int reads digits only).
- P5: 3 new prompts (stg01-stg03) in the NEW "settings"
  category. No code change. "turn llm off" is the last prompt
  in the file: it disables the LLM for anything after it.
- P6: 6 new prompts (rw58-rw63), no code change. "shut down" /
  "restart" always take the cancel branch in the benchmark
  (ask() returns ""); the wipe prompt pins the arming half
  only — the confirm step is never prompted.
- P7: 2 new prompts (tm41, tm42). tm41 needs the new
  "ஒரு கதை சொல்" _TAMIL_PHRASES entry; tm42 already works via
  the existing "வணக்கம்" -> "hello" entry (no code change).
- P8: 1 new prompt (hg07). The "ek fact" trigger in
  peter/extras.py was dead for Roman input ("ek" -> "1"); a
  new _PHRASES entry fixes it.

30 new prompts: 1469 -> 1499 total. No microphone, model or
network is needed for the unit-level tests: the
Assistant-level tests run in text mode on temp dirs. Live
behaviour of every new prompt was probe-verified through the
real text-mode Assistant before it was added (see
~/workspace/peter-phase60-17/expansion/apply-progress.md).
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import score_reply  # noqa: E402
from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.hinglish import normalize  # noqa: E402
from peter.skills import _STORIES  # noqa: E402
from tests.test_benchmark_prompts import NEW_PHASE17_IDS  # noqa: E402
from peter.knowledge import PROFILE_ENV_VAR  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")

_FALLBACK = "did not understand"
_DAYPARTS = ("Good morning", "Good afternoon", "Good evening", "Good night")


def _assistant(tmp_path, monkeypatch):
    monkeypatch.setenv(PROFILE_ENV_VAR, str(tmp_path / "profile"))
    made = Assistant(Config.load(None), project_root=str(tmp_path),
                     text_mode=True)
    said: list[str] = []
    made.say = said.append  # type: ignore[method-assign]
    # Mirror the benchmark's Phase 8 stub (run_benchmark.py):
    # a handler that asks a follow-up calls listen() -> input(),
    # which blocks (and under pytest raises OSError). Returning
    # "" is what the power prompts need: ask() sees an empty
    # reply and takes the cancel branch.
    made.listen = lambda: ""  # type: ignore[method-assign]
    return made, said


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _prompt_by_id(pid):
    return {p["id"]: p for p in _load_prompts()}[pid]


def _assert_scored(pid: str, reply: str) -> None:
    passed, _detail = score_reply(_prompt_by_id(pid), reply)
    assert passed, pid


def _assert_daypart_greeting(reply: str, pid: str) -> None:
    assert reply, pid
    assert _FALLBACK not in reply, pid
    assert "did you mean" not in reply.lower(), pid
    assert any(part in reply for part in _DAYPARTS), (pid, reply)


def _assert_not_fallback(reply: str, pid: str) -> None:
    assert reply, pid
    assert _FALLBACK not in reply, pid
    assert "did you mean" not in reply.lower(), pid


# ----------------------------------------------------------------------
# P1 — Daypart greetings: gf03, gf04, dv41, dv42, bh106
# ----------------------------------------------------------------------

def test_daypart_greeting_triggers(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    for prompt, pid in (("good evening", "gf03"),
                        ("good afternoon", "gf04"),
                        ("शुभ संध्या", "dv41"),
                        ("shubh sandhya", "bh106")):
        made.handle(prompt)
        _assert_daypart_greeting(said[-1], pid)
        _assert_scored(pid, said[-1])


def test_devanagari_good_morning_briefing(tmp_path, monkeypatch) -> None:
    # "शुभ प्रभात" routes to the good-morning briefing, like
    # English "good morning" (rw27) — not to the greeting skill.
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("शुभ प्रभात")
    assert "good morning" in said[-1].lower(), "dv42"
    _assert_scored("dv42", said[-1])


def test_daypart_normaliser() -> None:
    # Devanagari / Roman dayparts pass through normalize()
    # untouched, so the phrase tables must map them.
    assert normalize("शुभ संध्या") == "good evening"
    assert normalize("शुभ प्रभात") == "good morning"
    assert normalize("shubh sandhya") == "good evening"


def test_good_evening_triggers_do_not_shadow() -> None:
    # Zero existing keywords are substrings of the new triggers
    # (verified statically at apply time over all commands); the
    # check below excludes the hello command's own keywords (the
    # new triggers themselves), so it only fails if some OTHER
    # command could shadow them.
    import peter.skills  # noqa: F401  (registers the commands)

    from peter.skill_registry import COMMANDS

    for cmd in COMMANDS:
        if cmd["handler"].__name__ == "hello":
            continue
        for trigger in ("good evening", "good afternoon"):
            hits = [k for k in cmd["keywords"] if k in trigger]
            assert not hits, (cmd["handler"].__name__, trigger, hits)


# ----------------------------------------------------------------------
# P2 — Language switching: lg01-lg05
# ----------------------------------------------------------------------

def test_language_switches(tmp_path, monkeypatch) -> None:
    # Each prompt runs on a FRESH assistant: the switch mutates
    # ctx.lang, so a shared assistant would answer the later
    # prompts in the wrong language.
    cases = (("speak hindi", "lg01", "hi-IN"),
             ("hindi mein bolo", "lg02", "hi-IN"),
             ("speak bhojpuri", "lg03", "bho-IN"),
             ("bhojpuri mein bolo", "lg04", "bho-IN"),
             ("speak english", "lg05", "en-IN"))
    for prompt, pid, code in cases:
        made, said = _assistant(tmp_path, monkeypatch)
        made.handle(prompt)
        assert code in said[-1], (pid, said[-1])
        _assert_scored(pid, said[-1])


def test_language_switch_contamination(tmp_path, monkeypatch) -> None:
    # Documents WHY the lg prompts sit at the end of prompts.json:
    # after "speak hindi", later prompts answer in Hindi.
    # PETER 6.0 Phase 18: the old assertion ("नमस्ते" in the reply)
    # was time-of-day dependent — the Hindi daypart greeting is
    # "नमस्ते" only in the afternoon (12:00-17:00); mornings answer
    # "सुप्रभात", evenings "शुभ संध्या", nights "शुभ रात्रि". The
    # suite failed on evening runs for that reason alone. The intent
    # here is "answered in Hindi", so assert Devanagari script
    # instead — true at every hour, still false when the switch fails
    # (the reply would be English, with no Devanagari in it).
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("speak hindi")
    made.handle("hello")
    assert any("\u0900" <= ch <= "\u097f" for ch in said[-1]), said[-1]


def test_hindi_mein_bolo_normaliser() -> None:
    # The phrase pass runs before the "mein" -> "in" word swap.
    assert normalize("hindi mein bolo") == "speak hindi"


# ----------------------------------------------------------------------
# P3 — Stopwatch dialogue chain: rw55-rw57
# ----------------------------------------------------------------------

def test_stopwatch_dialogue(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("start stopwatch")
    assert "Stopwatch started" in said[-1], "rw55"
    _assert_scored("rw55", said[-1])
    made.handle("stop stopwatch")
    assert "Stopwatch stopped at" in said[-1], "rw56"
    _assert_scored("rw56", said[-1])
    made.handle("reset stopwatch")
    assert "Stopwatch reset" in said[-1], "rw57"
    _assert_scored("rw57", said[-1])
    # The chain leaves the module-global stopwatch clean: stopped
    # and zeroed, so the next pass starts from the same state.
    made.handle("stopwatch")
    assert "not running" in said[-1], said[-1]


# ----------------------------------------------------------------------
# P4 — Chance / fact / text tools: gf05, gf06, of31-of33
# ----------------------------------------------------------------------

def test_chance_and_fact_prompts(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("toss a coin")
    assert said[-1].strip() in ("Heads!", "Tails!"), "gf05"
    _assert_scored("gf05", said[-1])
    made.handle("tell me an interesting fact")
    assert "Here is a fact:" in said[-1], "gf06"
    _assert_not_fallback(said[-1], "gf06")
    _assert_scored("gf06", said[-1])
    made.handle("roll 2 dice")
    assert "total" in said[-1], "of31"
    _assert_scored("of31", said[-1])
    made.handle("choose between tea and coffee")
    assert "I pick" in said[-1], "of32"
    _assert_scored("of32", said[-1])
    made.handle("how many words in the quick brown fox")
    assert "3 words" in said[-1], "of33"
    _assert_scored("of33", said[-1])


def test_roll_two_dice_rolls_one(tmp_path, monkeypatch) -> None:
    # Documents the known limitation (analysis §7): "roll two
    # dice" rolls ONE die because _first_int reads digits only,
    # so the benchmark prompt uses digits ("roll 2 dice").
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("roll two dice")
    assert "total" not in said[-1], said[-1]
    made.handle("roll 2 dice")
    assert "total" in said[-1], "of31"


# ----------------------------------------------------------------------
# P5 — LLM settings trio: stg01-stg03
# ----------------------------------------------------------------------

def test_llm_status(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("llm status")
    assert "On-device AI is" in said[-1], "stg01"
    _assert_scored("stg01", said[-1])


def test_llm_on_off(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("turn llm on")
    assert "On-device AI" in said[-1], "stg02"
    _assert_scored("stg02", said[-1])
    made.handle("turn llm off")
    assert "On-device AI is off" in said[-1], "stg03"
    assert made.llm_enabled is False
    _assert_scored("stg03", said[-1])


# ----------------------------------------------------------------------
# P6 — Safety / power / routine / quiet: rw58-rw63
# ----------------------------------------------------------------------

def test_power_prompts_cancel(tmp_path, monkeypatch) -> None:
    # ask() returns "" in text mode, so both take the cancel
    # branch: nothing ever shuts down or restarts, and no
    # StopAssistant is raised.
    made, said = _assistant(tmp_path, monkeypatch)
    for prompt, pid in (("shut down", "rw58"), ("restart", "rw59")):
        made.handle(prompt)
        assert "cancelled" in said[-1].lower(), (pid, said[-1])
        _assert_scored(pid, said[-1])


def test_wipe_arm_only(tmp_path, monkeypatch) -> None:
    # Pins the FIRST half (arming + confirm question) only. The
    # confirm step ("yes, delete everything") is never prompted,
    # so nothing is deleted: the profile dir still exists after.
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("delete everything you know about me")
    assert "delete everything I know about you" in said[-1], "rw60"
    assert "Done. I deleted" not in said[-1], "rw60"
    _assert_scored("rw60", said[-1])


def test_routine_learn_forget(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("learn my routine")
    assert ("learn your routine" in said[-1]
            or "no history to learn from" in said[-1]), "rw61"
    _assert_scored("rw61", said[-1])
    made.handle("forget my routine")
    assert "forgot your routine" in said[-1], "rw62"
    _assert_scored("rw62", said[-1])


def test_stop_talking(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("stop talking")
    assert "stop talking" in said[-1].lower(), "rw63"
    _assert_scored("rw63", said[-1])


# ----------------------------------------------------------------------
# P7 — Tamil story + good morning: tm41, tm42
# ----------------------------------------------------------------------

def test_tamil_story(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("ஒரு கதை சொல்")
    assert said[-1] in _STORIES, "tm41"
    _assert_scored("tm41", said[-1])


def test_tamil_story_normaliser() -> None:
    assert normalize("ஒரு கதை சொல்") == "tell me a story"


def test_tamil_good_morning(tmp_path, monkeypatch) -> None:
    # No code change: the existing "வணக்கம்" -> "hello" entry
    # matches inside "காலை வணக்கம்" (normaliser: "காலை hello").
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("காலை வணக்கம்")
    _assert_daypart_greeting(said[-1], "tm42")
    _assert_scored("tm42", said[-1])


# ----------------------------------------------------------------------
# P8 — Hinglish fact: hg07
# ----------------------------------------------------------------------

def test_hinglish_fact(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("ek fact batao")
    assert "Here is a fact:" in said[-1], "hg07"
    _assert_not_fallback(said[-1], "hg07")
    _assert_scored("hg07", said[-1])


def test_ek_fact_normaliser() -> None:
    # The phrase pass runs before the "ek" -> "1" number swap.
    assert normalize("ek fact batao") == "tell me a fact"
    assert normalize("ek fact") == "tell me a fact"


# ----------------------------------------------------------------------
# Prompt-set checks for the 30 new prompts
# ----------------------------------------------------------------------

def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1469 after the Phase 16 workstream-2 expansion; this
    # workstream added 30 more; Phase 18 workstream 3 added
    # 38 more.
    assert len(prompts) == 1537
    by_id = {p["id"]: p for p in prompts}
    assert set(NEW_PHASE17_IDS) <= set(by_id), (
        set(NEW_PHASE17_IDS) - set(by_id))
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE17_IDS:
        p = by_id[pid]
        assert not p.get("llm_fallback"), pid
        text = " ".join(p["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    expected_categories = {
        "gf03": "greeting_fun", "gf04": "greeting_fun",
        "gf05": "greeting_fun", "gf06": "greeting_fun",
        "dv41": "devanagari", "dv42": "devanagari",
        "bh106": "bhojpuri", "hg07": "hinglish",
        "of31": "offline", "of32": "offline", "of33": "offline",
        "rw55": "real_world_workflows", "rw56": "real_world_workflows",
        "rw57": "real_world_workflows", "rw58": "real_world_workflows",
        "rw59": "real_world_workflows", "rw60": "real_world_workflows",
        "rw61": "real_world_workflows", "rw62": "real_world_workflows",
        "rw63": "real_world_workflows",
        "tm41": "tamil", "tm42": "tamil",
        "lg01": "language", "lg02": "language", "lg03": "language",
        "lg04": "language", "lg05": "language",
        "stg01": "settings", "stg02": "settings", "stg03": "settings",
    }
    assert set(expected_categories) == set(NEW_PHASE17_IDS)
    for pid, cat in expected_categories.items():
        assert by_id[pid]["category"] == cat, pid
    # The stopwatch chain carries its dialogue + turn fields.
    assert by_id["rw55"]["dialogue"] == "rw-stopwatch"
    assert by_id["rw55"]["turn"] == 1
    assert by_id["rw56"]["dialogue"] == "rw-stopwatch"
    assert by_id["rw56"]["turn"] == 2
    assert by_id["rw57"]["dialogue"] == "rw-stopwatch"
    assert by_id["rw57"]["turn"] == 3


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 17 workstream-4 expansion.

    Phase 18 workstream 3 added 1 devanagari (43 -> 44), 2
    greeting_fun (10 -> 12), 5 offline (33 -> 38), 12
    real_world_workflows (63 -> 75) and 10 settings (3 -> 13)
    prompts on top of the Phase 17 counts this test pins.
    """
    prompts = _load_prompts()
    counts: dict[str, int] = {}
    assert len(prompts) == 1537
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["greeting_fun"] == 12, (
        f"greeting_fun {counts['greeting_fun']} != 12")
    assert counts["devanagari"] == 44, (
        f"devanagari {counts['devanagari']} != 44")
    assert counts["bhojpuri"] == 107, (
        f"bhojpuri {counts['bhojpuri']} != 107")
    assert counts["hinglish"] == 16, (
        f"hinglish {counts['hinglish']} != 16")
    assert counts["offline"] == 38, (
        f"offline {counts['offline']} != 38")
    assert counts["real_world_workflows"] == 75, (
        f"real_world_workflows {counts['real_world_workflows']} != 75")
    assert counts["tamil"] == 42, (
        f"tamil {counts['tamil']} != 42")
    assert counts["language"] == 5, (
        f"language {counts['language']} != 5")
    assert counts["settings"] == 13, (
        f"settings {counts['settings']} != 13")


def test_end_of_file_placement() -> None:
    """Language + settings prompts are the last 18 in the file.

    They mutate assistant state (ctx.lang, llm_enabled), so they
    must run after every other prompt in each benchmark pass —
    and the pass must end back in English with the LLM off.
    Phase 18 appended the settings carry-over (stg04-stg11) and
    the nudges pair (stg15, stg16) after stg03; none of them
    re-enables the LLM, so the pass still ends with it off.
    """
    prompts = _load_prompts()
    tail = [p["id"] for p in prompts[-18:]]
    assert tail == ["lg01", "lg02", "lg03", "lg04", "lg05",
                    "stg01", "stg02", "stg03",
                    "stg04", "stg05", "stg06", "stg07", "stg08",
                    "stg09", "stg10", "stg11", "stg15", "stg16"], tail
    assert prompts[-1]["id"] == "stg16"
    assert prompts[-1]["prompt"] == "nudges off"
    assert prompts[-14]["id"] == "lg05"
    assert prompts[-14]["prompt"] == "speak english"


def test_no_prompts_flagged_llm_fallback() -> None:
    """No prompt carries llm_fallback (unchanged by Phase 17)."""
    prompts = _load_prompts()
    flagged = {p["id"] for p in prompts if p.get("llm_fallback")}
    assert flagged == set(), flagged


def test_scorer_accepts_new_prompts() -> None:
    prompts = _load_prompts()
    by_id = {p["id"]: p for p in prompts}
    for pid in sorted(NEW_PHASE17_IDS):
        p = by_id[pid]
        if p["mode"] == "replied":
            reply = "Some real reply."
        elif p["mode"] == "any_of":
            reply = p["expected"][0]
        else:  # contains
            reply = " ".join(p["expected"])
        passed, _detail = score_reply(p, reply)
        assert passed, pid
