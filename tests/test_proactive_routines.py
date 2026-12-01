"""Tests for peter.proactive.routines — Routine Learning (3E.31).

Run: ``python -m pytest tests/test_proactive_routines.py -q``

All fixtures are fictional (sample user "Alex") and deterministic:
fixed datetimes, no clock, no network, no files. No routine is
invented — every reported pattern comes from the records given.
"""

import datetime as dt

from peter.proactive.routines import (
    RoutineRecord,
    detect_patterns,
    pattern_summary,
)


def _alex_records():
    # Alex's morning walk: 5 times, always around 07:00, Mon-Fri.
    records = [
        RoutineRecord("Morning walk", dt.datetime(2026, 11, 24, 7, 5)),
        RoutineRecord("Morning walk", dt.datetime(2026, 11, 25, 7, 2)),
        RoutineRecord("morning walk", dt.datetime(2026, 11, 26, 7, 10)),
        RoutineRecord("Morning walk", dt.datetime(2026, 11, 27, 6, 58)),
        RoutineRecord("Morning walk", dt.datetime(2026, 11, 28, 7, 0)),
        # Alex's evening reading: 3 times, scattered hours.
        RoutineRecord("Evening reading", dt.datetime(2026, 11, 24, 19, 0)),
        RoutineRecord("Evening reading", dt.datetime(2026, 11, 25, 21, 30)),
        RoutineRecord("Evening reading", dt.datetime(2026, 11, 27, 20, 15)),
        # Too few to call a pattern.
        RoutineRecord("Weekend cycling", dt.datetime(2026, 11, 28, 9, 0)),
        RoutineRecord("Weekend cycling", dt.datetime(2026, 11, 29, 9, 30)),
    ]
    return records


def test_consistent_routine_detected_with_typical_hour() -> None:
    result = detect_patterns(_alex_records())
    walk = next(p for p in result["patterns"] if p.action == "Morning walk")
    assert walk.occurrences == 5
    assert walk.typical_hour == 7
    assert walk.hour_spread == 2  # hours 6 and 7
    assert walk.streak == 5  # five consecutive days
    assert walk.first_seen == dt.date(2026, 11, 24)
    assert walk.last_seen == dt.date(2026, 11, 28)


def test_consistent_routine_has_higher_confidence_than_scattered() -> None:
    result = detect_patterns(_alex_records())
    by_action = {p.action: p for p in result["patterns"]}
    assert by_action["Morning walk"].confidence > \
        by_action["Evening reading"].confidence


def test_too_few_occurrences_reported_not_invented() -> None:
    result = detect_patterns(_alex_records())
    assert "Weekend cycling" in result["too_few"]
    assert all(p.action != "Weekend cycling" for p in result["patterns"])


def test_min_occurrences_threshold_respected() -> None:
    result = detect_patterns(_alex_records(), min_occurrences=6)
    assert result["patterns"] == []
    assert "Morning walk" in result["too_few"]


def test_empty_records_give_empty_result() -> None:
    result = detect_patterns([])
    assert result == {"patterns": [], "too_few": []}
    assert pattern_summary(result) == "No routine records to learn from."


def test_streak_breaks_on_gap() -> None:
    records = [
        RoutineRecord("Gym", dt.datetime(2026, 11, 24, 18, 0)),
        RoutineRecord("Gym", dt.datetime(2026, 11, 25, 18, 0)),
        RoutineRecord("Gym", dt.datetime(2026, 11, 28, 18, 0)),
        RoutineRecord("Gym", dt.datetime(2026, 11, 29, 18, 0)),
        RoutineRecord("Gym", dt.datetime(2026, 11, 30, 18, 0)),
    ]
    result = detect_patterns(records)
    assert result["patterns"][0].streak == 3  # 28th-30th, not 5


def test_summary_names_patterns_and_too_few() -> None:
    summary = pattern_summary(detect_patterns(_alex_records()))
    assert "Morning walk: usually around 07:00" in summary
    assert "Not enough data yet for: Weekend cycling." in summary
