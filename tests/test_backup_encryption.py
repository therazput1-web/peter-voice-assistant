"""Encrypted backup tests (PETER 5.0 Phase 6, item 6.3).

Covers: encrypted backups are sealed with the device key (same
envelope construction as memory exports — NOT AES), carry a clear
marker, verify (hashes AND integrity tags) and restore; encrypted
is the DEFAULT (PETER 6.0 Phase 2, G7) with a plaintext opt-out;
a tampered sealed file fails verification even when its manifest
hash is fixed; a backup sealed with one key does not open under
another; rotation keeps old-generation backups restorable and a
second rotation orphans the oldest; passphrase-sealed backups
need their passphrase; a missing key makes an encrypted backup
unverifiable; scheduled backups honour the ``encrypted`` flag;
a wipe deletes the key while its (plaintext) pre-wipe backup
stays restorable. All data is fictional.
"""

import json
import os

import pytest

from peter.backup import (
    create_backup,
    list_backups,
    load_backup_schedule,
    restore_backup,
    run_backup_job,
    schedule_backup_job,
    verify_backup,
)
from peter.store import (
    DEVICE_KEY_FILENAME,
    DEVICE_KEY_OLD_FILENAME,
    PeterStore,
    decrypt_bytes_envelope,
    encrypt_bytes_envelope,
    get_or_create_device_key,
    request_key_rotation,
    rotate_device_key,
)
from peter.routine import wipe_data


@pytest.fixture()
def profile(tmp_path, monkeypatch):
    """A scratch profile directory, wired in as $PETER_PROFILE_DIR."""
    directory = tmp_path / "profile"
    directory.mkdir()
    monkeypatch.setenv("PETER_PROFILE_DIR", str(directory))
    return directory


@pytest.fixture()
def store(tmp_path):
    s = PeterStore(str(tmp_path / "peter.db"))
    s.add_memory("fictional favourite colour is teal",
                 category="preference")
    yield s
    s.close()


def _rotate(profile) -> dict:
    issued = request_key_rotation(str(profile))
    return rotate_device_key(str(profile), nonce=issued["nonce"])


def test_encrypted_backup_create_verify_restore_round_trip(
        tmp_path, profile, store) -> None:
    (profile / "config.json").write_text('{"user_name": "Alex"}')
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile), encrypted=True)
    assert result["encrypted"] is True
    assert result["manifest"]["encrypted"] is True
    assert result["manifest"]["key_source"] == "device"
    assert result["manifest"]["key_generation"] == 1
    # Stored files are sealed envelopes, not plaintext: the memory
    # text is nowhere in the backup directory.
    backup_dir = result["path"]
    for name in result["files"]:
        envelope = json.loads(
            (tmp_path / "backups" / os.path.basename(backup_dir)
             / name).read_text())
        assert envelope["format"] == "peter-backup-encrypted-v1"
        assert envelope["key_source"] == "device"
    blob = "".join(
        (tmp_path / "backups" / os.path.basename(backup_dir)
         / name).read_text() for name in result["files"])
    assert "fictional favourite colour is teal" not in blob
    assert "Alex" not in blob
    assert verify_backup(backup_dir)["ok"] is True

    restored_db = str(tmp_path / "restored.db")
    out = restore_backup(backup_dir, restored_db,
                         profile_dir=str(tmp_path / "profile2"))
    assert out["encrypted"] is True
    assert "peter.db" in out["restored"]
    assert "config.json" in out["restored"]
    fresh = PeterStore(restored_db)
    try:
        memories = fresh.list_memories()
        assert len(memories) == 1
        assert memories[0]["text"] == "fictional favourite colour is teal"
    finally:
        fresh.close()
    assert (tmp_path / "profile2" / "config.json").read_text() == \
        '{"user_name": "Alex"}'
    rows = list_backups(str(tmp_path / "backups"))
    assert len(rows) == 1
    assert rows[0]["encrypted"] is True
    assert rows[0]["ok"] is True


def test_encrypted_is_the_default(tmp_path, profile, store) -> None:
    # PETER 6.0 Phase 2 (G7): backups follow the live store —
    # encrypted unless explicitly opted out.
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile))
    assert result["encrypted"] is True
    assert result["manifest"]["encrypted"] is True
    # The stored database is a sealed envelope, not plaintext SQLite.
    raw = (tmp_path / "backups"
           / os.path.basename(result["path"]) / "peter.db").read_bytes()
    assert raw[:6] != b"SQLite"
    envelope = json.loads(raw)
    assert envelope["format"] == "peter-backup-encrypted-v1"
    assert verify_backup(result["path"])["ok"] is True
    restored_db = str(tmp_path / "restored.db")
    out = restore_backup(result["path"], restored_db)
    assert out["encrypted"] is True
    assert "peter.db" in out["restored"]
    fresh = PeterStore(restored_db)
    try:
        assert len(fresh.list_memories()) == 1
        assert fresh.list_memories()[0]["text"] == \
            "fictional favourite colour is teal"
    finally:
        fresh.close()


