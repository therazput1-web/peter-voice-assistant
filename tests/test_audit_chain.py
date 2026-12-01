"""Tamper-evident audit log (item 49, P2).

``peter/store.py`` chains every audit row to the previous one with
SHA-256 (``prev_hash`` / ``chain_hash``). These tests prove:

- appending rows extends a chain that verifies;
- tampering with a row's content, or deleting a middle row, is
  detected by :func:`verify_audit_chain`;
- rows written before the chain existed ("legacy rows") are counted
  honestly and left untouched — the chain starts at a documented
  genesis anchor after them, and old rows are never claimed to
  have been chained;
- marking a row undone (the legitimate ``audit.py`` undo) does not
  break the chain, because ``undone`` is not part of the hash.
"""

from peter.store import AUDIT_GENESIS_HASH, PeterStore, verify_audit_chain


def _store(tmp_path):
    return PeterStore(str(tmp_path / "peter.db"))


def test_chain_verifies_after_appends(tmp_path) -> None:
    store = _store(tmp_path)
    store.audit("expense.add", target="chai", detail="100")
    store.audit("tool_call.execute", target="add_expense", detail="ok")
    store.audit("reminder.add", target="call bank", detail="")
    report = verify_audit_chain(store)
    assert report == {
        "ok": True,
        "rows_checked": 3,
        "legacy_rows": 0,
        "genesis_used": True,
        "broken": [],
    }
    rows = store.audit_list(limit=10)
    assert rows[0]["prev_hash"] == rows[1]["chain_hash"]
    assert rows[2]["prev_hash"] == AUDIT_GENESIS_HASH
    store.close()


def test_chain_detects_tampered_content(tmp_path) -> None:
    store = _store(tmp_path)
    store.audit("expense.add", target="chai", detail="100")
    store.audit("expense.add", target="bus", detail="50")
    store.audit("expense.add", target="metro", detail="40")
    # Attacker edits the middle row's detail in place.
    store.conn.execute("UPDATE audit_log SET detail = '9999' WHERE target = 'bus'")
    store.conn.commit()
    report = verify_audit_chain(store)
    assert report["ok"] is False
    assert report["rows_checked"] == 3
    broken_ids = {b["id"] for b in report["broken"]}
    assert broken_ids == {2}
    assert report["broken"][0]["reason"] == "hash mismatch"
    store.close()


def test_chain_detects_deleted_middle_row(tmp_path) -> None:
    store = _store(tmp_path)
    store.audit("expense.add", target="chai", detail="100")
    store.audit("expense.add", target="bus", detail="50")
    store.audit("expense.add", target="metro", detail="40")
    store.conn.execute("DELETE FROM audit_log WHERE target = 'bus'")
    store.conn.commit()
    report = verify_audit_chain(store)
    assert report["ok"] is False
    assert any(b["id"] == 3 and b["reason"] == "broken link" for b in report["broken"])
    store.close()


def test_chain_detects_rewritten_link(tmp_path) -> None:
    store = _store(tmp_path)
    store.audit("expense.add", target="chai", detail="100")
    store.audit("expense.add", target="bus", detail="50")
    # Attacker rewrites the second row's prev_hash to hide a gap.
    store.conn.execute("UPDATE audit_log SET prev_hash = 'deadbeef' WHERE id = 2")
    store.conn.commit()
    report = verify_audit_chain(store)
    assert report["ok"] is False
    assert any(b["id"] == 2 for b in report["broken"])
    store.close()


def test_legacy_rows_are_counted_not_rewritten(tmp_path) -> None:
    store = _store(tmp_path)
    # Simulate rows written before the chain existed (item 49
    # shipped): plain inserts with empty chain links.
    for target in ("old-chai", "old-bus"):
        store.conn.execute(
            "INSERT INTO audit_log(ts, actor, action, target, detail) "
            "VALUES ('2026-11-30 09:00:00', 'user', 'expense.add', "
            "?, '100')",
            (target,),
        )
    store.conn.commit()
    store.audit("expense.add", target="new-chai", detail="100")
    store.audit("expense.add", target="new-bus", detail="50")
    report = verify_audit_chain(store)
    assert report["ok"] is True
    assert report["legacy_rows"] == 2
    assert report["rows_checked"] == 2
    assert report["genesis_used"] is True
    # The legacy rows were NOT back-filled or re-dated.
    legacy = store.conn.execute(
        "SELECT chain_hash FROM audit_log WHERE target LIKE 'old-%'"
    ).fetchall()
    assert all(row["chain_hash"] == "" for row in legacy)
    store.close()


def test_empty_log_verifies(tmp_path) -> None:
    store = _store(tmp_path)
    report = verify_audit_chain(store)
    assert report == {
        "ok": True,
        "rows_checked": 0,
        "legacy_rows": 0,
        "genesis_used": False,
        "broken": [],
    }
    store.close()


def test_undo_flag_does_not_break_chain(tmp_path) -> None:
    store = _store(tmp_path)
    store.audit("tool_call.execute", target="add_expense", detail="ok")
    store.audit("expense.add", target="chai", detail="100")
    # The legitimate undo path (audit.py) flips undone to 1.
    store.conn.execute("UPDATE audit_log SET undone = 1 WHERE target = 'add_expense'")
    store.conn.commit()
    report = verify_audit_chain(store)
    assert report["ok"] is True
    assert report["rows_checked"] == 2
    store.close()


def test_chain_columns_exist_on_old_database(tmp_path) -> None:
    # A database created with the old schema (no chain columns)
    # gains them when opened — the migration in _migrate_schema.
    import sqlite3

    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " ts TEXT NOT NULL, actor TEXT NOT NULL DEFAULT 'user',"
        " action TEXT NOT NULL, target TEXT NOT NULL DEFAULT '',"
        " detail TEXT NOT NULL DEFAULT '',"
        " undone INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute(
        "INSERT INTO audit_log(ts, actor, action, target, detail)"
        " VALUES ('2026-11-30 09:00:00', 'user', 'expense.add',"
        " 'old-chai', '100')"
    )
    conn.commit()
    conn.close()
    store = PeterStore(path)
    columns = {row[1] for row in store.conn.execute("PRAGMA table_info(audit_log)")}
    assert "prev_hash" in columns and "chain_hash" in columns
    store.audit("expense.add", target="new-chai", detail="100")
    report = verify_audit_chain(store)
    assert report["ok"] is True
    assert report["legacy_rows"] == 1
    assert report["rows_checked"] == 1
    store.close()
