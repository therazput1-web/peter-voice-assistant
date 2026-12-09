"""PETER 6.0 Phase 2, G1: live-database encryption at rest (ADR 0014).

Covers: the sealed live store (file-level envelope with the
device key — SQLCipher is not installed in this VM, so there is
no page-level encryption, and the envelope is HMAC-SHA256
keystream XOR + HMAC tag, NOT AES, never described as such);
migration of a plaintext ``peter.db`` (backup first, rollback
on failure, data survives); the DB file is unreadable without
the key; wipe still works (deletes the sealed store + working
file + key, pre-wipe backup restores); key-loss behaviour (a
store whose key file is gone cannot be opened — nothing is
minted, startup reports ``key_missing``); crash recovery from
the leftover working file; key rotation re-seals the store;
encrypted backups are the default (G7); the device key is never
in a backup; the registry still holds exactly 79 tools and the
function-calling table still holds 34. All data is fictional.
"""

import importlib
import json
import os
import pkgutil
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path
from unittest import mock

import pytest

from peter.backup import create_backup, restore_backup, verify_backup
from peter.function_calling import TOOLS as FC_TOOLS
from peter.reliability import check_store_on_startup
from peter.routine import wipe_data
from peter.store import (
    DEVICE_KEY_FILENAME,
    PeterStore,
    check_db_integrity,
    get_or_create_device_key,
    is_sealed_live_db,
    migrate_live_db_to_encrypted,
    read_live_db_bytes,
    request_key_rotation,
    rotate_device_key,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

MARKER = "g1 fictional favourite colour is teal"


@pytest.fixture()
def profile(tmp_path, monkeypatch):
    """A scratch profile directory, wired in as $PETER_PROFILE_DIR."""
    directory = tmp_path / "profile"
    directory.mkdir()
    monkeypatch.setenv("PETER_PROFILE_DIR", str(directory))
    return directory


@pytest.fixture()
def seeded_store(tmp_path, profile):
    """A closed, sealed store with one known memory. Yields
    (db_path, key_path)."""
    db_path = str(tmp_path / "peter.db")
    store = PeterStore(db_path)
    store.add_memory(MARKER, category="preference")
    store.checkpoint("TRUNCATE")
    store.close()
    return db_path, str(profile / DEVICE_KEY_FILENAME)


def _plaintext_copy(db_path: str, dest: str) -> str:
    """A genuine pre-G1 plaintext database: the sealed store's
    decrypted bytes, written out as plain SQLite."""
    with open(dest, "wb") as handle:
        handle.write(read_live_db_bytes(db_path))
    assert Path(dest).read_bytes()[:6] == b"SQLite"
    return dest


def test_sealed_store_round_trip(tmp_path, profile) -> None:
    db_path = str(tmp_path / "peter.db")
    store = PeterStore(db_path)
    store.add_memory(MARKER, category="preference")
    # The working file is plaintext while open, mode 0600.
    assert os.path.exists(store.live_db_path)
    assert oct(os.stat(store.live_db_path).st_mode & 0o777) == "0o600"
    assert store.live_db_path == db_path + ".live"
    store.close()
    # After a clean close the working file is gone and only the
    # sealed store remains — mode 0600, a JSON envelope, no
    # plaintext anywhere in it.
    assert not os.path.exists(store.live_db_path)
    assert not os.path.exists(store.live_db_path + "-wal")
    raw = Path(db_path).read_bytes()
    assert raw[:6] != b"SQLite"
    assert MARKER.encode() not in raw
    envelope = json.loads(raw)
    assert envelope["format"] == "peter-db-encrypted-v1"
    assert envelope["key_source"] == "device"
    assert envelope["key_generation"] == 1
    assert envelope["kdf"] == "pbkdf2-hmac-sha256"
    # The mechanism is never DESCRIBED as AES: the structured
    # fields name PBKDF2, never AES. (The base64 ciphertext is
    # random bytes and can contain the substring "aes" by chance,
    # so the check is on the fields, not the whole blob.)
    assert "aes" not in (
        envelope["format"] + envelope["kdf"]
        + envelope["key_source"]).lower()
    assert oct(os.stat(db_path).st_mode & 0o777) == "0o600"
    assert is_sealed_live_db(db_path) is True
    assert check_db_integrity(db_path)["ok"] is True
    # Reopen: the rows are all there.
    reopened = PeterStore(db_path)
    try:
        assert reopened.recovered_from_live is False
        memories = reopened.list_memories()
        assert len(memories) == 1
        assert memories[0]["text"] == MARKER
        assert reopened.integrity_check()["ok"] is True
    finally:
        reopened.close()


def test_migrate_plaintext_db_preserves_data(tmp_path, profile,
                                            seeded_store) -> None:
    db_path, _ = seeded_store
    plain_path = _plaintext_copy(db_path, str(tmp_path / "plain.db"))
    result = migrate_live_db_to_encrypted(plain_path)
    assert result["migrated"] is True
    assert result["already_encrypted"] is False
    assert result["key_generation"] == 1
    assert result["backup_removed"] is True
    # No plaintext copy of the data is left behind.
    assert not list(tmp_path.glob("*.plaintext-backup-*"))
    assert is_sealed_live_db(plain_path) is True
    blob = b"".join(p.read_bytes() for p in tmp_path.iterdir()
                    if p.is_file() and p.name != DEVICE_KEY_FILENAME)
    assert MARKER.encode() not in blob
    # Migrating again is a no-op.
    again = migrate_live_db_to_encrypted(plain_path)
    assert again["migrated"] is False
    assert again["already_encrypted"] is True
    store = PeterStore(plain_path)
    try:
        memories = store.list_memories()
        assert len(memories) == 1
        assert memories[0]["text"] == MARKER
        assert store.meta_get("schema_version") == "4"
    finally:
        store.close()


def test_open_migrates_plaintext_db_automatically(
        tmp_path, profile, seeded_store) -> None:
    db_path, _ = seeded_store
    plain_path = _plaintext_copy(db_path, str(tmp_path / "plain.db"))
    store = PeterStore(plain_path)  # first open migrates it
    try:
        assert is_sealed_live_db(plain_path) is True
        assert len(store.list_memories()) == 1
    finally:
        store.close()


def test_migrate_corrupt_db_refused_and_untouched(
        tmp_path, profile, seeded_store) -> None:
    db_path, _ = seeded_store
    plain_path = _plaintext_copy(db_path, str(tmp_path / "plain.db"))
    with open(plain_path, "r+b") as handle:
        handle.write(b"NOT-A-SQLITE-FILE!")
    with pytest.raises(sqlite3.DatabaseError,
                       match="cannot open corrupt database"):
        PeterStore(plain_path)
    # Left exactly as it was: the corrupted bytes are untouched,
    # never sealed, no rollback copy left behind.
    assert Path(plain_path).read_bytes()[:18] == b"NOT-A-SQLITE-FILE!"
    with pytest.raises(ValueError, match="unrecognized database file"):
        is_sealed_live_db(plain_path)
    assert not list(tmp_path.glob("*.plaintext-backup-*"))


def test_migrate_rollback_when_seal_fails(
        tmp_path, profile, seeded_store) -> None:
    db_path, _ = seeded_store
    plain_path = _plaintext_copy(db_path, str(tmp_path / "plain.db"))
    with (mock.patch("peter.store.encrypt_bytes_envelope",
                      side_effect=OSError("simulated seal failure")),
          pytest.raises(OSError, match="simulated seal failure")):
        PeterStore(plain_path)
    # Rollback: the plaintext file is intact and the backup copy
    # was removed (the rollback itself succeeded).
    assert Path(plain_path).read_bytes()[:6] == b"SQLite"
    assert not list(tmp_path.glob("*.plaintext-backup-*"))
    # And the store still migrates fine afterwards.
    store = PeterStore(plain_path)
    try:
        assert len(store.list_memories()) == 1
    finally:
        store.close()


def test_db_unreadable_without_the_key(tmp_path, profile,
                                       seeded_store) -> None:
    db_path, _ = seeded_store
    # Raw SQLite cannot open the sealed file at all.
    with pytest.raises(sqlite3.DatabaseError):
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            conn.execute("SELECT COUNT(*) FROM memories").fetchone()
        finally:
            conn.close()
    # Under a DIFFERENT key the envelope fails integrity.
    other = tmp_path / "other-profile"
    other.mkdir()
    get_or_create_device_key(str(other))
    copy = str(tmp_path / "copy.db")
    Path(copy).write_bytes(Path(db_path).read_bytes())
    with pytest.raises(ValueError, match="integrity check failed"):
        PeterStore(copy, key_directory=str(other))
    check = check_db_integrity(copy, key_directory=str(other))
    assert check["ok"] is False
    assert check["errors"]
    assert any("integrity check failed" in e for e in check["errors"])
    # ...while the right key still opens it.
    assert check_db_integrity(copy)["ok"] is True


def test_key_loss_store_cannot_open(tmp_path, profile,
                                    seeded_store) -> None:
    db_path, key_path = seeded_store
    saved_key = Path(key_path).read_bytes()
    os.remove(key_path)
    # Opening raises instead of minting a fresh key — and nothing
    # is minted by the failed open either.
    with pytest.raises(ValueError, match="device key is missing"):
        PeterStore(db_path)
    assert not os.path.exists(key_path)
    check = check_db_integrity(db_path)
    assert check["ok"] is False
    assert any("device key is missing" in e for e in check["errors"])
    # The startup check reports key_missing and does NOT
    # quarantine or rebuild the sealed file: it stays put, so
    # restoring the key later recovers everything.
    result = check_store_on_startup(db_path)
    assert result["status"] == "key_missing", result
    assert result["recovery"] is None
    assert os.path.exists(db_path)
    assert not list(tmp_path.glob("*.corrupt-*"))
    # Restoring the key file recovers the store, proving the
    # sealed file was left untouched.
    Path(key_path).write_bytes(saved_key)
    os.chmod(key_path, 0o600)
    store = PeterStore(db_path)
    try:
        assert len(store.list_memories()) == 1
    finally:
        store.close()


def test_wipe_deletes_sealed_store_and_key(tmp_path, profile) -> None:
    db_path = str(profile / "peter.db")
    store = PeterStore(db_path)
    store.add_memory(MARKER, category="preference")
    store.close()
    assert is_sealed_live_db(db_path) is True
    backup_root = str(tmp_path / "backups")
    deleted = wipe_data(str(tmp_path), profile_dir=str(profile),
                        backup_root=backup_root)
    assert DEVICE_KEY_FILENAME in deleted
    assert "peter.db" in deleted
    assert not os.path.exists(db_path)
    assert not os.path.exists(db_path + ".live")
    assert not (profile / DEVICE_KEY_FILENAME).exists()
    # The pre-wipe backup is plaintext (the deliberate wipe
    # exception) and restores the data without the key.
    from peter.backup import list_backups

    rows = list_backups(backup_root)
    assert len(rows) == 1
    assert rows[0]["encrypted"] is False
    assert rows[0]["ok"] is True
    restored_db = str(tmp_path / "restored.db")
    out = restore_backup(rows[0]["path"], restored_db)
    assert "peter.db" in out["restored"]
    assert Path(restored_db).read_bytes()[:6] == b"SQLite"
    fresh = PeterStore(restored_db)
    try:
        assert len(fresh.list_memories()) == 1
        assert fresh.list_memories()[0]["text"] == MARKER
    finally:
        fresh.close()


def test_crash_recovery_from_live_file(tmp_path, profile) -> None:
    """A writer killed mid-flight loses nothing committed.

    The child writes one committed memory and then dies with
    ``os._exit`` — no close, no checkpoint, so no sealed copy
    exists yet and the WAL still holds uncheckpointed frames.
    Reopening must recover from the leftover working file.
    """
    path = tmp_path / "peter.db"
    marker = "crash-recovery-" + uuid.uuid4().hex
    child = tmp_path / "crash_writer.py"
    child.write_text(
        "import os, sys\n"
        "sys.path.insert(0, r'" + str(REPO_ROOT) + "')\n"
        "from peter.store import PeterStore\n"
        f"store = PeterStore(r'{path}')\n"
        f"store.add_memory({marker!r}, category='probe')\n"
        "os._exit(0)\n",
        encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(child)],
        capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    assert not os.path.exists(path), "no sealed copy before first close"
    assert os.path.exists(str(path) + ".live-wal")

    store = PeterStore(str(path))
    try:
        assert store.recovered_from_live is True
        texts = [row["text"] for row in store.list_memories(
            category="probe", limit=10)]
        assert marker in texts
        assert store.integrity_check()["ok"] is True
    finally:
        store.close()
    # The close sealed it; a normal reopen reads the sealed copy.
    again = PeterStore(str(path))
    try:
        assert again.recovered_from_live is False
        assert marker in [row["text"] for row in again.list_memories(
            category="probe", limit=10)]
    finally:
        again.close()


def test_rotation_reseals_live_store(tmp_path, profile,
                                     seeded_store) -> None:
    db_path, _ = seeded_store
    assert json.loads(Path(db_path).read_text(
        encoding="utf-8"))["key_generation"] == 1
    issued = request_key_rotation(str(profile))
    rotated = rotate_device_key(str(profile), nonce=issued["nonce"])
    assert rotated["new_generation"] == 2
    # The sealed file is generation 1: it still opens, via the
    # preserved previous key.
    store = PeterStore(db_path)
    try:
        assert len(store.list_memories()) == 1
        store.checkpoint("TRUNCATE")  # re-seals with the new key
    finally:
        store.close()
    assert json.loads(Path(db_path).read_text(
        encoding="utf-8"))["key_generation"] == 2
    reopened = PeterStore(db_path)
    try:
        assert len(reopened.list_memories()) == 1
    finally:
        reopened.close()


def test_encrypted_backup_is_the_default_and_key_never_included(
        tmp_path, profile, seeded_store) -> None:
    db_path, _ = seeded_store
    result = create_backup(db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile))
    assert result["encrypted"] is True
    assert result["manifest"]["encrypted"] is True
    assert DEVICE_KEY_FILENAME not in result["files"]
    assert not os.path.exists(
        os.path.join(result["path"], DEVICE_KEY_FILENAME))
    # No plaintext in the backup directory at all.
    blob = b"".join(p.read_bytes() for p in
                    Path(result["path"]).iterdir() if p.is_file())
    assert MARKER.encode() not in blob
    assert verify_backup(result["path"])["ok"] is True
    restored_db = str(tmp_path / "restored.db")
    out = restore_backup(result["path"], restored_db,
                         profile_dir=str(tmp_path / "profile2"))
    assert out["encrypted"] is True
    fresh = PeterStore(restored_db)
    try:
        assert len(fresh.list_memories()) == 1
    finally:
        fresh.close()


def test_closed_store_refuses_reuse(tmp_path, profile) -> None:
    store = PeterStore(str(tmp_path / "peter.db"))
    store.close()
    with pytest.raises(RuntimeError, match="is closed"):
        _ = store.conn
    store.close()  # closing twice is a no-op, never raises


def test_registry_counts_unchanged() -> None:
    """G1 changed no tools: still 79 Agent Tools (78 + the PETER 6.0
    Phase 8 exam_countdown Tool), still 34 function-calling tools
    (verified from the live registries)."""
    import peter.tools as pkg

    for module in pkgutil.iter_modules(pkg.__path__):
        importlib.import_module(f"peter.tools.{module.name}")
    from peter.tools import registry

    assert len(registry.all_tools()) == 79
    assert len(FC_TOOLS) == 34
