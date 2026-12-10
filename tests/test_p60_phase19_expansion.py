"""PETER 6.0 Phase 19, workstream 3 — deterministic expansion:
the Phase 18 extension backlog (38 prompts).

Applies on top of the Phase 18 tree (1,537 prompts) plus the
p5 hinglish.py phrase entries (six _PHRASES entries for of41,
hg10, rw91, rw92, lg06, hg14). Every prompt below was
probe-verified through the real text-mode Assistant, no-LLM,
before it was added (see
~/workspace/peter-phase60-19/expansion/probe_phase19.py,
probe_phase19.log — 38/38 PASS, all local path).

- of39-of41: offline variants (ascii, tip, word count via the
  "kitne shabd" phrase fix).
- rs137-rs139: reasoning (age usage branch, percent, percent
  increase). rs137 pins only the how-to text — a weak but honest
  pin, same as the Phase 18 note for "my age".
- em03, ma16: math with exact pinned values (EMI 1,195.08;
  2028 is a leap year).
- mr41: memory recall ("remember that ...").
- hg08-hg14: Hinglish (shubh prabhat / suprabhat daypart
  greetings; aaj ka plan briefing via the phrase fix; quiz and
  habit variants incl. the "mujhse sawal" phrase fix).
- rw70, rw76, rw80-rw93: real-world workflows (briefing,
  delete-with-backup ARM ONLY — the confirm step must NEVER be
  added to the set, see Phase 18 analysis §7; day summary,
  deadlines, pomodoro, focus mode, spent-today, my ip, shutdown
  cancel branch, history, reminders, what-do-you-keep, routine
  variants incl. the two phrase-fix ones, export sync).
- stg12-stg14, stg17: settings (ai brain status, go offline /
  go online, hotword on).
- tf38: tool failure (switch to chrome, not-available branch).
- lg06: language ("english mein bolo" via the phrase fix).

PLACEMENT: the extension notes put stg12-stg14 after stg11,
stg17 after stg16 and lg06 after lg05 — inside the
language/settings tail. This workstream instead puts ALL FIVE
immediately BEFORE lg01 (order lg06, stg12, stg13, stg14,
stg17), so the last 18 prompts stay lg01-lg05 + stg01-stg16
with stg16 "nudges off" last, as
test_p60_phase18_expansion.py::test_end_of_file_placement
requires. The chain probe (probe_phase19.py §D) verified the
five pre-tail prompts plus the full tail score 23/23 on one
assistant and the pass still ends in English with the LLM off.

39 new prompts: 1537 -> 1576 total. No microphone, model or
network is needed for the unit-level tests except the
network-dependent ones (hg08/hg09/hg10/rw70 briefings fetch
headlines, rw85 hits ipify): the Assistant-level tests run in
text mode on temp dirs. Live behaviour of every new prompt was
probe-verified through the real text-mode Assistant before it
was added.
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
from tests.test_benchmark_prompts import NEW_PHASE19_IDS  # noqa: E402
from peter.knowledge import PROFILE_ENV_VAR  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")

_FALLBACK = "did not understand"
_DAYPARTS = ("Good morning", "Good afternoon", "Good evening", "Good night")


def _assistant(tmp_path, monkeypatch):
    monkeypatch.setenv(PROFILE_ENV_VAR, str(tmp_path / "profile"))
    made = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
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


def _snapshot_files(root: str) -> set[str]:
    found = set()
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            found.add(os.path.join(dirpath, name))
    return found


# ----------------------------------------------------------------------
# p5 phrase entries: the normaliser must map all six before the
# word swap destroys them (verified live in probe_phase19.py §A).
# ----------------------------------------------------------------------


def test_phrase_entries_normaliser() -> None:
    assert normalize("kitne shabd") == "word count"
    assert normalize("aaj ka plan") == "morning briefing"
    assert normalize("seekh meri routine") == "learn my routine"
    assert normalize("bhool jao meri routine") == "forget my routine"
    assert normalize("english mein bolo") == "speak english"
    assert normalize("mujhse sawal") == "quiz"


# ----------------------------------------------------------------------
# of39-of41: offline variants
# ----------------------------------------------------------------------


def test_offline_variants(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("character code of a")
    assert "97" in said[-1], "of39"
    _assert_scored("of39", said[-1])
    made.handle("calculate tip on 500 at 10 percent")
    assert "Tip is 50" in said[-1], "of40"
    _assert_scored("of40", said[-1])
    made.handle("kitne shabd pack my box with five dozen liquor jugs")
    assert "8 words" in said[-1], "of41"
    _assert_scored("of41", said[-1])


# ----------------------------------------------------------------------
# rs137-rs139: reasoning
# ----------------------------------------------------------------------


def test_reasoning_variants(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    # rs137 pins only the usage branch ("Say, for example: how
    # old am I born 15 August 2010.") — a weak but honest pin.
    made.handle("my age")
    assert "how old am I" in said[-1], "rs137"
    _assert_scored("rs137", said[-1])
    made.handle("what percent is 50 of 200")
    assert "25 percent" in said[-1], "rs138"
    _assert_scored("rs138", said[-1])
    made.handle("percent increase from 100 to 120")
    assert "20 percent increase" in said[-1], "rs139"
    _assert_scored("rs139", said[-1])


# ----------------------------------------------------------------------
# em03, ma16: math with exact pinned values
# ----------------------------------------------------------------------


def test_math_exact_values(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("calculate emi 100000 10 12")
    assert "1,195.08" in said[-1], "em03"
    _assert_scored("em03", said[-1])
    made.handle("leap saal 2028")
    assert "2028 is a leap year" in said[-1], "ma16"
    _assert_scored("ma16", said[-1])


# ----------------------------------------------------------------------
# mr41: memory recall
# ----------------------------------------------------------------------


def test_remember_colour(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("remember that my favourite colour is blue")
    assert "remember" in said[-1].lower(), "mr41"
    _assert_scored("mr41", said[-1])


# ----------------------------------------------------------------------
# hg08-hg09: Hinglish daypart greetings
# ----------------------------------------------------------------------


def test_hinglish_greetings(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("shubh prabhat")
    _assert_daypart_greeting(said[-1], "hg08")
    _assert_scored("hg08", said[-1])
    made.handle("suprabhat")
    _assert_daypart_greeting(said[-1], "hg09")
    _assert_scored("hg09", said[-1])


# ----------------------------------------------------------------------
# hg10-hg14: briefing / quiz / habits
# ----------------------------------------------------------------------


def test_hinglish_briefing_quiz_habits(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("aaj ka plan")
    assert "briefing" in said[-1].lower(), "hg10"
    _assert_scored("hg10", said[-1])
    made.handle("sawal poocho")
    assert "quiz" in said[-1].lower(), "hg11"
    _assert_scored("hg11", said[-1])
    # Fresh assistant: no habits yet, so the empty-store branch.
    made.handle("meri streak")
    assert "no habits yet" in said[-1], "hg12"
    _assert_scored("hg12", said[-1])
    made.handle("aadat")
    assert "habit" in said[-1].lower(), "hg13"
    _assert_scored("hg13", said[-1])
    made.handle("mujhse sawal")
    assert "quiz" in said[-1].lower(), "hg14"
    _assert_scored("hg14", said[-1])


# ----------------------------------------------------------------------
# rw70: briefing; rw76: delete-with-backup ARM ONLY
# ----------------------------------------------------------------------


def test_briefing_and_delete_arm(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("my briefing")
    assert "briefing" in said[-1].lower(), "rw70"
    _assert_scored("rw70", said[-1])
    # rw76 must ARM only: the reply asks for confirmation and no
    # file may disappear. The confirm step ("yes, delete
    # everything") must NEVER enter the prompt set — it would
    # execute a real wipe mid-pass.
    made.handle("remember that my favourite colour is blue")
    before = _snapshot_files(str(tmp_path))
    made.handle("delete everything including the backup")
    assert (
        "delete everything I know about you AND the backup" in said[-1]
    ), "rw76"
    _assert_scored("rw76", said[-1])
    assert _snapshot_files(str(tmp_path)) == before, "rw76 wiped files"


# ----------------------------------------------------------------------
# rw80-rw84: daily workflows
# ----------------------------------------------------------------------


def test_daily_workflows(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("day summary")
    assert "diary" in said[-1].lower(), "rw80"
    _assert_scored("rw80", said[-1])
    made.handle("upcoming deadlines")
    assert "deadline" in said[-1].lower(), "rw81"
    _assert_scored("rw81", said[-1])
    made.handle("kitne pomodoro")
    assert "focus sessions" in said[-1], "rw82"
    _assert_scored("rw82", said[-1])
    made.handle("focus mode")
    assert (
        "Study mode on" in said[-1] or "already running" in said[-1]
    ), "rw83"
    _assert_scored("rw83", said[-1])
    made.handle("how much have i spent today")
    assert "spent" in said[-1].lower(), "rw84"
    _assert_scored("rw84", said[-1])


# ----------------------------------------------------------------------
# rw85-rw93: ip / shutdown / history / reminders / keep / routine / sync
# ----------------------------------------------------------------------


def test_ip_shutdown_history_routine_sync(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    # rw85: ipify usually answers; on a network flake the
    # graceful-failure branch answers instead. The any_of in
    # prompts.json covers both, so either reply scores.
    made.handle("my ip")
    assert (
        "public IP address" in said[-1]
        or "could not find your IP address" in said[-1]
    ), "rw85"
    _assert_scored("rw85", said[-1])
    # rw86: the shutdown handler asks for confirmation; the
    # listen() stub returns "" so it takes the cancel branch.
    made.handle("shutdown")
    assert "cancelled" in said[-1].lower(), "rw86"
    _assert_scored("rw86", said[-1])
    made.handle("show history")
    assert "recent commands" in said[-1], "rw87"
    _assert_scored("rw87", said[-1])
    made.handle("list my reminders")
    assert "no daily reminders" in said[-1], "rw88"
    _assert_scored("rw88", said[-1])
    made.handle("what do you keep about me")
    assert "what I keep" in said[-1], "rw89"
    _assert_scored("rw89", said[-1])
    made.handle("what did you learn about my routine")
    assert "routine" in said[-1].lower(), "rw90"
    _assert_scored("rw90", said[-1])
    made.handle("seekh meri routine")
    assert (
        "learn your routine" in said[-1]
        or "no history to learn from" in said[-1]
    ), "rw91"
    _assert_scored("rw91", said[-1])
    made.handle("bhool jao meri routine")
    assert "forgot your routine" in said[-1], "rw92"
    _assert_scored("rw92", said[-1])
    made.handle("export sync")
    assert "sync" in said[-1].lower(), "rw93"
    _assert_scored("rw93", said[-1])


# ----------------------------------------------------------------------
# stg12-stg14, stg17: settings additions (pre-tail placement)
# ----------------------------------------------------------------------


def test_settings_additions(tmp_path, monkeypatch) -> None:
    # go offline / go online as a pair, so the pass ends with
    # offline mode off however the Vosk branch resolves.
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("ai brain status")
    assert "On-device AI is" in said[-1], "stg12"
    _assert_scored("stg12", said[-1])
    made.handle("go offline")
    assert (
        "Offline mode is on" in said[-1] or "Vosk model" in said[-1]
    ), "stg13"
    _assert_scored("stg13", said[-1])
    made.handle("go online")
    assert "Offline mode is off" in said[-1], "stg14"
    _assert_scored("stg14", said[-1])
    made.handle("hotword on")
    assert (
        "Wake word is on" in said[-1] or "hotword model" in said[-1]
    ), "stg17"
    _assert_scored("stg17", said[-1])


# ----------------------------------------------------------------------
# lg06: language via the phrase fix; tf38: chrome branch
# ----------------------------------------------------------------------


def test_language_and_chrome(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("english mein bolo")
    assert "en-IN" in said[-1], "lg06"
    _assert_scored("lg06", said[-1])
    made.handle("switch to chrome")
    assert "not available on this computer" in said[-1], "tf38"
    _assert_scored("tf38", said[-1])


# ----------------------------------------------------------------------
# Prompt-set checks for the 38 new prompts
# ----------------------------------------------------------------------


def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1537 after the Phase 18 workstream-3 expansion; this
    # workstream added 38 more.
    assert len(prompts) == 1576
    by_id = {p["id"]: p for p in prompts}
    assert set(NEW_PHASE19_IDS) <= set(by_id), set(NEW_PHASE19_IDS) - set(by_id)
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE19_IDS:
        p = by_id[pid]
        assert not p.get("llm_fallback"), pid
        text = " ".join(p["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    expected_categories = {
        "of39": "offline",
        "of40": "offline",
        "of41": "offline",
        "rs137": "reasoning",
        "rs138": "reasoning",
        "rs139": "reasoning",
        "em03": "math",
        "ma16": "math",
        "mr41": "memory_recall",
        "hg08": "hinglish",
        "hg09": "hinglish",
        "hg10": "hinglish",
        "hg11": "hinglish",
        "hg12": "hinglish",
        "hg13": "hinglish",
        "hg14": "hinglish",
        "rw69": "real_world_workflows",
        "rw70": "real_world_workflows",
        "rw76": "real_world_workflows",
        "rw80": "real_world_workflows",
        "rw81": "real_world_workflows",
        "rw82": "real_world_workflows",
        "rw83": "real_world_workflows",
        "rw84": "real_world_workflows",
        "rw85": "real_world_workflows",
        "rw86": "real_world_workflows",
        "rw87": "real_world_workflows",
        "rw88": "real_world_workflows",
        "rw89": "real_world_workflows",
        "rw90": "real_world_workflows",
        "rw91": "real_world_workflows",
        "rw92": "real_world_workflows",
        "rw93": "real_world_workflows",
        "stg12": "settings",
        "stg13": "settings",
        "stg14": "settings",
        "stg17": "settings",
        "tf38": "tool_failure",
        "lg06": "language",
    }
    assert set(expected_categories) == set(NEW_PHASE19_IDS)
    for pid, cat in expected_categories.items():
        assert by_id[pid]["category"] == cat, pid


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 19 workstream-3 expansion."""
    prompts = _load_prompts()
    counts: dict[str, int] = {}
    assert len(prompts) == 1576
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["offline"] == 41, f"offline {counts['offline']} != 41"
    assert counts["reasoning"] == 155, f"reasoning {counts['reasoning']} != 155"
    assert counts["math"] == 178, f"math {counts['math']} != 178"
    assert (
        counts["memory_recall"] == 41
    ), f"memory_recall {counts['memory_recall']} != 41"
    assert counts["hinglish"] == 23, f"hinglish {counts['hinglish']} != 23"
    assert (
        counts["real_world_workflows"] == 92
    ), f"real_world_workflows {counts['real_world_workflows']} != 91"
    assert counts["settings"] == 17, f"settings {counts['settings']} != 17"
    assert counts["tool_failure"] == 38, f"tool_failure {counts['tool_failure']} != 38"
    assert counts["language"] == 6, f"language {counts['language']} != 6"


