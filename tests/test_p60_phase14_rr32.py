"""PETER 6.0 Phase 14, workstream 2 — rr32 pronoun-power handler +
deterministic expansion (mp85 "graviti").

- rr32: "what is it squared" / "what is it cubed" resolves "it" to
  the number from the immediately preceding turn, mirroring rr30's
  _answer_in_words (same turn-delta <= 2 freshness rule, same
  fall-through-without-inventing-a-number when there is no fresh
  number). The new number is noted, so a follow-up "what is that
  in words" stays consistent. 8 new prompts (rr33-rr40),
  1435 -> 1443 total, reference_resolution 32 -> 40, math stays 176.
- mp85: "what is graviti" gets a deterministic definition
  ("Gravitation is the force ..."), mirroring the "fotosynthesis"
  verified fact — the misspelled form only; the correct spelling
  still routes to the wiki tool. No new prompt: mp85 already exists.
- No stale / expected-failure benchmark prompt exists: the harness
  has no expected-failure mode (see progress.md), so the stale,
  no-prior-number and non-numeric cases are covered here only.

No microphone, model or network is needed: the assistant-level
tests run in text mode on temp dirs, and the fall-through cases
call _answer_pronoun_power directly (the handle() fall-through
would reach the web search). Live behaviour of every new prompt
was probe-verified through the real text-mode Assistant before
it was added (see
~/workspace/peter-phase60-14/rr32-expansion/probe_rr32_postfix.log).
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import score_reply  # noqa: E402
from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.deterministic import answer_deterministic  # noqa: E402
from tests.test_benchmark_prompts import NEW_PHASE14_IDS  # noqa: E402
from peter.knowledge import PROFILE_ENV_VAR  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")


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


# ----------------------------------------------------------------------
# rr32 — pronoun power, positive paths (through handle())
# ----------------------------------------------------------------------

def test_assistant_rr32_benchmark_sequence(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("square root of 144")
    assert said[-1] == "The answer is 12."
    made.handle("what is it squared")
    assert said[-1] == "The answer is 144."
    assert "on-device AI" not in said[-1]


def test_assistant_pronoun_cubed(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is 5 plus 2")
    assert said[-1] == "The answer is 7."
    made.handle("what is it cubed")
    assert said[-1] == "The answer is 343."


def test_assistant_pronoun_power_that_variant(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("square root of 81")
    assert said[-1] == "The answer is 9."
    made.handle("what is that squared")
    assert said[-1] == "The answer is 81."


def test_assistant_pronoun_power_decimal_base(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is 7 divided by 2")
    assert said[-1] == "The answer is 3.5."
    made.handle("what is it squared")
    assert said[-1] == "The answer is 12.25."


def test_assistant_pronoun_power_negative_base(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is 0 minus 3")
    assert said[-1] == "The answer is -3."
    made.handle("what is it squared")
    assert said[-1] == "The answer is 9."
    # ... and the cube of a negative stays negative.
    made.handle("what is 0 minus 3")
    made.handle("what is it cubed")
    assert said[-1] == "The answer is -27."


def test_assistant_pronoun_power_then_in_words(tmp_path, monkeypatch) -> None:
    # The squared answer is noted, so the follow-up spells out 144,
    # not the stale 12 — the probe F case.
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("square root of 144")
    made.handle("what is it squared")
    assert said[-1] == "The answer is 144."
    made.handle("what is that in words")
    assert said[-1] == "one hundred forty-four."


def test_assistant_pronoun_power_from_deterministic_answer(
        tmp_path, monkeypatch) -> None:
    # A deterministic numeric reply is the number "it" refers to.
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is 25 percent of 200")
    assert "50" in said[-1]
    made.handle("what is it squared")
    assert said[-1] == "The answer is 2500."


# ----------------------------------------------------------------------
# rr32 — fall-through cases (no invented number)
# ----------------------------------------------------------------------

def test_answer_pronoun_power_needs_a_fresh_number(
        tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    # No number yet: no invented answer, the turn is not answered.
    assert made._answer_pronoun_power("what is it squared") is False
    assert said == []
    assert made._answer_pronoun_power("what is it cubed") is False
    assert said == []
    # A stale number (five turns ago) is not "it" any more.
    made.handle("what is 12 times 8")
    assert "96" in said[-1]
    made._last_numeric_turn = made.context.turn_number() - 5
    assert made._answer_pronoun_power("what is it squared") is False
    # ... while a fresh one still answers.
    made._last_numeric_turn = made.context.turn_number()
    assert made._answer_pronoun_power("what is it squared") is True
    assert said[-1] == "The answer is 9216."


def test_answer_pronoun_power_after_non_numeric_reply(
        tmp_path, monkeypatch) -> None:
    # A reply with no number clears the slot, so "it" has nothing
    # to refer to — same rule as _answer_in_words.
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is the capital of india")
    assert made._answer_pronoun_power("what is it squared") is False
    assert made._last_numeric_answer is None


def test_answer_pronoun_power_digit_form_is_not_a_pronoun(
        tmp_path, monkeypatch) -> None:
    # "what is 12 squared" names its own number: that is _power's
    # job in deterministic.py, never this handler's.
    made, _said = _assistant(tmp_path, monkeypatch)
    made.handle("what is 12 times 8")
    assert made._answer_pronoun_power("what is 12 squared") is False
    assert answer_deterministic("what is 12 squared") == (
        "The answer is 144.")


def test_answer_pronoun_power_caps(tmp_path, monkeypatch) -> None:
    # Base over the _power cap, and a result over the _power_of cap,
    # both fall through instead of yielding a spoken mega-number.
    made, said = _assistant(tmp_path, monkeypatch)
    made._note_numeric_answer(200000.0)
    assert made._answer_pronoun_power("what is it squared") is False
    assert said == []
    made._note_numeric_answer(100000.0)
    assert made._answer_pronoun_power("what is it cubed") is False
    assert said == []
    # ... while the square of the same base is within the result cap.
    assert made._answer_pronoun_power("what is it squared") is True
    assert said[-1] == "The answer is 10000000000."


# ----------------------------------------------------------------------
# mp85 — "graviti" verified fact
# ----------------------------------------------------------------------

def test_graviti_fact_only_on_the_misspelling() -> None:
    assert answer_deterministic("what is graviti") == (
        "Gravitation is the force that attracts objects with mass "
        "toward each other.")
    assert answer_deterministic("tell me about graviti") == (
        "Gravitation is the force that attracts objects with mass "
        "toward each other.")
    # The correct spelling still routes to the wiki tool, exactly
    # as before — this handler must not change working behaviour.
    assert answer_deterministic("what is gravity") is None


def test_assistant_graviti(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is graviti")
    assert said[-1] == (
        "Gravitation is the force that attracts objects with mass "
        "toward each other.")
    assert "on-device AI" not in said[-1]


# ----------------------------------------------------------------------
# Prompt-set checks for the 8 new prompts
# ----------------------------------------------------------------------

def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1435 after the Phase 13 workstream-3 expansion; this
    # workstream added 8 more.
    assert len(prompts) == 1469
    by_id = {p["id"]: p for p in prompts}
    assert NEW_PHASE14_IDS <= set(by_id), (
        NEW_PHASE14_IDS - set(by_id))
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    # Turn-1 texts are new (the per-phase convention); turn-2 texts
    # repeat rr32's follow-up wording by design — the same question
    # ("what is it squared" / "what is that squared") after a
    # different base — so uniqueness is checked on turn 1 only.
    for pid in NEW_PHASE14_IDS:
        p = by_id[pid]
        assert p["mode"] == "contains", pid
        assert p["category"] == "reference_resolution", pid
        assert not p.get("llm_fallback"), pid
        if p["turn"] == 1:
            text = " ".join(p["prompt"].split()).lower()
            assert texts.count(text) == 1, pid
    # The four dialogue groups, with the expected answers.
    assert by_id["rr33"]["prompt"] == "what is 5 plus 2"
    assert by_id["rr34"]["expected"] == ["343"]
    assert by_id["rr35"]["expected"] == ["3.5"]
    assert by_id["rr36"]["expected"] == ["12.25"]
    assert by_id["rr37"]["prompt"] == "square root of 81"
    assert by_id["rr38"]["expected"] == ["81"]
    assert by_id["rr39"]["expected"] == ["-3"]
    assert by_id["rr40"]["expected"] == ["9"]
    for pid in ("rr36", "rr40"):
        assert by_id[pid]["prompt"] == "what is it squared", pid
    assert by_id["rr34"]["prompt"] == "what is it cubed"
    assert by_id["rr38"]["prompt"] == "what is that squared"
    # rr32 itself is untouched.
    assert by_id["rr32"]["prompt"] == "what is it squared"
    assert by_id["rr32"]["expected"] == ["144"]
    assert by_id["rr32"]["dialogue"] == "rr-it-squared"


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 14 workstream-2 expansion."""
    prompts = _load_prompts()
    counts: dict[str, int] = {}
    assert len(prompts) == 1469
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["reference_resolution"] == 40, (
        f"reference_resolution {counts['reference_resolution']} != 40")
    assert counts["math"] == 176, f"math {counts['math']} != 176"


def test_scorer_accepts_new_prompts() -> None:
    prompts = _load_prompts()
    by_id = {p["id"]: p for p in prompts}
    for pid in sorted(NEW_PHASE14_IDS):
        p = by_id[pid]
        canned = " ".join(p["expected"])
        passed, _detail = score_reply(p, canned)
        assert passed, pid
