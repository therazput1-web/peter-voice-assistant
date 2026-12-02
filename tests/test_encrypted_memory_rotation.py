"""Key rotation tests (PETER 5.0 Phase 6, item 6.3).

Covers: rotation requires a fresh, unexpired confirmation nonce
(never unattended); a rotation preserves the old key (mode 0600)
so exports made with it stay importable; envelopes record their
key generation and legacy device envelopes without the field
import as the current generation; a second rotation orphans the
oldest generation; the rotation event is logged without key
material; an interrupted rotation is reported by the health
check. All data is fictional; passphrases here are test-only.
"""

import base64
import json
import logging
import os
import stat
import time

import pytest

from peter.store import (
    DEVICE_KEY_FILENAME,
    DEVICE_KEY_GENERATION_FILENAME,
    DEVICE_KEY_NEW_FILENAME,
    DEVICE_KEY_OLD_FILENAME,
    PeterStore,
    check_device_key_health,
    current_key_generation,
    get_or_create_device_key,
    request_key_rotation,
    rotate_device_key,
)


@pytest.fixture()
def profile(tmp_path):
    """A scratch profile directory (passed explicitly, no env)."""
    directory = tmp_path / "profile"
    directory.mkdir()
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


def _rotate(profile) -> dict:
    """Request a nonce and rotate with it (the attended flow)."""
    issued = request_key_rotation(str(profile))
    return rotate_device_key(str(profile), nonce=issued["nonce"])


def test_rotation_requires_a_nonce(profile) -> None:
    get_or_create_device_key(str(profile))
    with pytest.raises(ValueError, match="requires confirmation"):
        rotate_device_key(str(profile), nonce="")
    with pytest.raises(ValueError, match="requires confirmation"):
        rotate_device_key(str(profile), nonce=None)
    # No pending request at all: a made-up nonce does not work.
    with pytest.raises(ValueError, match="no pending key rotation"):
        rotate_device_key(str(profile), nonce="0" * 32)


def test_rotation_rejects_a_wrong_nonce(profile) -> None:
    get_or_create_device_key(str(profile))
    issued = request_key_rotation(str(profile))
    assert issued["nonce"] != "0" * 32
    with pytest.raises(ValueError, match="does not match"):
        rotate_device_key(str(profile), nonce="0" * 32)
    # The rejected attempt changes nothing: the real nonce still works.
    result = rotate_device_key(str(profile), nonce=issued["nonce"])
    assert result["new_generation"] == 2


def test_expired_nonce_is_refused(profile) -> None:
    get_or_create_device_key(str(profile))
    issued = request_key_rotation(str(profile))
    pending = profile / "memory_encryption.key.rotation"
    data = json.loads(pending.read_text())
    data["created_at"] = time.time() - 3600
    pending.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="expired"):
        rotate_device_key(str(profile), nonce=issued["nonce"])
    assert get_or_create_device_key(str(profile)) is not None
    assert current_key_generation(str(profile)) == 1


def test_rotation_without_an_existing_key_is_refused(profile) -> None:
    # Requesting a rotation already fails: there is nothing to rotate.
    with pytest.raises(ValueError, match="no device key exists"):
        request_key_rotation(str(profile))


def test_rotation_preserves_old_key_and_bumps_generation(
        profile) -> None:
    old_key = get_or_create_device_key(str(profile))
    result = _rotate(profile)
    assert result == {"old_generation": 1, "new_generation": 2,
                      "old_key_preserved": True,
                      "old_key_file": DEVICE_KEY_OLD_FILENAME,
                      "key_file": DEVICE_KEY_FILENAME}
    new_key = get_or_create_device_key(str(profile))
    assert new_key != old_key
    old_file = profile / DEVICE_KEY_OLD_FILENAME
    assert old_file.read_bytes() == old_key
    assert stat.S_IMODE(os.stat(old_file).st_mode) == 0o600
    assert stat.S_IMODE(
        os.stat(profile / DEVICE_KEY_FILENAME).st_mode) == 0o600
    assert (profile / DEVICE_KEY_GENERATION_FILENAME).read_text() == "2"
    assert current_key_generation(str(profile)) == 2
    # The pending nonce is spent, and no staged key is left over.
    assert not (profile / "memory_encryption.key.rotation").exists()
    assert not (profile / DEVICE_KEY_NEW_FILENAME).exists()


