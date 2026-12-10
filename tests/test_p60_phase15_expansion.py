"""PETER 6.0 Phase 15, workstream 3 — deterministic expansion:
grouped multiplication + shopkeeper subtraction + optional-"of"
fraction multiples (Opportunity 1), colon-form + geometric
sequences (Opportunity 2), _VERIFIED_FACTS world-GK batch 2
(Opportunity 3).

- Opportunity 1: 10 skipped reasoning prompts (rs17-rs24, rs62,
  rs65) now answer locally, plus 10 new prompts (gm01-gm06,
  sk01-sk02, dl01-dl02). 1443 -> 1467 total, reasoning 135 -> 151.
- Opportunity 2: 6 skipped reasoning prompts (rs33-rs38) now
  answer locally, plus 6 new prompts (nx01-nx06).
- Opportunity 3: 21 skipped llm_path prompts (b28, b29, lp02-lp09,
  lp11-lp13, lp15, lp18-lp20, lp22, lp26, lp27, lp29) now answer
  locally — the three that passed only via a live web fetch
  (b29, lp02, lp06) now answer from the local table — plus 8 new
  prompts (gk01-gk08). llm_path 33 -> 41.
- The 118 un-skips also include the 84 skipped prompts that
  already passed locally; the 5 vacuous Tamil greetings tm13-tm17
  were un-skipped in Phase 16 (see tests/test_benchmark_prompts.py).

No microphone, model or network is needed for the unit-level
tests: fall-through cases call answer_deterministic directly
(the handle() fall-through would reach the web search). The
Assistant-level tests run in text mode on temp dirs. Live
behaviour of every new prompt was probe-verified through the
real text-mode Assistant before it was added (see
~/workspace/peter-phase60-15/expansion/apply-progress.md).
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
from tests.test_benchmark_prompts import NEW_PHASE15_IDS  # noqa: E402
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
# Opportunity 1 — grouped multiplication, positive paths
# ----------------------------------------------------------------------

def test_grouped_multiply_tray_shape(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("there are 12 eggs in a tray, how many in 5 trays")
    assert said[-1] == "The answer is 60."
    made.handle("there are 9 apples in a basket, how many in 4 baskets")
    assert said[-1] == "The answer is 36."
    made.handle("there are 11 books in a box, how many in 3 boxes")
    assert said[-1] == "The answer is 33."


def test_grouped_multiply_boxes_shape(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("there are 3 boxes with 4 pens each, how many pens in all")
    assert said[-1] == "The answer is 12."
    made.handle("there are 6 boxes with 8 pencils each, how many pencils in all")
    assert said[-1] == "The answer is 48."
    made.handle("there are 5 packets with 12 pens each, how many pens in all")
    assert said[-1] == "The answer is 60."


def test_grouped_multiply_decimal(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("there are 2.5 eggs in a tray, how many in 4 trays")
    assert said[-1] == "The answer is 10."


def test_grouped_multiply_statement_falls_through() -> None:
    # No question tail: a bare statement never matches.
    assert answer_deterministic("there are 12 eggs in a tray") is None
    assert answer_deterministic(
        "there are 3 boxes with 4 pens each") is None


def test_grouped_multiply_caps() -> None:
    # Operand over _MAX_WORD_NUMBER falls through instead of
    # yielding a spoken mega-number. (The 1e12 result cap is
    # unreachable here: two operands at most 100000 multiply to
    # at most 1e10, below the cap — so no result-cap case exists
    # for this handler.)
    assert answer_deterministic(
        "there are 200000 eggs in a tray, how many in 5 trays") is None
    assert answer_deterministic(
        "there are 200000 boxes with 4 pens each, how many pens in all"
        ) is None
    # ... while the same shapes at the cap still answer.
    assert answer_deterministic(
        "there are 100000 eggs in a tray, how many in 10 trays") == (
        "The answer is 1000000.")


# ----------------------------------------------------------------------
# Opportunity 1 — shopkeeper subtraction + optional "of"
# ----------------------------------------------------------------------

def test_shopkeeper_subtraction(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("a shopkeeper has 100 pens and sells 30. how many are left?")
    assert said[-1] == "The answer is 70."
    made.handle("a shopkeeper has 50 notebooks and sells 20. how many are left?")
    assert said[-1] == "The answer is 30."
    made.handle("the shopkeeper has 80 chocolates and sold 45. how many remain?")
    assert said[-1] == "The answer is 35."


def test_shopkeeper_without_left_falls_through() -> None:
    # No "left"/"remain" tail: a plain "has ... sells" statement
    # never reaches the branch.
    assert answer_deterministic(
        "a shopkeeper has 50 notebooks and sells 20") is None
    assert answer_deterministic(
        "a shopkeeper has 100 pens and sells 30") is None


def test_fraction_multiple_bare_form(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is double 25")
    assert said[-1] == "The answer is 50."
    made.handle("what is double 40")
    assert said[-1] == "The answer is 80."
    made.handle("what is triple 15")
    assert said[-1] == "The answer is 45."
    # ... and the "of" form still works (Phase 8 regression).
    made.handle("what is double of 12")
    assert said[-1] == "The answer is 24."
    made.handle("what is half of 90")
    assert said[-1] == "The answer is 45."


def test_fraction_multiple_cap() -> None:
    # Operand over _MAX_WORD_NUMBER falls through.
    assert answer_deterministic("what is double 200000") is None


# ----------------------------------------------------------------------
# Opportunity 2 — sequences, positive paths
# ----------------------------------------------------------------------

def test_sequence_colon_form(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what comes next: 2, 4, 6, 8")
    assert said[-1] == "The next number is 10."
    made.handle("what comes next: 4, 8, 12, 16")
    assert said[-1] == "The next number is 20."
    made.handle("what comes next: 7, 14, 21, 28")
    assert said[-1] == "The next number is 35."


def test_sequence_colon_descending(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what comes next: 100, 90, 80, 70")
    assert said[-1] == "The next number is 60."
    made.handle("what comes next: 90, 80, 70, 60")
    assert said[-1] == "The next number is 50."


def test_sequence_geometric(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what comes next: 1, 2, 4, 8")
    assert said[-1] == "The next number is 16."
    made.handle("what comes next: 3, 6, 12, 24")
    assert said[-1] == "The next number is 48."


def test_sequence_series_forms_still_work(tmp_path, monkeypatch) -> None:
    # Phase 12 sentence forms are untouched by the colon form.
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is the next number in the series 2, 4, 6, 8")
    assert said[-1] == "The next number is 10."
    made.handle("what comes next in the series 5, 10, 15, 20")
    assert said[-1] == "The next number is 25."


def test_sequence_fall_through() -> None:
    # Neither constant-difference nor constant-ratio: no guessing.
    assert answer_deterministic("what comes next: 2, 3, 5, 8") is None
    # Only 2 terms: too few to establish a pattern.
    assert answer_deterministic("what comes next: 2, 4") is None
    # Ratio 1.5: the integer-ratio guard rejects it.
    assert answer_deterministic("what comes next: 2, 3, 4.5") is None
    # A term over the cap.
    assert answer_deterministic(
        "what comes next: 200000, 400000, 600000") is None
    # A constant sequence still answers via the arithmetic branch.
    assert answer_deterministic("what comes next: 5, 5, 5") == (
        "The next number is 5.")


# ----------------------------------------------------------------------
# Opportunity 3 — verified-facts GK batch 2
# ----------------------------------------------------------------------

_NEW_FACTS = {
    "what is the capital of france": "The capital of France is Paris.",
    "what is the capital of japan": "The capital of Japan is Tokyo.",
    "what is the capital of germany": "The capital of Germany is Berlin.",
    "what is the capital of australia": "The capital of Australia is Canberra.",
    "what is the capital of canada": "The capital of Canada is Ottawa.",
    "what is the capital of russia": "The capital of Russia is Moscow.",
    "what is the capital of china": "The capital of China is Beijing.",
    "what is the capital of italy": "The capital of Italy is Rome.",
    "what is the capital of spain": "The capital of Spain is Madrid.",
    "what is the capital of egypt": "The capital of Egypt is Cairo.",
    "who wrote romeo and juliet": (
        "Romeo and Juliet was written by William Shakespeare."),
    "what is the largest planet": (
        "The largest planet in the Solar System is Jupiter."),
    "how many states are there in india": "There are 28 states in India.",
    "what is the largest ocean on earth": (
        "The largest ocean on Earth is the Pacific Ocean."),
    "which planet is known as the red planet": "Mars is known as the Red Planet.",
    "who painted the mona lisa": (
        "The Mona Lisa was painted by Leonardo da Vinci."),
    "what is the tallest mountain on earth": (
        "The tallest mountain on Earth is Mount Everest."),
    "how many months are there in a year": "There are 12 months in a year.",
    "what gas do plants absorb from the air": (
        "Plants absorb carbon dioxide from the air."),
    "what is the boiling point of water": (
        "The boiling point of water is 100 degrees Celsius at sea level."),
    "what is the main language spoken in brazil": (
        "The main language spoken in Brazil is Portuguese."),
    "what is the capital of portugal": "The capital of Portugal is Lisbon.",
    "what is the capital of mexico": "The capital of Mexico is Mexico City.",
    "what is the capital of argentina": (
        "The capital of Argentina is Buenos Aires."),
    "what is the capital of greece": "The capital of Greece is Athens.",
    "who wrote hamlet": "Hamlet was written by William Shakespeare.",
    "what is the smallest planet": (
        "The smallest planet in the Solar System is Mercury."),
    "what is the freezing point of water": (
        "The freezing point of water is 0 degrees Celsius."),
    "what gas do humans need to breathe": "Humans need oxygen to breathe.",
}


def test_verified_facts_new_entries() -> None:
    for question, answer in _NEW_FACTS.items():
        assert answer_deterministic(question) == answer, question


def test_verified_facts_assistant_level(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is the capital of france")
    assert said[-1] == "The capital of France is Paris."
    made.handle("how many states are there in india")
    assert said[-1] == "There are 28 states in India."
    made.handle("what gas do humans need to breathe")
    assert said[-1] == "Humans need oxygen to breathe."


def test_verified_facts_now_local_not_web(tmp_path, monkeypatch) -> None:
    # b29 / lp02 / lp06 passed only via a live web fetch before
    # this phase; the local table must now win over the web path.
    made, said = _assistant(tmp_path, monkeypatch)
    for question, answer in (
            ("what is the capital of japan",
             "The capital of Japan is Tokyo."),
            ("what is the capital of germany",
             "The capital of Germany is Berlin."),
            ("what is the capital of china",
             "The capital of China is Beijing.")):
        made.handle(question)
        assert said[-1] == answer, question
        assert "From the web" not in said[-1], question


def test_verified_facts_no_collisions() -> None:
    # The existing India entry is untouched, and the wiki-path
    # prompts still fall through here (they route to the wiki
    # tool, unchanged) — in particular "gravity" must not match
    # the "graviti" misspelling entry or any new fact.
    assert answer_deterministic("what is the capital of india") == (
        "The capital of India is New Delhi.")
    assert answer_deterministic("what is gravity") is None
    assert answer_deterministic("what is photosynthesis") is None
    # Distinct authors, distinct answers, no cross-talk.
    assert answer_deterministic("who wrote romeo and juliet") == (
        "Romeo and Juliet was written by William Shakespeare.")
    assert answer_deterministic("who wrote hamlet") == (
        "Hamlet was written by William Shakespeare.")
    # The Hinglish normalizer rewrites "mona" -> "many" before
    # the deterministic branch runs, so the normalised form must
    # also match (lp19 failed through the real Assistant until
    # this trigger was added).
    assert answer_deterministic("who painted the many lisa") == (
        "The Mona Lisa was painted by Leonardo da Vinci.")


# ----------------------------------------------------------------------
# Prompt-set checks for the 24 new prompts
# ----------------------------------------------------------------------

def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1443 after the Phase 14 workstream-2 expansion; this
    # workstream added 24 more.
    assert len(prompts) == 1576
    by_id = {p["id"]: p for p in prompts}
    assert NEW_PHASE15_IDS <= set(by_id), (
        NEW_PHASE15_IDS - set(by_id))
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE15_IDS:
        p = by_id[pid]
        assert p["mode"] == "contains", pid
        assert not p.get("llm_fallback"), pid
        text = " ".join(p["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    for pid in (f"gm{i:02d}" for i in range(1, 7)):
        assert by_id[pid]["category"] == "reasoning", pid
    for pid in (f"sk{i:02d}" for i in range(1, 3)):
        assert by_id[pid]["category"] == "reasoning", pid
    for pid in (f"dl{i:02d}" for i in range(1, 3)):
        assert by_id[pid]["category"] == "reasoning", pid
    for pid in (f"nx{i:02d}" for i in range(1, 7)):
        assert by_id[pid]["category"] == "reasoning", pid
    for pid in (f"gk{i:02d}" for i in range(1, 9)):
        assert by_id[pid]["category"] == "llm_path", pid
    assert by_id["gm01"]["expected"] == ["36"]
    assert by_id["gm06"]["expected"] == ["60"]
    assert by_id["sk02"]["expected"] == ["35"]
    assert by_id["dl01"]["expected"] == ["80"]
    assert by_id["nx04"]["expected"] == ["48"]
    assert by_id["gk02"]["expected"] == ["mexico city"]
    assert by_id["gk07"]["expected"] == ["0 degrees"]


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 15 workstream-3 expansion.

    Phase 18 workstream 3 added 1 more reasoning prompt
    (reasoning 151 -> 152) on top of the Phase 15 counts.
    """
    prompts = _load_prompts()
    counts: dict[str, int] = {}
    assert len(prompts) == 1576
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["reasoning"] == 155, (
        f"reasoning {counts['reasoning']} != 155")
    assert counts["llm_path"] == 41, (
        f"llm_path {counts['llm_path']} != 41")


def test_unskipped_prompts_now_flag_free() -> None:
    """The 118 un-skips carry no llm_fallback flag any more; Phase
    16 un-skipped the last 5 (tm13-tm17) too, so no prompt carries
    the flag at all."""
    prompts = _load_prompts()
    flagged = {p["id"] for p in prompts if p.get("llm_fallback")}
    assert flagged == set(), flagged
    by_id = {p["id"]: p for p in prompts}
    for pid in ("rs17", "rs24", "rs33", "rs38", "rs62", "rs65",
                "b28", "b29", "lp02", "lp06", "lp13", "lp22", "lp29",
                "rs01", "rs70", "lp01", "lp30", "tm18", "tm19",
                "tm13", "tm14", "tm15", "tm16", "tm17"):
        assert not by_id[pid].get("llm_fallback"), pid


def test_scorer_accepts_new_prompts() -> None:
    prompts = _load_prompts()
    by_id = {p["id"]: p for p in prompts}
    for pid in sorted(NEW_PHASE15_IDS):
        p = by_id[pid]
        canned = " ".join(p["expected"])
        passed, _detail = score_reply(p, canned)
        assert passed, pid
