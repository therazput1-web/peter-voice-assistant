"""Legacy JSON readers -> peter.db (Phase 2, A2.11).

Each module keeps its JSON behaviour exactly (existing tests cover
that); with ``store=`` the same functions read/write the store, and
the store path is used only once the store holds that domain (or the
JSON file is gone) — before migration the JSON file stays
authoritative, so state is never split.
"""

import datetime
import json

from peter import contacts, deadlines, diary, expenses, habits
from peter.store import PeterStore


def _store(tmp_path):
    return PeterStore(str(tmp_path / "peter.db"))


# -- expenses ---------------------------------------------------------
def test_expenses_store_parity(tmp_path) -> None:
    store = _store(tmp_path)
    # Date-relative: expense_summary() totals the CURRENT month, so the
    # expenses must be dated today (a fixed 2026-11-30 date passed on
    # 30 Nov and failed from 1 Dec once the current month moved on).
    day = datetime.date.today()
    missing = str(tmp_path / "no-expenses.json")  # store path (no JSON)
    assert expenses.add_expense(missing, 100.0, "chai",
                                datetime.datetime(day.year, day.month, day.day,
                                                  9, 0),
                                store=store) is not None
    expenses.add_expense(missing, 50.0, "bus",
                         datetime.datetime(day.year, day.month, day.day,
                                           10, 0), store=store)
    assert expenses.total(expenses.expenses_on(missing, day, store=store)) == 150.0
    assert expenses.expense_summary(missing, store=store)["month"] == 150.0
    removed = expenses.delete_expense(missing, 0, store=store)
    assert removed["note"] == "chai"
    assert expenses.total(expenses.expenses_on(missing, day, store=store)) == 50.0
    store.close()


def test_expenses_json_fallback_before_migration(tmp_path) -> None:
    store = _store(tmp_path)
    path = str(tmp_path / "expenses.json")
    expenses.add_expense(path, 75.0, "chai")  # JSON only, store empty
    # Store is empty for this domain: the JSON file still answers.
    assert expenses.total(
        expenses.expenses_on(path, datetime.date.today(), store=store)
    ) == 75.0
    store.close()


def test_expenses_json_unchanged_without_store(tmp_path) -> None:
    path = str(tmp_path / "expenses.json")
    expenses.add_expense(path, 10.0, "x")
    assert expenses.total(expenses.expenses_on(path)) == 10.0


# -- deadlines --------------------------------------------------------
def test_deadlines_store_keeps_kind(tmp_path) -> None:
    store = _store(tmp_path)
    assert store.meta_get("schema_version") == "4"
    missing = str(tmp_path / "no-deadlines.json")
    deadlines.add_deadline(missing, "DBMS", datetime.date(2026, 12, 10),
                           store=store)
    deadlines.set_exam(missing, datetime.date(2026, 12, 20), store=store)
    listed = deadlines.list_deadlines(missing, store=store)
    assert [d["subject"] for d in listed] == ["DBMS", "exam"]
    assert [d["kind"] for d in listed] == ["assignment", "exam"]
    countdown = deadlines.exam_countdown(
        missing, today=datetime.date(2026, 12, 1), store=store)
    assert countdown["days_left"] == 19
    upcoming = deadlines.upcoming_deadlines(
        missing, days=14, today=datetime.date(2026, 12, 1), store=store)
    assert [d["subject"] for d in upcoming] == ["DBMS"]
    store.close()


def test_deadlines_schema_v1_upgrades(tmp_path) -> None:
    # A v1 database (no kind column) gains it on open, keeping rows.
    import sqlite3

    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute(
        "CREATE TABLE deadlines (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " title TEXT NOT NULL, due TEXT NOT NULL,"
        " created_at TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0)")
    conn.execute(
        "INSERT INTO deadlines(title, due, created_at) "
        "VALUES ('DBMS', '2026-12-10', '2026-11-30 10:00:00')")
    conn.commit()
    conn.close()
    store = PeterStore(path)
    assert store.meta_get("schema_version") == "4"
    rows = store.conn.execute("SELECT title, kind FROM deadlines").fetchall()
    assert rows[0]["title"] == "DBMS"
    assert rows[0]["kind"] == "assignment"
    store.close()


# -- contacts ---------------------------------------------------------
def test_contacts_store_and_json(tmp_path) -> None:
    store = _store(tmp_path)
    assert contacts.add_contact(store, "Mom", "9876543210") is True
    assert contacts.add_contact(store, "", "1") is False
    missing = str(tmp_path / "no-contacts.json")
    loaded = contacts.load_contacts(missing, store=store)
    assert loaded == [{"name": "Mom", "number": "9876543210"}]
    found = contacts.find_contact("mom", loaded)
    assert found["number"] == "9876543210"
    store.close()


