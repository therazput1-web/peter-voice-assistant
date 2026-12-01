"""Tests for peter.db — the single SQLite store (F1.8)."""

import json

from peter.store import PeterStore, migrate_from_json


def test_store_creates_schema_and_wal(tmp_path) -> None:
    store = PeterStore(str(tmp_path / "peter.db"))
    # Schema v2 (Phase 2, A2.11): added the deadlines.kind column.
    assert store.meta_get("schema_version") == "4"
    tables = {r[0] for r in store.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for expected in ("memories", "expenses", "deadlines", "habits",
                     "alarms", "schedules", "contacts", "audit_log",
                     "idempotency_keys", "jobs", "legacy_files"):
        assert expected in tables
    assert store.conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    store.close()


def test_migration_preserves_raw_and_imports_typed(tmp_path) -> None:
    src = tmp_path / "legacy"
    src.mkdir()
    (src / "expenses.json").write_text(json.dumps(
        [{"amount": 100, "note": "chai", "date": "2026-11-30"},
         {"amount": 50, "note": "bus", "date": "2026-11-30"}]))
    (src / "memory.json").write_text(json.dumps(
        {"my colour": "red", "my city": "Delhi"}))
    (src / "history.json").write_text(json.dumps(
        [{"time": "2026-11-29 19:10", "command": "what is the time"}]))
    (src / "weird.json").write_text("{}")  # not a legacy file: ignored
    store = PeterStore(str(tmp_path / "peter.db"))
    result = migrate_from_json(store, str(src))
    assert result["imported"]["expenses.json"] == 2
    assert result["imported"]["memory.json"] == 2
    assert result["imported"]["history.json"] == 0  # raw preserved, no typed rows
    assert "weird.json" not in result["preserved"]
    raw = store.conn.execute(
        "SELECT raw_json FROM legacy_files WHERE filename = 'history.json'"
    ).fetchone()[0]
    assert "what is the time" in raw
    assert len(store.conn.execute("SELECT * FROM expenses").fetchall()) == 2
    assert len(store.list_memories(category="taught")) == 2
    # Re-running is a no-op (no duplicates).
    migrate_from_json(store, str(src))
    assert len(store.conn.execute("SELECT * FROM expenses").fetchall()) == 2
    assert len(store.list_memories(category="taught")) == 2
    store.close()


def test_migration_skips_missing_files(tmp_path) -> None:
    store = PeterStore(str(tmp_path / "peter.db"))
    result = migrate_from_json(store, str(tmp_path / "empty"))
    assert result["imported"] == {}
    assert result["preserved"] == []
    store.close()


def test_audit_and_idempotency(tmp_path) -> None:
    store = PeterStore(str(tmp_path / "peter.db"))
    entry_id = store.audit("expense.add", target="chai", detail="100")
    assert entry_id == 1
    assert store.audit_list()[0]["action"] == "expense.add"
    assert store.claim_idempotency_key("expense", "abc-1") is True
    assert store.claim_idempotency_key("expense", "abc-1") is False
    assert store.idempotency_seen("expense", "abc-1") is True
    assert store.idempotency_seen("expense", "other") is False
    store.close()


def test_memory_supersede(tmp_path) -> None:
    store = PeterStore(str(tmp_path / "peter.db"))
    old = store.add_memory("my colour is red", category="preference")
    new = store.add_memory("my colour is blue", category="preference")
    store.supersede_memory(old, new)
    texts = [m["text"] for m in store.list_memories(category="preference")]
    assert texts == ["my colour is blue"]
    store.close()


def test_durable_jobs(tmp_path) -> None:
    store = PeterStore(str(tmp_path / "peter.db"))
    job = store.add_job("reminder", "2026-11-30 09:00",
                        {"text": "call mom"})
    assert store.due_jobs("2026-11-30 09:00")
    assert not store.due_jobs("2026-11-30 08:00")
    store.mark_job(job, "done")
    assert not store.due_jobs("2026-11-30 09:00")
    store.close()
