"""Phase 8 tests: backup + recovery (3F.42).

Backups are encrypted by default (PETER 6.0 Phase 2, G7), so
every backup mints/uses the device key — all tests isolate via
the ``profile`` fixture (``$PETER_PROFILE_DIR`` at a temp dir),
never the real ``~/.peter``.
"""

import pytest

from peter.backup import (create_backup, list_backups, restore_backup,
                          verify_backup)
from peter.store import PeterStore


@pytest.fixture()
def profile(tmp_path, monkeypatch):
    """A scratch profile directory, wired in as $PETER_PROFILE_DIR."""
    directory = tmp_path / "profile"
    directory.mkdir()
    monkeypatch.setenv("PETER_PROFILE_DIR", str(directory))
    return directory


def _store(tmp_path, name="peter.db"):
    store = PeterStore(str(tmp_path / name))
    store.add_memory("Alex likes morning runs", category="preferences")
    store.close()
    return str(tmp_path / name)


def test_backup_create_verify_restore_round_trip(tmp_path, profile) -> None:
    db_path = _store(tmp_path)
    (profile / "config.json").write_text('{"user_name": "Alex"}')
    result = create_backup(db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile))
    assert result["path"].startswith(str(tmp_path / "backups"))
    assert "peter.db" in result["files"]
    assert "config.json" in result["files"]
    check = verify_backup(result["path"])
    assert check["ok"] is True
    # Restore into a fresh location and confirm the data survived.
    restored_db = str(tmp_path / "restored.db")
    out = restore_backup(result["path"], restored_db,
                         profile_dir=str(tmp_path / "profile2"))
    assert "peter.db" in out["restored"]
    assert "config.json" in out["restored"]
    store = PeterStore(restored_db)
    memories = store.list_memories()
    assert len(memories) == 1
    assert memories[0]["text"] == "Alex likes morning runs"
    assert store.meta_get("schema_version") == "4"
    store.close()
    assert (tmp_path / "profile2" / "config.json").read_text() == \
        '{"user_name": "Alex"}'


def test_backup_requires_existing_database(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        create_backup(str(tmp_path / "nope.db"), str(tmp_path / "b"))


def test_verify_detects_tampering(tmp_path, profile) -> None:
    db_path = _store(tmp_path)
    result = create_backup(db_path, str(tmp_path / "backups"))
    assert verify_backup(result["path"])["ok"] is True
    with open(result["path"] + "/peter.db", "ab") as handle:
        handle.write(b"tampered")
    check = verify_backup(result["path"])
    assert check["ok"] is False
    assert any("hash mismatch" in p for p in check["problems"])


def test_restore_refuses_unverified_backup(tmp_path, profile) -> None:
    db_path = _store(tmp_path)
    result = create_backup(db_path, str(tmp_path / "backups"))
    with open(result["path"] + "/peter.db", "ab") as handle:
        handle.write(b"tampered")
    with pytest.raises(ValueError, match="verification failed"):
        restore_backup(result["path"], str(tmp_path / "restored.db"))


def test_list_backups_newest_first(tmp_path, profile) -> None:
    db_path = _store(tmp_path)
    dest = str(tmp_path / "backups")
    first = create_backup(db_path, dest)
    second = create_backup(db_path, dest)
    rows = list_backups(dest)
    assert [row["path"] for row in rows] == [second["path"], first["path"]]
    assert all(row["ok"] for row in rows)
    assert list_backups(str(tmp_path / "no-such-dir")) == []