def test_pre_tail_placement() -> None:
    """The five prompts that would land inside the tail sit
    immediately BEFORE lg01 instead (lg06, stg12, stg13, stg14,
    stg17), in chain-probe order — see the module docstring."""
    prompts = _load_prompts()
    pre_tail = [p["id"] for p in prompts[-23:-18]]
    assert pre_tail == ["lg06", "stg12", "stg13", "stg14", "stg17"], pre_tail


def test_end_of_file_placement() -> None:
    """Language + settings prompts are the last 18 in the file.

    They mutate assistant state (ctx.lang, llm_enabled), so they
    must run after every other prompt in each benchmark pass —
    and the pass must end back in English with the LLM off.
    """
    prompts = _load_prompts()
    tail = [p["id"] for p in prompts[-18:]]
    assert tail == [
        "lg01",
        "lg02",
        "lg03",
        "lg04",
        "lg05",
        "stg01",
        "stg02",
        "stg03",
        "stg04",
        "stg05",
        "stg06",
        "stg07",
        "stg08",
        "stg09",
        "stg10",
        "stg11",
        "stg15",
        "stg16",
    ], tail
    assert prompts[-1]["id"] == "stg16"
    assert prompts[-1]["prompt"] == "nudges off"
    assert prompts[-14]["id"] == "lg05"
    assert prompts[-14]["prompt"] == "speak english"


def test_scorer_accepts_new_prompts() -> None:
    prompts = _load_prompts()
    by_id = {p["id"]: p for p in prompts}
    for pid in sorted(NEW_PHASE19_IDS):
        p = by_id[pid]
        if p["mode"] == "replied":
            reply = "Some real reply."
        elif p["mode"] == "any_of":
            reply = p["expected"][0]
        else:  # contains
            reply = " ".join(p["expected"])
        passed, _detail = score_reply(p, reply)
        assert passed, pid
