"""PETER 6.0 Phase 16, workstream 2 — deterministic expansion:
Bhojpuri joke triggers (P1), Bhojpuri "another one" (P1b),
English joke triggers (P2), "vichaar" good-thought triggers (P3),
local story bank (P4), Tamil phrase map + un-skip tm13-tm17 (P5),
Bhojpuri greeting variant (P6).

- P1: 3 skipped bhojpuri prompts (bh32, bh73, bh74) now answer
  with a real pyjokes joke instead of falling through to the LLM.
- P1b: rr10 ("ek aur sunao") now resolves to re-running the last
  command, so the rr09 -> rr10 dialogue returns a NEW joke.
- P2: 2 skipped function_calling prompts (fc62, fc63) now answer
  with a real joke via the joke skill's new triggers.
- P3: 2 skipped prompts (bh60, dv19) now answer with a real
  quote via the "motivate me" phrase mappings.
- P4: dv17 now answers from the new 3-story local bank, plus 2
  new prompts (st01, st02). 1467 -> 1469 total, devanagari
  40 -> 41, bhojpuri 105 -> 106.
- P5: the 5 skipped Tamil prompts (tm13-tm17) now answer via the
  _TAMIL_PHRASES map in peter/hinglish.py; skipped 5 -> 0.
- P6: bh76 ("kaise ba") now answers with the greeting.

No microphone, model or network is needed for the unit-level
tests: the Assistant-level tests run in text mode on temp dirs.
Live behaviour of every converted prompt was probe-verified
through the real text-mode Assistant before it was added (see
~/workspace/peter-phase60-16/expansion/apply-progress.md).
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
from tests.test_benchmark_prompts import NEW_PHASE16_IDS  # noqa: E402
from peter.knowledge import PROFILE_ENV_VAR  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")

_FALLBACK = "did not understand"


def _assistant(tmp_path, monkeypatch):
    monkeypatch.setenv(PROFILE_ENV_VAR, str(tmp_path / "profile"))
    made = Assistant(Config.load(None), project_root=str(tmp_path),
                     text_mode=True)
    said: list[str] = []
    made.say = said.append  # type: ignore[method-assign]
    return made, said


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _prompt_by_id(pid):
    return {p["id"]: p for p in _load_prompts()}[pid]


def _assert_real_joke(reply: str, prompt: str) -> None:
    # A real pyjokes joke: not the fallback, and not the
    # "jokes feature is not installed" reply (the latter asserts
    # the declared pyjokes dependency is present in the test env).
    assert reply, prompt
    assert _FALLBACK not in reply, prompt
    assert "not installed" not in reply, prompt
    assert "did you mean" not in reply.lower(), prompt


def _assert_scored(pid: str, reply: str) -> None:
    passed, _detail = score_reply(_prompt_by_id(pid), reply)
    assert passed, pid


# ----------------------------------------------------------------------
# P1 — Bhojpuri joke triggers: bh32, bh73, bh74
# ----------------------------------------------------------------------

def test_bhojpuri_joke_triggers(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    for prompt, pid in (("hasawa na", "bh32"),
                        ("hasawa", "bh73"),
                        ("mujhe hasawa", "bh74")):
        made.handle(prompt)
        _assert_real_joke(said[-1], pid)
        _assert_scored(pid, said[-1])


def test_bhojpuri_joke_normaliser() -> None:
    # The phrase pass runs before the filler strip / word swap:
    # "hasawa na" normalises to the joke command, "mujhe hasawa"
    # matches the longer phrase exactly.
    assert normalize("hasawa na") == "tell me a joke"
    assert normalize("hasawa") == "tell me a joke"
    assert normalize("mujhe hasawa") == "tell me a joke"


# ----------------------------------------------------------------------
# P1b — "another one" in Bhojpuri: rr10
# ----------------------------------------------------------------------

def test_bhojpuri_another_joke_dialogue(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("ek joke sunao")
    first = said[-1]
    _assert_real_joke(first, "rr09")
    made.handle("ek aur sunao")
    second = said[-1]
    _assert_real_joke(second, "rr10")
    # The repeat re-runs the joke command: a NEW joke, not the
    # same one repeated.
    assert second != first
    _assert_scored("rr10", second)


def test_bhojpuri_another_normaliser() -> None:
    # _ANOTHER_PHRASES matches the RAW query before normalisation,
    # so the normaliser form is irrelevant — but it must not
    # accidentally become a different command.
    assert normalize("ek aur sunao") != "tell me a joke"


# ----------------------------------------------------------------------
# P2 — English joke triggers: fc62, fc63
# ----------------------------------------------------------------------

def test_english_joke_triggers(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    for prompt, pid in (("make me laugh", "fc62"),
                        ("say something funny", "fc63")):
        made.handle(prompt)
        _assert_real_joke(said[-1], pid)
        _assert_scored(pid, said[-1])


def test_joke_triggers_do_not_shadow() -> None:
    # Zero existing keywords are substrings of the new triggers
    # (verified statically at apply time over all 126 commands);
    # the check below excludes the joke command's own keywords
    # (the new triggers themselves), so it only fails if some
    # OTHER command could shadow them.
    import peter.skills  # noqa: F401  (registers the commands)

    from peter.skill_registry import COMMANDS

    for cmd in COMMANDS:
        if cmd["handler"].__name__ == "joke":
            continue
        for trigger in ("make me laugh", "say something funny"):
            hits = [k for k in cmd["keywords"] if k in trigger]
            assert not hits, (cmd["handler"].__name__, trigger, hits)


# ----------------------------------------------------------------------
# P3 — "vichaar" (good thought) -> quote: bh60, dv19
# ----------------------------------------------------------------------

def test_good_thought_triggers(tmp_path, monkeypatch) -> None:
    # The reply is a real quote from the quote bank: random_quote
    # picks from the English, Hindi or Bhojpuri lists by language,
    # and not every entry carries an "— author" tail (all 5
    # Bhojpuri quotes lack it), so membership — not the em-dash —
    # is the assertion.
    from peter.features import BHOJPURI_QUOTES, HINDI_QUOTES, QUOTES

    all_quotes = set(QUOTES) | set(HINDI_QUOTES) | set(BHOJPURI_QUOTES)
    made, said = _assistant(tmp_path, monkeypatch)
    for prompt, pid in (("ek achha vichaar sunawa", "bh60"),
                        ("एक अच्छा विचार सुनाओ", "dv19")):
        made.handle(prompt)
        assert said[-1] in all_quotes, pid
        assert _FALLBACK not in said[-1], pid
        assert "did you mean" not in said[-1].lower(), pid
        _assert_scored(pid, said[-1])


def test_good_thought_normaliser() -> None:
    assert normalize("ek achha vichaar sunawa") == "motivate me"
    assert normalize("एक अच्छा विचार सुनाओ") == "motivate me"


# ----------------------------------------------------------------------
# P4 — Local story bank: dv17, st01, st02
# ----------------------------------------------------------------------

def test_story_requests(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    for prompt, pid in (("एक कहानी सुनाओ", "dv17"),
                        ("एक और कहानी सुनाओ", "st01"),
                        ("ek kahani sunawa", "st02")):
        made.handle(prompt)
        assert said[-1] in _STORIES, pid
        _assert_scored(pid, said[-1])


def test_story_normaliser() -> None:
    # "एक और कहानी सुनाओ" needs its own phrase entry: the shorter
    # "एक कहानी सुनाओ" is not a substring of it ("और" sits
    # between), so without it the normaliser leaves
    # "1 और कहानी tell".
    assert normalize("एक कहानी सुनाओ") == "tell me a story"
    assert normalize("एक और कहानी सुनाओ") == "tell me a story"
    assert normalize("ek kahani sunawa") == "tell me a story"


def test_story_rotation(tmp_path, monkeypatch) -> None:
    # random.choice over 3 stories: 10 calls yield >= 2 distinct.
    made, said = _assistant(tmp_path, monkeypatch)
    replies = set()
    for _ in range(10):
        made.handle("tell me a story")
        assert said[-1] in _STORIES
        replies.add(said[-1])
    assert len(replies) >= 2, replies


def test_story_trigger_does_not_shadow_history(tmp_path, monkeypatch) -> None:
    # The trigger is the FULL phrase "tell me a story", not bare
    # "story": rw30 "show my history" must keep reaching the
    # history handler (bare "story" is a substring of "history").
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("show my history")
    assert said[-1] not in _STORIES
    assert _FALLBACK not in said[-1]


def test_stories_are_three_original_entries() -> None:
    assert len(_STORIES) == 3
    assert len(set(_STORIES)) == 3
    for story in _STORIES:
        assert story.strip(), story
        # Devanagari micro-stories, 2-3 sentences each.
        assert story.count("।") >= 2, story


# ----------------------------------------------------------------------
# P5 — Tamil phrase map: tm13-tm17
# ----------------------------------------------------------------------

_TAMIL_TARGETS = {
    "வணக்கம்": "hello",
    "நீ யார்": "who are you",
    "எப்படி இருக்கிறாய்": "hello",
    "நன்றி": "thank you",
    "என்னை சிரிக்க வை": "tell me a joke",
}


def test_tamil_normaliser() -> None:
    for tamil, english in _TAMIL_TARGETS.items():
        assert normalize(tamil) == english, tamil


def test_tamil_prompts(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("வணக்கம்")
    assert "How can I help you?" in said[-1], "tm13"
    _assert_scored("tm13", said[-1])
    made.handle("நீ யார்")
    assert "I am Peter" in said[-1], "tm14"
    _assert_scored("tm14", said[-1])
    made.handle("எப்படி இருக்கிறாய்")
    assert "How can I help you?" in said[-1], "tm15"
    _assert_scored("tm15", said[-1])
    made.handle("நன்றி")
    assert "You are welcome" in said[-1], "tm16"
    _assert_scored("tm16", said[-1])
    made.handle("என்னை சிரிக்க வை")
    _assert_real_joke(said[-1], "tm17")
    _assert_scored("tm17", said[-1])


# ----------------------------------------------------------------------
# P6 — Bhojpuri greeting variant: bh76
# ----------------------------------------------------------------------

def test_bhojpuri_greeting_variant(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("kaise ba")
    assert "How can I help you?" in said[-1], "bh76"
    _assert_scored("bh76", said[-1])


def test_bhojpuri_greeting_normaliser() -> None:
    # The phrase pass runs before the "kaise" -> "how" word swap.
    assert normalize("kaise ba") == "hello"


# ----------------------------------------------------------------------
# Prompt-set checks for the 2 new prompts + the 5 un-skips
# ----------------------------------------------------------------------

def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1469 after the Phase 16 workstream-2 expansion; Phase 17
    # workstream 4 added 30 more; Phase 18 workstream 3 added
    # 38 more.
    assert len(prompts) == 1537
    by_id = {p["id"]: p for p in prompts}
    assert set(NEW_PHASE16_IDS) <= set(by_id), (
        set(NEW_PHASE16_IDS) - set(by_id))
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE16_IDS:
        p = by_id[pid]
        assert p["mode"] == "replied", pid
        assert p.get("absent") == ["did you mean"], pid
        assert not p.get("llm_fallback"), pid
        text = " ".join(p["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    assert by_id["st01"]["category"] == "devanagari"
    assert by_id["st02"]["category"] == "bhojpuri"
    assert by_id["st01"]["prompt"] == "एक और कहानी सुनाओ"
    assert by_id["st02"]["prompt"] == "ek kahani sunawa"


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 17 workstream-4 expansion.

    Phase 17 added 2 more devanagari prompts (devanagari 41 -> 43)
    and 1 more bhojpuri prompt (bhojpuri 106 -> 107) on top of the
    Phase 16 counts this test used to pin. Phase 18 added 1 more
    devanagari prompt (devanagari 43 -> 44).
    """
    prompts = _load_prompts()
    counts: dict[str, int] = {}
    assert len(prompts) == 1537
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["devanagari"] == 44, (
        f"devanagari {counts['devanagari']} != 44")
    assert counts["bhojpuri"] == 107, (
        f"bhojpuri {counts['bhojpuri']} != 107")


def test_no_prompts_flagged_llm_fallback() -> None:
    """The 5 un-skips (tm13-tm17) leave zero llm_fallback flags."""
    prompts = _load_prompts()
    flagged = {p["id"] for p in prompts if p.get("llm_fallback")}
    assert flagged == set(), flagged


def test_scorer_accepts_new_prompts() -> None:
    prompts = _load_prompts()
    by_id = {p["id"]: p for p in prompts}
    for pid in sorted(NEW_PHASE16_IDS):
        p = by_id[pid]
        passed, _detail = score_reply(p, _STORIES[0])
        assert passed, pid
