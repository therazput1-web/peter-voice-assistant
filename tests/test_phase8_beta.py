"""Phase 8 tests: beta feedback + failure tracker (1F.3 / 1F.4, G19)."""

import pytest

from peter.beta import (KNOWN_FAILURES, feedback_summary, list_failures,
                        list_feedback, record_failure, seed_failures,
                        set_failure_status, set_feedback_status,
                        submit_feedback)
from peter.store import PeterStore


def _store(tmp_path):
    return PeterStore(str(tmp_path / "peter.db"))


def test_submit_and_list_feedback(tmp_path) -> None:
    store = _store(tmp_path)
    row = submit_feedback(store, "The timer voice is too quiet", "bug")
    assert row["id"] == 1
    assert row["status"] == "new"
    assert row["category"] == "bug"
    rows = list_feedback(store)
    assert len(rows) == 1
    assert rows[0]["text"] == "The timer voice is too quiet"
    store.close()


def test_submit_feedback_rejects_empty_and_bad_category(tmp_path) -> None:
    store = _store(tmp_path)
    with pytest.raises(ValueError):
        submit_feedback(store, "   ")
    with pytest.raises(ValueError):
        submit_feedback(store, "hello", "nonsense")
    assert list_feedback(store) == []
    store.close()


def test_feedback_status_flow_and_summary(tmp_path) -> None:
    store = _store(tmp_path)
    first = submit_feedback(store, "bug one", "bug")
    submit_feedback(store, "nice work", "praise")
    assert set_feedback_status(store, first["id"], "triaged") is True
    assert set_feedback_status(store, 999, "triaged") is False
    with pytest.raises(ValueError):
        set_feedback_status(store, first["id"], "bogus")
    summary = feedback_summary(store)
    assert summary["total"] == 2
    assert summary["by_category"]["bug"] == 1
    assert summary["by_category"]["praise"] == 1
    assert summary["by_status"]["triaged"] == 1
    assert summary["by_status"]["new"] == 1
    store.close()


def test_feedback_summary_empty_is_honest_zero(tmp_path) -> None:
    store = _store(tmp_path)
    assert feedback_summary(store)["total"] == 0
    store.close()


def test_seed_failures_is_recorded_list_only_and_idempotent(tmp_path) -> None:
    store = _store(tmp_path)
    first = seed_failures(store)
    assert first["inserted"] == len(KNOWN_FAILURES)
    assert first["already_present"] == 0
    second = seed_failures(store)
    assert second["inserted"] == 0
    assert second["already_present"] == len(KNOWN_FAILURES)
    rows = list_failures(store)
    assert len(rows) == len(KNOWN_FAILURES)
    titles = {row["title"] for row in rows}
    # Every seeded failure names a real source in the tracker/roadmap.
    for row in rows:
        assert row["source"], f"seeded failure without a source: {row['title']}"
        assert row["status"] == "open"
    assert "Playwright Chromium binary download fails in this VM" in titles
    assert "Shipped wake-word model fails the ship bars" in titles
    store.close()


def test_record_failure_and_fix(tmp_path) -> None:
    store = _store(tmp_path)
    seed_failures(store)
    row = record_failure(store, "Dashboard 500 on empty trace",
                         area="dashboard", source="manual test 2026-12-01")
    assert row["status"] == "open"
    with pytest.raises(ValueError):
        record_failure(store, "Dashboard 500 on empty trace")
    with pytest.raises(ValueError):
        record_failure(store, "  ")
    assert set_failure_status(store, row["id"], "fixed") is True
    assert set_failure_status(store, 999, "fixed") is False
    with pytest.raises(ValueError):
        set_failure_status(store, row["id"], "ignored")
    summary = list_failures(store, status="open")
    assert all(r["status"] == "open" for r in summary)
    store.close()