def test_plaintext_backup_opt_out_still_works(
        tmp_path, profile, store) -> None:
    # Explicit plaintext: the stored database is a plain SQLite
    # file (the decrypted live-store bytes), restorable without
    # the key — the wipe's safety net depends on this.
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile), encrypted=False)
    assert result["encrypted"] is False
    assert result["manifest"]["encrypted"] is False
    raw = (tmp_path / "backups"
           / os.path.basename(result["path"]) / "peter.db").read_bytes()
    assert raw[:6] == b"SQLite"
    assert verify_backup(result["path"])["ok"] is True
    restored_db = str(tmp_path / "restored.db")
    out = restore_backup(result["path"], restored_db)
    assert out["encrypted"] is False
    assert "peter.db" in out["restored"]
    fresh = PeterStore(restored_db)
    try:
        assert len(fresh.list_memories()) == 1
    finally:
        fresh.close()


def test_key_file_never_in_an_encrypted_backup(
        tmp_path, profile, store) -> None:
    get_or_create_device_key(str(profile))
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile), encrypted=True)
    assert DEVICE_KEY_FILENAME not in result["files"]
    assert not os.path.exists(
        os.path.join(result["path"], DEVICE_KEY_FILENAME))
    assert DEVICE_KEY_OLD_FILENAME not in result["files"]


def test_encrypted_backup_tamper_is_detected_even_with_fixed_hash(
        tmp_path, profile, store) -> None:
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile), encrypted=True)
    backup_dir = result["path"]
    db_file = os.path.join(backup_dir, "peter.db")
    # Re-seal the database bytes with a DIFFERENT key, then fix
    # the manifest hash — the hash check passes, so only the
    # integrity tag can catch this.
    other_dir = tmp_path / "other-profile"
    other_dir.mkdir()
    envelope = json.loads(open(db_file, encoding="utf-8").read())
    plaintext = decrypt_bytes_envelope(
        envelope, directory=str(profile),
        format_marker="peter-backup-encrypted-v1",
        format_error="not an encrypted Peter backup file",
        field_error="corrupt encrypted backup",
        integrity_error="integrity check failed")
    resealed = encrypt_bytes_envelope(
        plaintext, directory=str(other_dir),
        format_marker="peter-backup-encrypted-v1")
    with open(db_file, "w", encoding="utf-8") as handle:
        json.dump(resealed, handle, indent=2)
    import hashlib

    manifest_path = os.path.join(backup_dir, "manifest.json")
    manifest = json.loads(open(manifest_path, encoding="utf-8").read())
    manifest["files"]["peter.db"] = hashlib.sha256(
        open(db_file, "rb").read()).hexdigest()
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
    check = verify_backup(backup_dir, directory=str(profile))
    assert check["ok"] is False
    assert any("integrity check failed" in p for p in check["problems"])
    with pytest.raises(ValueError, match="verification failed"):
        restore_backup(backup_dir, str(tmp_path / "restored.db"),
                       directory=str(profile))


def test_encrypted_backup_does_not_open_under_another_key(
        tmp_path, profile, store) -> None:
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile), encrypted=True)
    other = tmp_path / "other-profile"
    other.mkdir()
    get_or_create_device_key(str(other))
    check = verify_backup(result["path"], directory=str(other))
    assert check["ok"] is False
    assert any("integrity check failed" in p for p in check["problems"])
    restored_db = str(tmp_path / "restored.db")
    with pytest.raises(ValueError, match="verification failed"):
        restore_backup(result["path"], restored_db,
                       profile_dir=str(other), directory=str(other))
    assert not os.path.exists(restored_db)


def test_encrypted_backup_restores_after_rotation(
        tmp_path, profile, store) -> None:
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile), encrypted=True)
    _rotate(profile)
    restored_db = str(tmp_path / "restored.db")
    out = restore_backup(result["path"], restored_db,
                         profile_dir=str(profile))
    assert "peter.db" in out["restored"]
    fresh = PeterStore(restored_db)
    try:
        assert len(fresh.list_memories()) == 1
    finally:
        fresh.close()


def test_encrypted_backup_orphaned_after_second_rotation(
        tmp_path, profile, store) -> None:
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile), encrypted=True)
    _rotate(profile)
    _rotate(profile)
    check = verify_backup(result["path"], directory=str(profile))
    assert check["ok"] is False
    assert any("no longer kept" in p for p in check["problems"])
    with pytest.raises(ValueError, match="verification failed"):
        restore_backup(result["path"], str(tmp_path / "restored.db"),
                       directory=str(profile))


