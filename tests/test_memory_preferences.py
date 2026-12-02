"""Tests for preference learning (PETER 5.0, Section 10, item 10.10).

Two measurements, both on fictional data:

1. **Routine learning is actually measured** — the existing
   :func:`peter.proactive.routines.detect_patterns` is run over a
   synthetic history with planted patterns, and the detection rate
   is asserted (this is the evaluation the roadmap said was
   missing; it passes, so routine learning itself needed no fix).
2. **Preference learning from repeated choices** — the gap that
   WAS real: no choice-based preference learning existed at all.
   :class:`peter.preferences.PreferenceLearner` is the new module,
   and these tests measure it: repeated choices learn, a split
   vote does not, and too little data does not.

All fixtures are fictional (sample user Alex) with fixed datetimes.
"""

import datetime as dt

import pytest

from peter.preferences import MIN_OBSERVATIONS, PreferenceLearner
from peter.proactive.routines import RoutineRecord, detect_patterns
from peter.store import PeterStore


@pytest.fixture
def learner(tmp_path):
    store = PeterStore(db_path=str(tmp_path / "peter.db"))
    pref = PreferenceLearner(store)
    yield pref
    store.close()


# ---------------------------------------------------------------------------
# 10.10 evaluation, part 1: routine learning, measured
# ---------------------------------------------------------------------------

def _planted_history():
    """Three planted routines (5x, 4x, 3x) + two one-offs."""
    records = []
    # Morning walk: 5 times, always ~07:00, weekdays.
    for day in (24, 25, 26, 27, 28):
        records.append(RoutineRecord(
            "Morning walk", dt.datetime(2026, 11, day, 7, 5)))
    # Evening reading: 4 times, scattered hours (still a pattern).
    for day, hour in ((24, 19), (25, 21), (26, 20), (27, 19)):
        records.append(RoutineRecord(
            "Evening reading", dt.datetime(2026, 11, day, hour)))
    # Lunch at canteen: 3 times, always 13:00.
    for day in (24, 25, 26):
        records.append(RoutineRecord(
            "Lunch at canteen", dt.datetime(2026, 11, day, 13, 0)))
    # One-offs: too few to be patterns.
    records.append(RoutineRecord(
        "Weekend cycling", dt.datetime(2026, 11, 28, 9, 0)))
    records.append(RoutineRecord(
        "Weekend cycling", dt.datetime(2026, 11, 29, 9, 30)))
    return records


def test_routine_learning_detects_all_planted_patterns() -> None:
    """Measured: 3/3 planted patterns detected, 1 action too few."""
    result = detect_patterns(_planted_history())
    found = {p.action for p in result["patterns"]}
    assert found == {"Morning walk", "Evening reading", "Lunch at canteen"}
    assert result["too_few"] == ["Weekend cycling"]
    walk = next(p for p in result["patterns"] if p.action == "Morning walk")
    assert walk.occurrences == 5
    assert walk.typical_hour == 7
    assert walk.confidence > 0.5


def test_routine_learning_needs_minimum_occurrences() -> None:
    records = [RoutineRecord("Morning walk", dt.datetime(2026, 11, 24, 7, 5)),
               RoutineRecord("Morning walk", dt.datetime(2026, 11, 25, 7, 5))]
    result = detect_patterns(records)
    assert result["patterns"] == []
    assert result["too_few"] == ["Morning walk"]


# ---------------------------------------------------------------------------
# 10.10 evaluation, part 2: preference learning from repeated choices
# ---------------------------------------------------------------------------

def test_repeated_choice_learns_a_preference(learner) -> None:
    for _ in range(4):
        learner.record_choice("morning drink", "tea", ["tea", "coffee"])
    learner.record_choice("morning drink", "coffee", ["tea", "coffee"])
    preference = learner.get_preference("morning drink")
    assert preference is not None
    assert preference["option"] == "tea"
    assert preference["chosen_count"] == 4
    assert preference["total_choices"] == 5
    assert preference["share"] == pytest.approx(0.8)
    assert 0.0 < preference["confidence"] <= preference["share"]


def test_split_vote_learns_nothing(learner) -> None:
    learner.record_choice("evening snack", "samosa", ["samosa", "biscuits"])
    learner.record_choice("evening snack", "biscuits", ["samosa", "biscuits"])
    learner.record_choice("evening snack", "samosa", ["samosa", "biscuits"])
    learner.record_choice("evening snack", "biscuits", ["samosa", "biscuits"])
    assert learner.get_preference("evening snack") is None


def test_too_few_choices_learns_nothing(learner) -> None:
    learner.record_choice("morning drink", "tea", ["tea", "coffee"])
    learner.record_choice("morning drink", "tea", ["tea", "coffee"])
    assert learner.get_preference("morning drink") is None
    learner.record_choice("morning drink", "tea", ["tea", "coffee"])
    assert learner.get_preference("morning drink") is not None


def test_minimum_share_boundary(learner) -> None:
    # 3 of 5 = 0.6 share: exactly at the threshold, so it learns.
    for choice in ("tea", "tea", "tea", "coffee", "coffee"):
        learner.record_choice("morning drink", choice, ["tea", "coffee"])
    preference = learner.get_preference("morning drink")
    assert preference is not None
    assert preference["option"] == "tea"
    assert preference["share"] == pytest.approx(0.6)
    # 2 of 5 = 0.4 top share (three options split): below the
    # threshold, so no preference is learned.
    for choice in ("coffee", "tea", "coffee", "tea", "juice"):
        learner.record_choice("evening drink", choice,
                              ["tea", "coffee", "juice"])
    assert learner.get_preference("evening drink") is None


def test_preference_grows_more_confident_with_more_evidence(learner) -> None:
    for _ in range(MIN_OBSERVATIONS):
        learner.record_choice("morning drink", "tea", ["tea", "coffee"])
    early = learner.get_preference("morning drink")
    for _ in range(7):
        learner.record_choice("morning drink", "tea", ["tea", "coffee"])
    late = learner.get_preference("morning drink")
    assert early is not None and late is not None
    assert late["confidence"] > early["confidence"]
    assert late["share"] == pytest.approx(1.0)


def test_choice_counts_and_forget(learner) -> None:
    learner.record_choice("morning drink", "tea", ["tea", "coffee"])
    learner.record_choice("morning drink", "coffee", ["tea", "coffee"])
    counts = {row["option_text"]: row for row in
              learner.choice_counts("morning drink")}
    assert counts["tea"]["chosen_count"] == 1
    assert counts["tea"]["shown_count"] == 2
    assert counts["coffee"]["chosen_count"] == 1
    assert learner.list_preferences() == []
    assert learner.forget_context("morning drink") == 2
    assert learner.choice_counts("morning drink") == []


def test_record_choice_rejects_empty_values(learner) -> None:
    with pytest.raises(ValueError):
        learner.record_choice("", "tea")
    with pytest.raises(ValueError):
        learner.record_choice("morning drink", "")
