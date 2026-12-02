"""DECISION 1 tests: device encryption key for memory exports.

Covers: the key is generated on first run and stored mode 0600 in
the profile directory; two generations produce different keys; a
device-key export round-trips without a passphrase; the passphrase
path still works as an opt-in (including envelopes written before
``key_source`` existed); a wrong key source fails with a clear
error; a malformed key file is refused and wide permissions are
tightened; no key material appears in the export file, the backup,
or any log output the code emits; the key file is never backed up.
All data is fictional; passphrases here are test-only values.
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import stat

import pytest

from peter.backup import create_backup
from peter.store import (
    DEVICE_KEY_FILENAME,
    PeterStore,
    _derive_export_keys,
    _xor_keystream,
    get_or_create_device_key,
)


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
    yield s
    s.close()


@pytest.fixture()
def seeded(store):
    store.add_memory("fictional favourite colour is teal",
                     category="preference")
    store.add_memory("fictional hometown is Riverdale",
                     category="general")
    return store


def test_key_generated_on_first_run_is_32_bytes_and_0600(profile) -> None:
    key = get_or_create_device_key()
    assert len(key) == 32
    key_file = profile / DEVICE_KEY_FILENAME
    assert key_file.exists()
    assert stat.S_IMODE(os.stat(key_file).st_mode) == 0o600
    # A second load returns the same key, not a fresh one.
    assert get_or_create_device_key() == key


def test_key_uses_explicit_directory_argument(tmp_path) -> None:
    directory = tmp_path / "elsewhere"
    key = get_or_create_device_key(str(directory))
    assert len(key) == 32
    assert (directory / DEVICE_KEY_FILENAME).exists()


def test_two_generations_produce_different_keys(tmp_path) -> None:
    first = get_or_create_device_key(str(tmp_path / "one"))
    second = get_or_create_device_key(str(tmp_path / "two"))
    assert first != second


def test_malformed_key_file_is_refused(profile) -> None:
    (profile / DEVICE_KEY_FILENAME).write_bytes(b"too short")
    with pytest.raises(ValueError, match="not 32 bytes"):
        get_or_create_device_key()


def test_wide_permissions_are_tightened_to_0600(profile) -> None:
    key_file = profile / DEVICE_KEY_FILENAME
    key_file.write_bytes(os.urandom(32))
    os.chmod(key_file, 0o644)
    assert get_or_create_device_key() == key_file.read_bytes()
    assert stat.S_IMODE(os.stat(key_file).st_mode) == 0o600


def test_device_key_export_round_trip(tmp_path, profile, seeded) -> None:
    path = str(tmp_path / "memories.enc.json")
    assert seeded.export_memories_encrypted(path) == 2
    envelope = json.loads((tmp_path / "memories.enc.json").read_text())
    assert envelope["key_source"] == "device"
    assert envelope["format"] == "peter-memories-encrypted-v1"

    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        assert fresh.import_memories_encrypted(path) == 2
        texts = [m["text"] for m in fresh.list_memories(limit=10)]
        assert "fictional favourite colour is teal" in texts
        assert "fictional hometown is Riverdale" in texts
    finally:
        fresh.close()


def test_device_key_export_needs_the_same_key(tmp_path, seeded) -> None:
    """An export made with one device key does not open under
    another: the integrity check fails and nothing is imported."""
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    path = str(tmp_path / "memories.enc.json")
    seeded.export_memories_encrypted(path, directory=str(first_dir))
    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        with pytest.raises(ValueError, match="wrong passphrase or corrupted"):
            fresh.import_memories_encrypted(path, directory=str(second_dir))
        assert fresh.list_memories(limit=10) == []
    finally:
        fresh.close()


def test_passphrase_opt_in_still_works(tmp_path, profile, seeded) -> None:
    path = str(tmp_path / "memories.enc.json")
    assert seeded.export_memories_encrypted(path, "test-passphrase") == 2
    envelope = json.loads((tmp_path / "memories.enc.json").read_text())
    assert envelope["key_source"] == "passphrase"

    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        assert fresh.import_memories_encrypted(path, "test-passphrase") == 2
    finally:
        fresh.close()


def test_wrong_key_source_fails_with_a_clear_error(
        tmp_path, profile, seeded) -> None:
    device_path = str(tmp_path / "device.enc.json")
    seeded.export_memories_encrypted(device_path)
    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        with pytest.raises(ValueError, match="made with the device key"):
            fresh.import_memories_encrypted(device_path, "test-passphrase")
    finally:
        fresh.close()

    phrase_path = str(tmp_path / "phrase.enc.json")
    seeded.export_memories_encrypted(phrase_path, "test-passphrase")
    fresh2 = PeterStore(str(tmp_path / "fresh2.db"))
    try:
        with pytest.raises(ValueError, match="import passphrase is required"):
            fresh2.import_memories_encrypted(phrase_path)
    finally:
        fresh2.close()


def test_legacy_envelope_without_key_source_imports_as_passphrase(
        tmp_path, seeded) -> None:
    """Envelopes written before ``key_source`` existed still import
    with their passphrase (built by hand, as the old code did)."""
    rows = seeded.list_memories(limit=10000)
    plaintext = json.dumps(rows, ensure_ascii=False).encode("utf-8")
    salt = os.urandom(16)
    enc_key, mac_key = _derive_export_keys("legacy-passphrase", salt)
    ciphertext = _xor_keystream(enc_key, salt, plaintext)
    tag = hmac.new(mac_key, salt + ciphertext, hashlib.sha256).digest()
    envelope = {
        "format": "peter-memories-encrypted-v1",
        "kdf": "pbkdf2-hmac-sha256",
        "iterations": 200_000,
        "salt": base64.b64encode(salt).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "mac": base64.b64encode(tag).decode("ascii"),
    }
    path = tmp_path / "legacy.enc.json"
    path.write_text(json.dumps(envelope))
    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        assert fresh.import_memories_encrypted(str(path), "legacy-passphrase") == 2
    finally:
        fresh.close()


def test_empty_passphrase_still_refused(tmp_path, profile, seeded) -> None:
    path = str(tmp_path / "memories.enc.json")
    with pytest.raises(ValueError, match="passphrase is required"):
        seeded.export_memories_encrypted(path, "")
    seeded.export_memories_encrypted(path, "test-passphrase")
    with pytest.raises(ValueError, match="passphrase is required"):
        seeded.import_memories_encrypted(path, "")


def test_no_key_material_in_export_or_logs(
        tmp_path, profile, seeded, caplog) -> None:
    key = get_or_create_device_key()
    hex_key = key.hex()
    b64_key = base64.b64encode(key).decode("ascii")
    path = str(tmp_path / "memories.enc.json")
    with caplog.at_level(logging.DEBUG):
        seeded.export_memories_encrypted(path)
        fresh = PeterStore(str(tmp_path / "fresh.db"))
        try:
            fresh.import_memories_encrypted(path)
        finally:
            fresh.close()
    raw = (tmp_path / "memories.enc.json").read_text()
    assert hex_key not in raw
    assert b64_key not in raw
    assert hex_key not in caplog.text
    assert b64_key not in caplog.text


def test_key_file_is_not_included_in_a_backup(
        tmp_path, profile, store) -> None:
    key = get_or_create_device_key()
    assert (profile / DEVICE_KEY_FILENAME).read_bytes() == key
    result = create_backup(store.db_path, str(tmp_path / "backups"),
                           profile_dir=str(profile))
    backup_dir = result["path"]
    assert DEVICE_KEY_FILENAME not in result["files"]
    assert not os.path.exists(os.path.join(backup_dir, DEVICE_KEY_FILENAME))
    # The backup still holds the files it is supposed to hold.
    assert "peter.db" in result["files"]


# -- key health check (item 6.3) ---------------------------------

def test_key_health_check_healthy(profile) -> None:
    from peter.store import check_device_key_health

    get_or_create_device_key()
    report = check_device_key_health()
    assert report["ok"] is True
    assert report["exists"] is True
    assert report["size_bytes"] == 32
    assert report["mode"] == "0o600"
    assert report["mode_ok"] is True
    assert report["round_trip_ok"] is True
    assert report["generation"] == 1
    assert report["old_key_present"] is False
    assert report["problems"] == []


def test_key_health_check_missing_key_reports_and_does_not_create(
        profile) -> None:
    from peter.store import check_device_key_health

    report = check_device_key_health()
    assert report["ok"] is False
    assert report["exists"] is False
    assert report["round_trip_ok"] is False
    assert any("missing" in p for p in report["problems"])
    # A health check must never mint the thing it checks.
    assert not (profile / DEVICE_KEY_FILENAME).exists()


def test_key_health_check_flags_malformed_key_and_wide_mode(
        profile) -> None:
    from peter.store import check_device_key_health

    key_file = profile / DEVICE_KEY_FILENAME
    key_file.write_bytes(b"too short")
    report = check_device_key_health()
    assert report["ok"] is False
    assert any("not 32" in p for p in report["problems"])

    key_file.write_bytes(os.urandom(32))
    os.chmod(key_file, 0o644)
    report = check_device_key_health()
    assert report["ok"] is False
    assert any("0o644" in p for p in report["problems"])
    # The check tightens wide permissions, like a load does.
    assert stat.S_IMODE(os.stat(key_file).st_mode) == 0o600


def test_key_health_check_logs_no_key_material(
        profile, caplog) -> None:
    from peter.store import check_device_key_health

    key = get_or_create_device_key()
    with caplog.at_level(logging.DEBUG):
        check_device_key_health()
    assert key.hex() not in caplog.text
    assert base64.b64encode(key).decode("ascii") not in caplog.text
