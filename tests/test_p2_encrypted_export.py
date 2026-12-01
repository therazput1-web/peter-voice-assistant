"""PETER 4.1 P2 item 53 tests: encrypted memory exports.

Covers: encrypted round-trip, wrong passphrase fails cleanly
(imports nothing), tampered file fails the integrity check,
plaintext export warns, importing an encrypted file through the
plaintext path is refused, and empty passphrases are refused.
All data is fictional; the passphrase is a test-only value.
"""

import json
import os
import stat

import pytest

from peter.store import PeterStore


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


def test_encrypted_export_round_trip(tmp_path, seeded) -> None:
    path = str(tmp_path / "memories.enc.json")
    assert seeded.export_memories_encrypted(path, "test-passphrase") == 2

    # The file never contains the plaintext.
    raw = (tmp_path / "memories.enc.json").read_text()
    assert "teal" not in raw
    assert "Riverdale" not in raw
    envelope = json.loads(raw)
    assert envelope["format"] == "peter-memories-encrypted-v1"
    assert envelope["kdf"] == "pbkdf2-hmac-sha256"
    # The encrypted export is owner-only on disk.
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600

    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        assert fresh.import_memories_encrypted(path, "test-passphrase") == 2
        texts = [m["text"] for m in fresh.list_memories(limit=10)]
        assert "fictional favourite colour is teal" in texts
        assert "fictional hometown is Riverdale" in texts
    finally:
        fresh.close()


def test_encrypted_export_round_trip_is_idempotent(tmp_path, seeded) -> None:
    path = str(tmp_path / "memories.enc.json")
    seeded.export_memories_encrypted(path, "test-passphrase")
    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        assert fresh.import_memories_encrypted(path, "test-passphrase") == 2
        # Importing the same file again adds nothing (dedup).
        assert fresh.import_memories_encrypted(path, "test-passphrase") == 0
    finally:
        fresh.close()


def test_wrong_passphrase_fails_and_imports_nothing(tmp_path, seeded) -> None:
    path = str(tmp_path / "memories.enc.json")
    seeded.export_memories_encrypted(path, "correct-passphrase")
    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        with pytest.raises(ValueError, match="wrong passphrase"):
            fresh.import_memories_encrypted(path, "wrong-passphrase")
        assert fresh.list_memories(limit=10) == []
    finally:
        fresh.close()


def test_tampered_export_fails_integrity_check(tmp_path, seeded) -> None:
    path = str(tmp_path / "memories.enc.json")
    seeded.export_memories_encrypted(path, "test-passphrase")
    envelope = json.loads((tmp_path / "memories.enc.json").read_text())
    # Flip one character of the ciphertext.
    cipher = envelope["ciphertext"]
    flipped = ("A" if cipher[0] != "A" else "B") + cipher[1:]
    envelope["ciphertext"] = flipped
    (tmp_path / "memories.enc.json").write_text(json.dumps(envelope))
    fresh = PeterStore(str(tmp_path / "fresh.db"))
    try:
        with pytest.raises(ValueError, match="wrong passphrase or corrupted"):
            fresh.import_memories_encrypted(path, "test-passphrase")
        assert fresh.list_memories(limit=10) == []
    finally:
        fresh.close()


def test_plaintext_export_warns(tmp_path, seeded) -> None:
    path = str(tmp_path / "memories.json")
    with pytest.warns(UserWarning, match="Plaintext memory export"):
        assert seeded.export_memories_plaintext(path) == 2
    assert "teal" in (tmp_path / "memories.json").read_text()


def test_plaintext_import_refuses_encrypted_file(tmp_path, seeded) -> None:
    path = str(tmp_path / "memories.enc.json")
    seeded.export_memories_encrypted(path, "test-passphrase")
    with pytest.raises(ValueError, match="encrypted Peter memory export"):
        seeded.import_memories(path)


def test_encrypted_import_refuses_plaintext_file(tmp_path, seeded) -> None:
    path = str(tmp_path / "memories.json")
    seeded.export_memories(path)
    with pytest.raises(ValueError, match="not an encrypted"):
        seeded.import_memories_encrypted(path, "test-passphrase")


def test_empty_passphrase_refused(tmp_path, seeded) -> None:
    path = str(tmp_path / "memories.enc.json")
    with pytest.raises(ValueError, match="passphrase is required"):
        seeded.export_memories_encrypted(path, "")
    seeded.export_memories_encrypted(path, "test-passphrase")
    with pytest.raises(ValueError, match="passphrase is required"):
        seeded.import_memories_encrypted(path, "")
