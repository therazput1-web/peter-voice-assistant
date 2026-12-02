"""Tests for contradiction resolution (PETER 5.0, Section 10, item 10.11).

All fixtures are fictional (sample user Aarav) — no real personal
data. The contract under test: a contradiction is detected, both
facts are kept, the newer one wins answers, and the conflict is
flagged instead of hidden.
"""

import pytest

from peter.contradictions import (
    conflict_count,
    current_answer,
    find_conflict,
    list_conflicts,
    parse_fact,
    record_fact,
)
from peter.store import PeterStore


@pytest.fixture
def store(tmp_path):
    db = PeterStore(db_path=str(tmp_path / "peter.db"))
    yield db
    db.close()


def test_parse_fact_templates() -> None:
    assert parse_fact("my favourite colour is red") == ("favorite_color", "red")
    assert parse_fact("my favorite color is blue") == ("favorite_color", "blue")
    assert parse_fact("My favourite food is biryani") == ("favorite_food", "biryani")
    assert parse_fact("my city is Delhi") == ("city", "delhi")
    assert parse_fact("I live in Mumbai") == ("city", "mumbai")
    assert parse_fact("my goal is to learn piano") == ("goal", "to learn piano")
    assert parse_fact("the sky is blue today") is None
    assert parse_fact("remember to call mom") is None
    assert parse_fact("") is None


def test_no_conflict_for_first_fact(store) -> None:
    result = record_fact(store, "my favourite colour is blue")
    assert result["conflict"] is None
    assert conflict_count(store) == 0
    answer = current_answer(store, "favorite_color")
    assert answer is not None
    assert answer["value"] == "blue"
    assert answer["has_conflict"] is False


def test_contradiction_detected_old_kept_new_preferred(store) -> None:
    old = record_fact(store, "my favourite colour is blue")
    result = record_fact(store, "my favourite colour is green")
    assert result["conflict"] is not None
    conflict = result["conflict"]
    assert conflict["old_value"] == "blue"
    assert conflict["new_value"] == "green"
    assert conflict["old_memory_id"] == old["memory_id"]
    assert conflict["resolution"] == "newer_preferred"
    # The old memory is superseded (no longer live) but still in the DB.
    live_ids = [row["id"] for row in store.list_memories(limit=100)]
    assert old["memory_id"] not in live_ids
    assert result["memory_id"] in live_ids
    kept = store.conn.execute(
        "SELECT * FROM memories WHERE id = ?",
        (old["memory_id"],)).fetchone()
    assert kept is not None
    assert kept["superseded_by"] == result["memory_id"]
    # The answer prefers the newer value and flags the conflict.
    answer = current_answer(store, "favorite_color")
    assert answer is not None
    assert answer["value"] == "green"
    assert answer["has_conflict"] is True
    assert answer["previous_values"] == ["blue"]
    assert len(list_conflicts(store)) == 1


def test_restating_same_fact_is_not_a_conflict(store) -> None:
    record_fact(store, "my favourite colour is blue")
    result = record_fact(store, "my favourite colour is blue")
    assert result["conflict"] is None
    assert conflict_count(store) == 0


def test_unrelated_fact_is_not_a_conflict(store) -> None:
    record_fact(store, "my favourite colour is blue")
    result = record_fact(store, "my favourite food is biryani")
    assert result["conflict"] is None
    assert conflict_count(store) == 0
    assert current_answer(store, "favorite_food")["value"] == "biryani"


def test_unparsable_text_is_stored_without_a_check(store) -> None:
    result = record_fact(store, "remember to water the plants")
    assert result["conflict"] is None
    assert conflict_count(store) == 0
    assert store.list_memories(limit=100)[0]["text"] == \
        "remember to water the plants"


def test_find_conflict_matches_attribute_only(store) -> None:
    record_fact(store, "my favourite colour is blue")
    assert find_conflict(store, "favorite_color", "red") is not None
    assert find_conflict(store, "favorite_color", "blue") is None
    assert find_conflict(store, "favorite_food", "red") is None


def test_spelling_variants_are_the_same_attribute(store) -> None:
    record_fact(store, "my favourite colour is blue")
    result = record_fact(store, "my favorite color is green")
    assert result["conflict"] is not None
    assert result["conflict"]["attribute"] == "favorite_color"


def test_list_conflicts_filtered_by_attribute(store) -> None:
    record_fact(store, "my favourite colour is blue")
    record_fact(store, "my favourite colour is green")
    record_fact(store, "my city is Delhi")
    record_fact(store, "I live in Mumbai")
    assert len(list_conflicts(store)) == 2
    assert len(list_conflicts(store, attribute="city")) == 1
    assert list_conflicts(store, attribute="city")[0]["old_value"] == "delhi"
    assert current_answer(store, "unknown_attribute") is None