# -- habits -----------------------------------------------------------
def test_habits_store_parity(tmp_path) -> None:
    store = _store(tmp_path)
    missing = str(tmp_path / "no-habits.json")
    assert habits.add_habit(missing, "exercise", store=store) is True
    assert habits.add_habit(missing, "exercise", store=store) is False
    day = datetime.date(2026, 11, 30)
    assert habits.mark_done(missing, "exercise", day, store=store) == 1
    assert habits.streak(missing, "exercise", day, store=store) == 1
    assert habits.done_on(missing, day, store=store) == ["exercise"]
    assert habits.streaks_all(missing, day, store=store) == {"exercise": 1}
    assert habits.list_habits(missing, store=store) == ["exercise"]
    store.close()


def test_habits_json_fallback_before_migration(tmp_path) -> None:
    store = _store(tmp_path)
    path = str(tmp_path / "habits.json")
    assert habits.add_habit(path, "reading") is True
    assert habits.list_habits(path, store=store) == ["reading"]
    store.close()


# -- diary ------------------------------------------------------------
def test_diary_from_store(tmp_path) -> None:
    store = _store(tmp_path)
    root = str(tmp_path)
    day = datetime.date(2026, 11, 30)
    expenses.add_expense(str(tmp_path / "no-expenses.json"), 100.0, "chai",
                         datetime.datetime(2026, 11, 30, 9, 0), store=store)
    habits.add_habit(str(tmp_path / "no-habits.json"), "exercise", store=store)
    habits.mark_done(str(tmp_path / "no-habits.json"), "exercise", day,
                     store=store)
    deadlines.add_deadline(str(tmp_path / "no-deadlines.json"), "DBMS",
                           datetime.date(2026, 12, 2), store=store)
    result = diary.build_diary(root, today=day, store=store)
    assert result["expenses_today"] == 100.0
    assert result["expense_count"] == 1
    assert result["habits_done"] == ["exercise"]
    assert result["habits_total"] == 1
    assert [d["subject"] for d in result["deadlines_soon"]] == ["DBMS"]
    store.close()


def test_diary_json_path_unchanged(tmp_path) -> None:
    root = str(tmp_path)
    result = diary.build_diary(root, today=datetime.date(2026, 11, 30))
    assert result["expenses_today"] == 0.0
    assert result["habits_total"] == 0


# -- JSON mirror (store writes must keep the JSON file live) ------------
# The JSON files are what the user reads and what sync exports; a
# store write that skipped them left sync exporting stale data
# (expenses.json was never created, so three tests read a missing
# file). The store stays authoritative for reads; the file is a mirror.
def test_expenses_store_write_mirrors_json(tmp_path) -> None:
    store = _store(tmp_path)
    path = str(tmp_path / "expenses.json")
    expenses.add_expense(path, 100.0, "chai",
                         datetime.datetime(2026, 11, 30, 9, 0), store=store)
    entries = json.loads((tmp_path / "expenses.json").read_text())
    assert len(entries) == 1 and entries[0]["note"] == "chai"
    assert entries[0]["amount"] == 100.0
    removed = expenses.delete_expense(path, 0, store=store)
    assert removed["note"] == "chai"
    assert json.loads((tmp_path / "expenses.json").read_text()) == []
    store.close()


def test_deadlines_store_write_mirrors_json(tmp_path) -> None:
    store = _store(tmp_path)
    path = str(tmp_path / "deadlines.json")
    deadlines.add_deadline(path, "DBMS", datetime.date(2026, 12, 2),
                           store=store)
    deadlines.set_exam(path, datetime.date(2026, 12, 15), store=store)
    entries = json.loads((tmp_path / "deadlines.json").read_text())
    assert [e["subject"] for e in entries] == ["DBMS", "exam"]
    assert entries[1]["kind"] == "exam"
    store.close()


def test_habits_store_write_mirrors_json(tmp_path) -> None:
    store = _store(tmp_path)
    path = str(tmp_path / "habits.json")
    day = datetime.date(2026, 11, 30)
    habits.add_habit(path, "exercise", store=store)
    habits.mark_done(path, "exercise", day, store=store)
    data = json.loads((tmp_path / "habits.json").read_text())
    assert data["habits"]["exercise"]["done"] == ["2026-11-30"]
    store.close()