def test_old_generation_export_still_imports_after_rotation(
        tmp_path, profile, seeded) -> None:
    path = str(tmp_path / "before.enc.json")
    assert seeded.export_memories_encrypted(
        path, directory=str(profile)) == 2
    envelope = json.loads((tmp_path / "before.enc.json").read_text())
    assert envelope["key_generation"] == 1

    _rotate(profile)

    after_path = str(tmp_path / "after.enc.json")
    assert seeded.export_memories_encrypted(
        after_path, directory=str(profile)) == 2
    after = json.loads((tmp_path / "after.enc.json").read_text())
    assert after["key_generation"] == 2

    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        # The pre-rotation export opens with the preserved old key.
        assert fresh.import_memories_encrypted(
            path, directory=str(profile)) == 2
        # The post-rotation export opens with the current key.
        assert fresh.import_memories_encrypted(
            after_path, directory=str(profile)) == 0  # deduped
    finally:
        fresh.close()


def test_second_rotation_orphans_the_oldest_generation(
        tmp_path, profile, seeded) -> None:
    gen1_path = str(tmp_path / "gen1.enc.json")
    seeded.export_memories_encrypted(gen1_path, directory=str(profile))
    _rotate(profile)
    gen2_path = str(tmp_path / "gen2.enc.json")
    seeded.export_memories_encrypted(gen2_path, directory=str(profile))
    _rotate(profile)
    assert current_key_generation(str(profile)) == 3

    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        # Only ONE previous generation is kept: gen 1 is gone.
        with pytest.raises(ValueError, match="no longer kept"):
            fresh.import_memories_encrypted(
                gen1_path, directory=str(profile))
        # Gen 2 (the preserved previous generation) still opens.
        assert fresh.import_memories_encrypted(
            gen2_path, directory=str(profile)) == 2
    finally:
        fresh.close()


def test_legacy_device_envelope_without_generation_imports_as_current(
        tmp_path, profile, seeded) -> None:
    path = tmp_path / "legacy-device.enc.json"
    seeded.export_memories_encrypted(str(path), directory=str(profile))
    envelope = json.loads(path.read_text())
    assert envelope["key_source"] == "device"
    del envelope["key_generation"]
    path.write_text(json.dumps(envelope))
    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        assert fresh.import_memories_encrypted(
            str(path), directory=str(profile)) == 2
    finally:
        fresh.close()


def test_newer_generation_envelope_is_refused(
        tmp_path, profile, seeded) -> None:
    path = tmp_path / "future.enc.json"
    seeded.export_memories_encrypted(str(path), directory=str(profile))
    envelope = json.loads(path.read_text())
    envelope["key_generation"] = 99
    path.write_text(json.dumps(envelope))
    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        with pytest.raises(ValueError, match="newer than"):
            fresh.import_memories_encrypted(
                str(path), directory=str(profile))
    finally:
        fresh.close()


def test_health_check_after_rotation(profile) -> None:
    get_or_create_device_key(str(profile))
    _rotate(profile)
    report = check_device_key_health(str(profile))
    assert report["ok"] is True
    assert report["generation"] == 2
    assert report["old_key_present"] is True
    assert report["old_key_ok"] is True
    assert report["round_trip_ok"] is True


def test_health_check_reports_interrupted_rotation(profile) -> None:
    get_or_create_device_key(str(profile))
    (profile / DEVICE_KEY_NEW_FILENAME).write_bytes(os.urandom(32))
    report = check_device_key_health(str(profile))
    assert report["ok"] is False
    assert any("interrupted rotation" in p for p in report["problems"])


def test_rotation_logs_event_without_key_material(
        profile, caplog) -> None:
    old_key = get_or_create_device_key(str(profile))
    with caplog.at_level(logging.INFO, logger="peter.store"):
        result = _rotate(profile)
    new_key = get_or_create_device_key(str(profile))
    assert "generation 1 -> 2" in caplog.text
    assert old_key.hex() not in caplog.text
    assert new_key.hex() not in caplog.text
    assert base64.b64encode(old_key).decode("ascii") not in caplog.text
    assert base64.b64encode(new_key).decode("ascii") not in caplog.text
    assert result["new_generation"] == 2
