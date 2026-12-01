"""PETER 4.1 P2 item 50 tests: general undo beyond expenses.

Covers: reminder undo (happy path + already-fired refusal),
the general undo_last dispatcher (expense path, honest refusal
for non-undoable actions, LIFO — no skipping to an older action),
and the empty-log case. All data is fictional.
"""

import json

import pytest

from peter.audit import undo_last, undo_last_reminder
from peter.store import PeterStore


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("PETER_DB_PATH", str(tmp_path / "peter.db"))
    s = PeterStore(str(tmp_path / "peter.db"))
    yield s
    s.close()


def _add_reminder_with_job(store, title="Fictional dentist appointment"):
    reminder_id = store.add_reminder(title, "2026-12-02 10:00:00")
    store.add_job(f"reminder:{reminder_id}", "2026-12-02 10:00:00",
                  {"title": title})
    store.audit("reminder.add", str(reminder_id), title)
    return reminder_id


def test_undo_last_reminder_removes_row_and_job(store) -> None:
    reminder_id = _add_reminder_with_job(store)
    assert store.get_reminder(reminder_id) is not None

    removed = undo_last_reminder(store)

    assert removed is not None
    assert removed["id"] == reminder_id
    assert removed["title"] == "Fictional dentist appointment"
    assert store.get_reminder(reminder_id) is None
    jobs = store.conn.execute(
        "SELECT * FROM jobs WHERE name = ?",
        (f"reminder:{reminder_id}",)).fetchall()
    assert jobs == []
    # The audit row is marked undone, so a second undo finds nothing.
    assert undo_last_reminder(store) is None


def test_undo_last_reminder_refuses_already_fired(store) -> None:
    reminder_id = _add_reminder_with_job(store)
    store.update_reminder(reminder_id, done=1)

    assert undo_last_reminder(store) is None
    # The fired reminder is left alone — undo must not delete history.
    assert store.get_reminder(reminder_id) is not None


def test_undo_last_reminder_nothing_audited(store) -> None:
    assert undo_last_reminder(store) is None


def test_undo_last_dispatches_to_expense(tmp_path, store) -> None:
    (tmp_path / "expenses.json").write_text(
        json.dumps([{"amount": 50.0, "note": "food",
                     "date": "2026-12-01"}]))
    store.audit("tool_call.execute", "add_expense",
                "{'amount': 50.0, 'category': 'food'}")

    result = undo_last(store, str(tmp_path))

    assert result["ok"] is True
    assert result["action"] == "tool_call.execute"
    assert result["undone"]["amount"] == 50.0
    assert json.loads((tmp_path / "expenses.json").read_text()) == []


def test_undo_last_dispatches_to_reminder(store) -> None:
    reminder_id = _add_reminder_with_job(store)

    result = undo_last(store)

    assert result["ok"] is True
    assert result["action"] == "reminder.add"
    assert result["undone"]["id"] == reminder_id
    assert store.get_reminder(reminder_id) is None


def test_undo_last_empty_log_is_honest(store) -> None:
    result = undo_last(store)
    assert result["ok"] is False
    assert result["action"] is None
    assert "nothing to undo" in result["reason"]


def test_undo_last_non_undoable_action_reports_honestly(store, tmp_path) -> None:
    # A non-undoable action is the LATEST entry, with an older
    # undoable expense underneath it. Undo must NOT skip the
    # latest action to undo the older expense — that would be a
    # surprise. It reports the latest action honestly instead.
    (tmp_path / "expenses.json").write_text(
        json.dumps([{"amount": 50.0, "note": "food",
                     "date": "2026-12-01"}]))
    store.audit("tool_call.execute", "add_expense",
                "{'amount': 50.0, 'category': 'food'}")
    store.audit("tool_call.execute", "send_sms",
                "{'to': '9876543210', 'body': 'fictional test'}")

    result = undo_last(store, str(tmp_path))

    assert result["ok"] is False
    assert result["action"] == "tool_call.execute"
    assert "cannot be undone" in result["reason"]
    assert "no safe inverse" in result["reason"]
    # The older expense is untouched.
    assert len(json.loads((tmp_path / "expenses.json").read_text())) == 1


def test_undo_last_memory_edit_reports_why(store) -> None:
    # Memory edits cannot be undone: the previous text is not
    # recorded anywhere. The refusal must say that, not just "no".
    memory_id = store.add_memory("fictional old fact", category="general")
    store.update_memory(memory_id, "fictional new fact")
    store.audit("memory.edit", str(memory_id), "fictional new fact")

    result = undo_last(store)

    assert result["ok"] is False
    assert result["action"] == "memory.edit"
    assert "previous text is not recorded" in result["reason"]
    # The edit stands.
    assert store.list_memories()[0]["text"] == "fictional new fact"


def test_undo_last_twice_second_is_empty(store) -> None:
    _add_reminder_with_job(store)
    assert undo_last(store)["ok"] is True
    second = undo_last(store)
    assert second["ok"] is False
    assert "nothing to undo" in second["reason"]


def test_undo_last_expense_without_project_root_is_honest(store, tmp_path) -> None:
    (tmp_path / "expenses.json").write_text(
        json.dumps([{"amount": 50.0, "note": "food",
                     "date": "2026-12-01"}]))
    store.audit("tool_call.execute", "add_expense",
                "{'amount': 50.0, 'category': 'food'}")

    result = undo_last(store)  # no project_root given

    assert result["ok"] is False
    assert "project root" in result["reason"]
    assert len(json.loads((tmp_path / "expenses.json").read_text())) == 1
