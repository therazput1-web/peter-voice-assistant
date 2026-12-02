"""Tests for time-aware retrieval (PETER 5.0, Section 10, item 10.12).

All fixtures are fictional (sample user Aarav) with fixed datetimes
— no clock, no network, no real personal data. "Now" is pinned to
2026-12-02 12:00 so every window is deterministic.
"""

import datetime as dt

import pytest

from peter.episodic import EpisodicMemory
from peter.store import PeterStore
from peter.time_retrieval import (
    parse_time_window,
    recency_weight,
    time_aware_search_episodes,
    time_aware_search_memories,
)

NOW = dt.datetime(2026, 12, 2, 12, 0, 0)


@pytest.fixture
def store(tmp_path):
    db = PeterStore(db_path=str(tmp_path / "peter.db"))
    yield db
    db.close()


def _insert_memory(store, text, created_at):
    store.conn.execute(
        "INSERT INTO memories(category, text, source, confidence,"
        " created_at, data) VALUES (?, ?, ?, ?, ?, ?)",
        ("general", text, "user", 1.0, created_at, "{}"))
    store.conn.commit()


def _seed_memories(store):
    _insert_memory(store, "note about cricket practice drills",
                   "2026-11-28 09:00:00")
    _insert_memory(store, "note about cricket bat grip",
                   "2026-11-20 09:00:00")
    _insert_memory(store, "note about football training schedule",
                   "2026-11-25 09:00:00")


def _seed_episodes(store):
    episodic = EpisodicMemory(store)
    episodic.record("met Priya at the library", "2026-12-01 10:00:00",
                    who="Priya", where="library")
    episodic.record("played cricket with Rohan", "2026-11-28 16:00:00",
                    who="Rohan", where="college ground")
    episodic.record("visited the museum with Anaya", "2026-11-20 11:00:00",
                    who="Anaya", where="museum")
    episodic.record("attended a coding workshop", "2026-10-15 14:00:00",
                    where="college")
    return episodic


def test_parse_time_window_windows() -> None:
    window = parse_time_window("what did I do yesterday?", now=NOW)
    assert window is not None and window.label == "yesterday"
    assert window.start == dt.datetime(2026, 12, 1)
    assert window.end == dt.datetime(2026, 12, 2)

    window = parse_time_window("what did I do last week?", now=NOW)
    assert window is not None and window.label == "last_week"
    assert window.start == dt.datetime(2026, 11, 25)
    assert window.end == dt.datetime(2026, 12, 2)

    window = parse_time_window("what did I do today?", now=NOW)
    assert window is not None and window.label == "today"
    assert window.start == dt.datetime(2026, 12, 2)

    window = parse_time_window("what did I do in the last 3 days?", now=NOW)
    assert window is not None and window.label == "last_3_days"
    assert window.start == dt.datetime(2026, 11, 29)

    window = parse_time_window("what did I do on 2026-11-20?", now=NOW)
    assert window is not None and window.label == "on_2026-11-20"
    assert window.start == dt.datetime(2026, 11, 20)

    window = parse_time_window("what did I do on 20 November 2026?", now=NOW)
    assert window is not None and window.label == "on_2026-11-20"

    window = parse_time_window("what did I do last month?", now=NOW)
    assert window is not None and window.label == "last_month"
    assert window.start == dt.datetime(2026, 11, 1)
    assert window.end == dt.datetime(2026, 12, 1)


def test_parse_time_window_recency_and_none() -> None:
    window = parse_time_window("my most recent note about cricket", now=NOW)
    assert window is not None
    assert window.recency_only is True
    assert window.label == "most_recent"
    assert parse_time_window("what is my favourite colour?", now=NOW) is None
    assert parse_time_window("tell me about cricket", now=NOW) is None


def test_recency_weight_halves_every_half_life() -> None:
    assert recency_weight(dt.timedelta(days=0)) == 1.0
    assert recency_weight(dt.timedelta(days=7)) == pytest.approx(0.5)
    assert recency_weight(dt.timedelta(days=14)) == pytest.approx(0.25)
    assert recency_weight(dt.timedelta(days=3.5)) == pytest.approx(0.7071, abs=1e-4)
    # Future timestamps (clock skew) clamp to 1.0, never above.
    assert recency_weight(dt.timedelta(days=-2)) == 1.0
    with pytest.raises(ValueError):
        recency_weight(dt.timedelta(days=1), half_life_days=0)


def test_yesterday_returns_only_yesterdays_event(store) -> None:
    episodic = _seed_episodes(store)
    hits = time_aware_search_episodes(
        episodic, "what did I do yesterday?", now=NOW)
    assert [h["what"] for h in hits] == ["met Priya at the library"]
    assert hits[0]["time_window"] == "yesterday"


def test_last_week_excludes_older_events(store) -> None:
    episodic = _seed_episodes(store)
    hits = time_aware_search_episodes(
        episodic, "what did I do last week?", top_k=10, now=NOW)
    assert {h["what"] for h in hits} == {
        "met Priya at the library", "played cricket with Rohan"}
    assert all(h["time_window"] == "last_week" for h in hits)


def test_most_recent_note_comes_first(store) -> None:
    _seed_memories(store)
    hits = time_aware_search_memories(
        store, "my most recent note about cricket", now=NOW)
    assert len(hits) == 2
    assert "practice drills" in hits[0]["text"]  # 28 Nov beats 20 Nov
    assert "bat grip" in hits[1]["text"]
    assert hits[0]["time_window"] == "most_recent"


def test_recency_breaks_ties_between_equal_keyword_matches(store) -> None:
    _seed_memories(store)
    hits = time_aware_search_memories(store, "note about cricket", now=NOW)
    assert hits[0]["recency_weight"] > hits[1]["recency_weight"]
    assert "practice drills" in hits[0]["text"]


def test_untimed_query_is_plain_lexical_search(store) -> None:
    _seed_memories(store)
    hits = time_aware_search_memories(store, "note about football", now=NOW)
    assert len(hits) == 1
    assert "football" in hits[0]["text"]
    assert hits[0]["time_window"] is None


def test_old_exact_match_can_still_win_over_recent_weak_match(store) -> None:
    # Keyword weight 0.9: an old note matching both words beats a
    # recent note matching one — recency weights, it does not veto.
    _insert_memory(store, "cricket bat grip and practice drills",
                   "2026-01-01 09:00:00")
    _insert_memory(store, "cricket", "2026-12-01 09:00:00")
    hits = time_aware_search_memories(
        store, "cricket practice drills", now=NOW, keyword_weight=0.9)
    assert "practice drills" in hits[0]["text"]
    assert hits[0]["created_at"].startswith("2026-01-01")
