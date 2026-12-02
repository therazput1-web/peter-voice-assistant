"""Tests for episodic memory (PETER 5.0, Section 10, item 10.9).

All fixtures are fictional (sample user Aarav, fictional friends
Priya/Rohan/Anaya) with fixed datetimes — no clock, no network, no
real personal data.
"""

import pytest

from peter.episodic import EpisodicMemory
from peter.store import PeterStore


@pytest.fixture
def episodic(tmp_path):
    store = PeterStore(db_path=str(tmp_path / "peter.db"))
    memory = EpisodicMemory(store)
    yield memory
    store.close()


def _seed(episodic):
    episodic.record("met Priya at the library", "2026-12-01 10:00:00",
                    who="Priya", where="library")
    episodic.record("played cricket with Rohan", "2026-11-28 16:00:00",
                    who="Rohan", where="college ground")
    episodic.record("visited the museum with Anaya", "2026-11-20 11:00:00",
                    who="Anaya", where="museum")
    episodic.record("attended a coding workshop", "2026-10-15 14:00:00",
                    where="college")


def test_record_and_get(episodic) -> None:
    episode_id = episodic.record("met Priya at the library",
                                 "2026-12-01 10:00:00",
                                 who="Priya", where="library",
                                 context="borrowed a Python book")
    row = episodic.get(episode_id)
    assert row is not None
    assert row["what"] == "met Priya at the library"
    assert row["who"] == "Priya"
    assert row["where_text"] == "library"
    assert row["occurred_at"] == "2026-12-01 10:00:00"
    assert episodic.count() == 1


def test_record_accepts_datetime(episodic) -> None:
    import datetime as dt

    episode_id = episodic.record(
        "morning walk", dt.datetime(2026, 12, 1, 7, 0, 0))
    assert episodic.get(episode_id)["occurred_at"] == "2026-12-01 07:00:00"


def test_record_rejects_empty_what_and_bad_time(episodic) -> None:
    with pytest.raises(ValueError):
        episodic.record("", "2026-12-01 10:00:00")
    with pytest.raises(ValueError):
        episodic.record("something happened", "not a date")


def test_list_events_by_range(episodic) -> None:
    _seed(episodic)
    events = episodic.list_events(start="2026-11-25 00:00:00",
                                  end="2026-12-02 00:00:00")
    whats = [e["what"] for e in events]
    assert whats == ["met Priya at the library",
                     "played cricket with Rohan"]
    # End bound is exclusive: 2026-11-28 is out when end is that day.
    events = episodic.list_events(start="2026-11-20 00:00:00",
                                  end="2026-11-28 00:00:00")
    assert [e["what"] for e in events] == ["visited the museum with Anaya"]


def test_recent_newest_first(episodic) -> None:
    _seed(episodic)
    recent = episodic.recent(limit=2)
    assert [e["what"] for e in recent] == [
        "met Priya at the library", "played cricket with Rohan"]


def test_by_person(episodic) -> None:
    _seed(episodic)
    priya = episodic.by_person("Priya")
    assert len(priya) == 1
    assert priya[0]["what"] == "met Priya at the library"
    assert episodic.by_person("Nobody") == []


def test_search_token_overlap_then_recency(episodic) -> None:
    _seed(episodic)
    hits = episodic.search("cricket Rohan")
    assert len(hits) == 1
    assert hits[0]["what"] == "played cricket with Rohan"
    assert episodic.search("quantum physics") == []


def test_summarize_day(episodic) -> None:
    _seed(episodic)
    summary = episodic.summarize_day("2026-12-01")
    assert "10:00" in summary
    assert "met Priya at the library" in summary
    assert "Priya" in summary and "library" in summary
    assert episodic.summarize_day("2026-12-02") == ""


def test_delete(episodic) -> None:
    _seed(episodic)
    assert episodic.count() == 4
    first = episodic.recent(limit=1)[0]
    assert episodic.delete(first["id"]) is True
    assert episodic.count() == 3
    assert episodic.delete(first["id"]) is False


def test_episodes_are_distinct_from_semantic_facts(tmp_path) -> None:
    """Episodes live in their own table — they never appear as facts."""
    store = PeterStore(db_path=str(tmp_path / "peter.db"))
    memory = EpisodicMemory(store)
    memory.record("met Priya at the library", "2026-12-01 10:00:00",
                  who="Priya")
    assert store.list_memories() == []
    assert memory.count() == 1
    store.close()