def test_passphrase_encrypted_backup_round_trip(
        tmp_path, profile, store) -> None:
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile), encrypted=True,
                           passphrase="test-passphrase")
    assert result["manifest"]["key_source"] == "passphrase"
    assert "key_generation" not in result["manifest"]
    # Without the passphrase the contents cannot be verified.
    check = verify_backup(result["path"], directory=str(profile))
    assert check["ok"] is False
    assert any("passphrase" in p for p in check["problems"])
    with pytest.raises(ValueError, match="verification failed"):
        restore_backup(result["path"], str(tmp_path / "restored.db"),
                       directory=str(profile))
    # With it, verify + restore work.
    assert verify_backup(result["path"], directory=str(profile),
                         passphrase="test-passphrase")["ok"] is True
    out = restore_backup(result["path"], str(tmp_path / "restored.db"),
                         directory=str(profile),
                         passphrase="test-passphrase")
    assert "peter.db" in out["restored"]


def test_encrypted_backup_unverifiable_when_key_is_missing(
        tmp_path, profile, store) -> None:
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile), encrypted=True)
    os.remove(profile / DEVICE_KEY_FILENAME)
    check = verify_backup(result["path"], directory=str(profile))
    assert check["ok"] is False
    assert any("device key is missing" in p for p in check["problems"])
    with pytest.raises(ValueError, match="verification failed"):
        restore_backup(result["path"], str(tmp_path / "restored.db"),
                       directory=str(profile))


def test_scheduled_backup_encrypted_flag(tmp_path, profile, store) -> None:
    schedule = load_backup_schedule({"backup": {"encrypted": True}})
    assert schedule["encrypted"] is True
    # Encrypted is the default now (PETER 6.0 Phase 2, G7).
    assert load_backup_schedule(None)["encrypted"] is True
    assert load_backup_schedule({"backup": {"encrypted": "yes"}})[
        "encrypted"] is True  # only a real bool changes the default
    assert load_backup_schedule({"backup": {"encrypted": False}})[
        "encrypted"] is False  # explicit opt-out still works
    job = schedule_backup_job(store, interval_hours=24,
                              backup_root=str(tmp_path / "backups"),
                              encrypted=True, now="2026-12-01 12:00:00")
    assert job["encrypted"] is True
    result = run_backup_job(store, backup_root=str(tmp_path / "backups"),
                            encrypted=True)
    assert result["encrypted"] is True
    assert verify_backup(result["path"], directory=str(profile))[
        "ok"] is True


def test_wipe_deletes_key_but_pre_wipe_backup_stays_restorable(
        tmp_path, profile) -> None:
    # The store must live in the profile dir: that is the database
    # the wipe backs up before deleting.
    db_path = str(profile / "peter.db")
    seeded = PeterStore(db_path)
    seeded.add_memory("fictional favourite colour is teal",
                      category="preference")
    # An encrypted export made with the key, plus a rotation so a
    # previous generation exists too.
    export_path = str(tmp_path / "memories.enc.json")
    seeded.export_memories_encrypted(export_path, directory=str(profile))
    _rotate(profile)
    seeded.close()
    backup_root = str(tmp_path / "backups")
    deleted = wipe_data(str(tmp_path), profile_dir=str(profile),
                        backup_root=backup_root)
    assert DEVICE_KEY_FILENAME in deleted
    assert DEVICE_KEY_OLD_FILENAME in deleted
    assert not (profile / DEVICE_KEY_FILENAME).exists()
    assert not (profile / DEVICE_KEY_OLD_FILENAME).exists()
    # The pre-wipe backup is plaintext, so it still verifies and
    # restores after the key is gone.
    rows = list_backups(backup_root)
    assert len(rows) == 1
    assert rows[0]["encrypted"] is False
    assert rows[0]["ok"] is True
    restored_db = str(tmp_path / "restored.db")
    out = restore_backup(rows[0]["path"], restored_db)
    assert "peter.db" in out["restored"]
    fresh = PeterStore(restored_db)
    try:
        assert len(fresh.list_memories()) == 1
    finally:
        fresh.close()
    # ...but the encrypted export made with the wiped key is now
    # unrecoverable: a fresh key is generated and it does not open.
    fresh2 = PeterStore(str(tmp_path / "fresh.db"))
    try:
        with pytest.raises(ValueError, match="integrity check failed"):
            fresh2.import_memories_encrypted(
                export_path, directory=str(profile))
    finally:
        fresh2.close()
