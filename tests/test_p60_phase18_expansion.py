"""PETER 6.0 Phase 18, workstream 3 — deterministic expansion:
Phase 17 optional-menu carry-over + new whole-command gaps.

DRAFT — phase A. Applies on top of patches p1-p3 (prompts.json
+38, hinglish.py dopahar entry, counts). Nothing in this file
was run against the patched tree in phase A (the repo is
edit-gated until phase B); every prompt below was probe-verified
through the real text-mode Assistant, no-LLM, before it was
added (see ~/workspace/peter-phase60-18/expansion/probe_phase18.py,
probe_phase18.log, probe_phase18b.py, probe_phase18b.log).

- Carry-over (28, from the Phase 17 optional menu, re-verified
  on the current tree): dv43 (needs the new "शुभ दोपहर"
  _DEVANAGARI_PHRASES entry — the Phase 17 optional diff, reused
  as p1), gf07, of34-of38, rs136, rw64-rw68, stg04-stg11,
  tf31-tf37. All prompts-only except dv43.
- New (10, from the Phase 18 registry scan — commands with zero
  prompt coverage): gf08 "tell me a story"; rw71 SMS laptop
  branch, rw72 Gmail no-creds branch, rw73 YouTube no-key
  branch, rw74 sync import, rw75 rebuild-my-notes, rw77 stop
  study, rw79 Telegram no-token branch; stg15/stg16 nudges
  on/off. All prompts-only; the handlers already answered
  correctly, only the rows were missing.

38 new prompts: 1499 -> 1537 total. No microphone, model or
network is needed for the unit-level tests except the two
network-dependent ones (rw64 ipify, rw65 localhost dashboard):
the Assistant-level tests run in text mode on temp dirs. Live
behaviour of every new prompt was probe-verified through the
real text-mode Assistant before it was added.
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
from tests.test_benchmark_prompts import NEW_PHASE18_IDS  # noqa: E402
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


# ----------------------------------------------------------------------
# Carry-over — dv43: Devanagari good afternoon (needs p1)
# ----------------------------------------------------------------------


def test_dopahar_daypart(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("शुभ दोपहर")
    _assert_daypart_greeting(said[-1], "dv43")
    _assert_scored("dv43", said[-1])


def test_dopahar_normaliser() -> None:
    assert normalize("शुभ दोपहर") == "good afternoon"


# ----------------------------------------------------------------------
# Carry-over — gf07 + new gf08: fun fact / story
# ----------------------------------------------------------------------


def test_fun_fact_and_story(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("tell me a fun fact")
    assert "Here is a fact:" in said[-1], "gf07"
    _assert_not_fallback(said[-1], "gf07")
    _assert_scored("gf07", said[-1])
    made.handle("tell me a story")
    assert said[-1] in _STORIES, "gf08"
    _assert_not_fallback(said[-1], "gf08")
    _assert_scored("gf08", said[-1])


# ----------------------------------------------------------------------
# Carry-over — of34-of38: offline tools
# ----------------------------------------------------------------------


def test_offline_tools(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("pick a number between 1 and 100")
    assert "A random number between 1 and 100 is" in said[-1], "of34"
    _assert_scored("of34", said[-1])
    made.handle("word count pack my box with five dozen liquor jugs")
    assert "8 words" in said[-1], "of35"
    _assert_scored("of35", said[-1])
    made.handle("ascii of a")
    assert "97" in said[-1], "of36"
    _assert_scored("of36", said[-1])
    made.handle("body mass index 70 kg 175 cm")
    assert "22.9" in said[-1], "of37"
    _assert_scored("of37", said[-1])
    made.handle("how many days until 25 december 2028")
    assert "days left until 25 December 2028" in said[-1], "of38"
    _assert_scored("of38", said[-1])


# ----------------------------------------------------------------------
# Carry-over — rs136: age from a birth date
# ----------------------------------------------------------------------


def test_age_from_birth_date(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("how old am i born 15 august 2010")
    assert "Age is" in said[-1], "rs136"
    _assert_scored("rs136", said[-1])


# ----------------------------------------------------------------------
# Carry-over — rw64-rw68: IP / dashboard / emergency / quiet / stopwatch
# ----------------------------------------------------------------------


def test_ip_dashboard_emergency_quiet(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    # rw64: ipify usually answers; on a network flake the
    # graceful-failure branch answers instead. The any_of in
    # prompts.json covers both, so either reply scores.
    made.handle("tell me my ip address")
    assert (
        "public IP address" in said[-1] or "could not find your IP address" in said[-1]
    ), "rw64"
    _assert_scored("rw64", said[-1])
    # rw65 starts a localhost dashboard server for this pass
    # (ephemeral port if 8765 is taken); local-only side effect.
    made.handle("web dashboard")
    assert "Web dashboard is up at" in said[-1], "rw65"
    _assert_scored("rw65", said[-1])
    made.handle("emergency contact")
    assert "emergency contact followed by" in said[-1], "rw66"
    _assert_scored("rw66", said[-1])
    made.handle("be quiet")
    assert "stop talking" in said[-1].lower(), "rw67"
    _assert_scored("rw67", said[-1])


def test_stopwatch_bare_after_chain(tmp_path, monkeypatch) -> None:
    # rw68 runs after the rw55-rw57 chain in the file, so the
    # stopwatch is stopped and reset by then — and on a fresh
    # assistant it was never started. Either way the reply is
    # the "not running" branch.
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("start stopwatch")
    made.handle("stop stopwatch")
    made.handle("reset stopwatch")
    made.handle("stopwatch")
    assert "not running" in said[-1], "rw68"
    _assert_scored("rw68", said[-1])


# ----------------------------------------------------------------------
# New — rw71-rw73, rw79: service handlers, no-setup branches
# ----------------------------------------------------------------------


def test_service_no_setup_branches(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("read my messages")
    assert "phone feature" in said[-1], "rw71"
    _assert_scored("rw71", said[-1])
    made.handle("inbox")
    assert "app password" in said[-1], "rw72"
    _assert_scored("rw72", said[-1])
    made.handle("channel stats")
    assert "API key" in said[-1], "rw73"
    _assert_scored("rw73", said[-1])
    made.handle("telegram")
    assert "bot token" in said[-1], "rw79"
    _assert_scored("rw79", said[-1])


# ----------------------------------------------------------------------
# New — rw74: sync import (both branches), rw75: rebuild notes
# ----------------------------------------------------------------------


def test_sync_import_both_branches(tmp_path, monkeypatch) -> None:
    # Fresh assistant: no sync file exists yet, so the import
    # fails gracefully.
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("sync import")
    assert "could not read that sync file" in said[-1], "rw74"
    _assert_scored("rw74", said[-1])
    # After an export in the same pass, the file exists and the
    # import merges it back (0 memories / 0 reminders on a fresh
    # profile — the counts do not matter, the branch does).
    made.handle("sync export")
    made.handle("sync import")
    assert "Sync imported from" in said[-1], "rw74"
    _assert_scored("rw74", said[-1])


def test_rebuild_notes(tmp_path, monkeypatch) -> None:
    # Fresh assistant: no files exist yet, so the rebuild finds
    # nothing to index.
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("rebuild my notes")
    assert "no notes to search" in said[-1], "rw75"
    _assert_scored("rw75", said[-1])
    # After teaching a fact, memory.json exists in the project dir
    # and the rebuild indexes it (same two-branch pattern as rw74).
    made.handle("remember that my favourite colour is blue")
    made.handle("rebuild my notes")
    assert "Your notes are indexed" in said[-1], "rw75"
    _assert_scored("rw75", said[-1])


# ----------------------------------------------------------------------
# New — rw77: stop study (no session running)
# ----------------------------------------------------------------------


def test_stop_study(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("stop study")
    assert "Study mode stopped" in said[-1], "rw77"
    _assert_scored("rw77", said[-1])


# ----------------------------------------------------------------------
# Carry-over — stg04-stg11: gemini / offline / hotword / piper
# ----------------------------------------------------------------------


def test_settings_carryover(tmp_path, monkeypatch) -> None:
    # On/off pairs in order, on one assistant: each pair ends
    # back in the off state, so later prompts are unaffected.
    # stg06 loads the Vosk model (~2 s) where one is present and
    # takes the honest no-model branch elsewhere (CI has no model);
    # stg08/stg10 take the no-model branches on this machine.
    made, said = _assistant(tmp_path, monkeypatch)
    cases = (
        ("turn gemini on", "stg04", "no API key"),
        ("turn gemini off", "stg05", "Gemini AI is off"),
        (
            "turn offline mode on",
            "stg06",
            ("Offline mode is on", "Offline mode needs a Vosk model first"),
        ),
        ("turn offline mode off", "stg07", "Offline mode is off"),
        ("turn the wake word on", "stg08", "hotword model"),
        ("turn the wake word off", "stg09", "Wake word is off"),
        ("use piper", "stg10", "Piper needs its voice model"),
        ("use the normal voice", "stg11", "Piper voice is off"),
    )
    for prompt, pid, needle in cases:
        made.handle(prompt)
        needles = needle if isinstance(needle, tuple) else (needle,)
        assert any(n in said[-1] for n in needles), (pid, said[-1])
        _assert_scored(pid, said[-1])


# ----------------------------------------------------------------------
# New — stg15/stg16: nudges on/off
# ----------------------------------------------------------------------


def test_nudges_toggle(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("nudges on")
    assert "nudges are on" in said[-1].lower(), "stg15"
    assert made.nudges_enabled is True
    _assert_scored("stg15", said[-1])
    made.handle("nudges off")
    assert "nudges are off" in said[-1].lower(), "stg16"
    assert made.nudges_enabled is False
    _assert_scored("stg16", said[-1])


# ----------------------------------------------------------------------
# Carry-over — tf31-tf37: tool-failure branches
# ----------------------------------------------------------------------


def test_tool_failure_branches(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    cases = (
        ("change your voice", "tf31", "text mode"),
        (
            "mute the volume",
            "tf32",
            ("volume feature is not installed", "couldn't change the volume"),
        ),
        ("which wifi am i on", "tf33", "needs Windows"),
        ("set brightness to 50", "tf34", "screen-brightness-control"),
        ("minimise window", "tf35", "not available on this computer"),
        ("define ubiquitous", "tf36", "could not look up"),
        ("learn my voice", "tf37", "could not learn your voice"),
    )
    for prompt, pid, needle in cases:
        made.handle(prompt)
        needles = needle if isinstance(needle, tuple) else (needle,)
        assert any(n in said[-1] for n in needles), (pid, said[-1])
        _assert_scored(pid, said[-1])


# ----------------------------------------------------------------------
# Prompt-set checks for the 38 new prompts
# ----------------------------------------------------------------------


def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1499 after the Phase 17 workstream-4 expansion; this
    # workstream added 38 more.
    assert len(prompts) == 1576
    by_id = {p["id"]: p for p in prompts}
    assert set(NEW_PHASE18_IDS) <= set(by_id), set(NEW_PHASE18_IDS) - set(by_id)
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE18_IDS:
        p = by_id[pid]
        assert not p.get("llm_fallback"), pid
        text = " ".join(p["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    expected_categories = {
        "dv43": "devanagari",
        "gf07": "greeting_fun",
        "gf08": "greeting_fun",
        "of34": "offline",
        "of35": "offline",
        "of36": "offline",
        "of37": "offline",
        "of38": "offline",
        "rs136": "reasoning",
        "rw64": "real_world_workflows",
        "rw65": "real_world_workflows",
        "rw66": "real_world_workflows",
        "rw67": "real_world_workflows",
        "rw68": "real_world_workflows",
        "rw71": "real_world_workflows",
        "rw72": "real_world_workflows",
        "rw73": "real_world_workflows",
        "rw74": "real_world_workflows",
        "rw75": "real_world_workflows",
        "rw77": "real_world_workflows",
        "rw79": "real_world_workflows",
        "stg04": "settings",
        "stg05": "settings",
        "stg06": "settings",
        "stg07": "settings",
        "stg08": "settings",
        "stg09": "settings",
        "stg10": "settings",
        "stg11": "settings",
        "stg15": "settings",
        "stg16": "settings",
        "tf31": "tool_failure",
        "tf32": "tool_failure",
        "tf33": "tool_failure",
        "tf34": "tool_failure",
        "tf35": "tool_failure",
        "tf36": "tool_failure",
        "tf37": "tool_failure",
    }
    assert set(expected_categories) == set(NEW_PHASE18_IDS)
    for pid, cat in expected_categories.items():
        assert by_id[pid]["category"] == cat, pid


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 18 workstream-3 expansion."""
    prompts = _load_prompts()
    counts: dict[str, int] = {}
    assert len(prompts) == 1576
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["devanagari"] == 44, f"devanagari {counts['devanagari']} != 44"
    assert counts["greeting_fun"] == 12, f"greeting_fun {counts['greeting_fun']} != 12"
    assert counts["offline"] == 41, f"offline {counts['offline']} != 41"
    assert counts["reasoning"] == 155, f"reasoning {counts['reasoning']} != 155"
    assert (
        counts["real_world_workflows"] == 92
    ), f"real_world_workflows {counts['real_world_workflows']} != 91"
    assert counts["settings"] == 17, f"settings {counts['settings']} != 17"
    assert counts["tool_failure"] == 38, f"tool_failure {counts['tool_failure']} != 38"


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
    for pid in sorted(NEW_PHASE18_IDS):
        p = by_id[pid]
        if p["mode"] == "replied":
            reply = "Some real reply."
        elif p["mode"] == "any_of":
            reply = p["expected"][0]
        else:  # contains
            reply = " ".join(p["expected"])
        passed, _detail = score_reply(p, reply)
        assert passed, pid
