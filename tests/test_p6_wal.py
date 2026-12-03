"""PETER 4.1 P6 item 141 — SQLite WAL reliability checks.

Covers what the tracker said was missing: ``PRAGMA integrity_check``
(``PeterStore.integrity_check`` + module-level ``check_db_integrity``),
a crash-recovery test (a writer killed with ``os._exit`` leaves
uncheckpointed WAL frames; reopening must replay them), and a WAL
checkpoint test. Corruption tests corrupt a COPY of a test database —
never the live store — and prove the damage is detected.

No test touches the user's real profile: every database lives under
``tmp_path``.
"""

import os
import shutil
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from peter.store import PeterStore, check_db_integrity

REPO_ROOT = Path(__file__).resolve().parents[1]

#: Offset of a byte inside a b-tree page's cell-pointer area
#: (page 2, byte 8). Flipping it corrupts the cell layout, so
#: ``integrity_check`` reports out-of-range cell offsets — a
#: structural error, not a silent content change. Flipping a byte
#: in the middle of a record payload would NOT be caught (SQLite
#: has no per-page checksums); the test deliberately corrupts
#: structure, and says so.
CORRUPT_OFFSET = 4096 + 8


def _populated_store(path: Path, rows: int = 50) -> PeterStore:
    """A store with enough rows to span several 4 KiB pages."""
    store = PeterStore(str(path))
    for i in range(rows):
        store.add_memory(
            f"wal probe memory {i} " + "x" * 100, category="probe")
    return store


def test_integrity_check_healthy(tmp_path) -> None:
    store = _populated_store(tmp_path / "peter.db")
    try:
        result = store.integrity_check()
        assert result == {"ok": True, "result": "ok", "errors": []}
    finally:
        store.close()


def test_journal_mode_is_wal(tmp_path) -> None:
    store = _populated_store(tmp_path / "peter.db")
    try:
        assert store.conn.execute(
            "PRAGMA journal_mode").fetchone()[0] == "wal"
        assert store.conn.execute(
            "PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        store.close()


def test_checkpoint_truncate_empties_wal(tmp_path) -> None:
    path = tmp_path / "peter.db"
    store = _populated_store(path)
    try:
        # The WAL lives next to the WORKING file (peter.db.live),
        # not next to the sealed store (peter.db) — see ADR 0014.
        wal_path = store.live_db_path + "-wal"
        assert os.path.exists(wal_path)
        assert os.path.getsize(wal_path) > 0  # uncheckpointed frames
        result = store.checkpoint()
        assert result["busy"] == 0
        # After TRUNCATE the log holds no frames (both counts are 0
        # because the log was truncated, not because nothing ran).
        assert result["log_frames"] == 0
        assert os.path.getsize(wal_path) == 0
        assert os.path.getsize(store.live_db_path) > 4096
        # A fully-checkpointed checkpoint also refreshes the sealed
        # copy, so the sealed store holds the same pages.
        assert os.path.exists(path)
        assert os.path.getsize(path) > 4096
        assert store.conn.execute(
            "SELECT COUNT(*) FROM memories").fetchone()[0] == 50
        assert store.integrity_check()["ok"] is True
    finally:
        store.close()


def test_checkpoint_passive_reports_frames(tmp_path) -> None:
    path = tmp_path / "peter.db"
    store = _populated_store(path)
    try:
        result = store.checkpoint(mode="PASSIVE")
        assert result["busy"] == 0
        # PASSIVE checkpoints what it can without blocking: frames
        # were both present and checkpointed, and the log is kept.
        assert result["log_frames"] > 0
        assert result["checkpointed_frames"] > 0
        assert os.path.getsize(store.live_db_path + "-wal") > 0
        # A PASSIVE checkpoint leaves frames behind, so it must NOT
        # seal: no sealed copy exists yet for this store.
        assert not os.path.exists(path)
    finally:
        store.close()


def test_checkpoint_unknown_mode_raises(tmp_path) -> None:
    store = _populated_store(tmp_path / "peter.db")
    try:
        with pytest.raises(ValueError, match="unknown wal_checkpoint mode"):
            store.checkpoint(mode="BOGUS")
    finally:
        store.close()


def _flip_sealed_ciphertext_char(path: Path) -> None:
    """Change one base64 character of a sealed ciphertext to another.

    The JSON stays valid, so the failure surfaces as an envelope
    integrity failure (wrong MAC), not a parse error. A raw byte
    flip would break UTF-8/JSON instead and test the wrong layer.
    """
    data = bytearray(path.read_bytes())
    marker = b'"ciphertext": "'
    at = data.find(marker) + len(marker) + 100
    assert at > len(marker), "ciphertext field not found"
    original = data[at]
    assert chr(original) in (
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
        "0123456789+/=")
    data[at] = ord("A") if original != ord("A") else ord("B")
    path.write_bytes(bytes(data))


def test_corrupt_copy_detected_by_helper(tmp_path) -> None:
    path = tmp_path / "peter.db"
    store = _populated_store(path)
    store.checkpoint()
    store.close()
    assert check_db_integrity(str(path))["ok"] is True

    # Corrupting the SEALED copy breaks the envelope integrity
    # tag (one base64 character of the ciphertext changes, so the
    # JSON still parses but the HMAC fails) — detected before
    # SQLite ever sees the bytes.
    copy = tmp_path / "corrupt.db"
    shutil.copyfile(path, copy)
    _flip_sealed_ciphertext_char(copy)

    result = check_db_integrity(str(copy))
    assert result["ok"] is False
    assert result["errors"], "corruption must produce error rows"
    assert "integrity check failed" in result["errors"][0]
    # The original is untouched by corrupting the copy.
    assert check_db_integrity(str(path))["ok"] is True


def test_corrupt_plaintext_copy_detected_by_helper(tmp_path) -> None:
    """SQLite-level corruption is still detected on a plaintext copy.

    The sealed-copy test above covers the envelope layer; this one
    keeps the original structural coverage (a flipped byte in a
    b-tree page's cell-pointer area) by decrypting the sealed
    store to a plaintext copy first and corrupting that.
    """
    from peter.store import read_live_db_bytes

    path = tmp_path / "peter.db"
    store = _populated_store(path)
    store.checkpoint()
    store.close()

    copy = tmp_path / "corrupt-plain.db"
    copy.write_bytes(read_live_db_bytes(str(path)))
    with open(copy, "r+b") as handle:
        handle.seek(CORRUPT_OFFSET)
        byte = handle.read(1)
        handle.seek(CORRUPT_OFFSET)
        handle.write(bytes([byte[0] ^ 0xFF]))

    result = check_db_integrity(str(copy))
    assert result["ok"] is False
    assert result["errors"], "corruption must produce error rows"
    assert "out of range" in result["errors"][0]
    assert check_db_integrity(str(path))["ok"] is True


def test_corrupt_copy_zeroed_page_detected(tmp_path) -> None:
    path = tmp_path / "peter.db"
    store = _populated_store(path)
    store.checkpoint()
    store.close()

    copy = tmp_path / "zeroed.db"
    shutil.copyfile(path, copy)
    with open(copy, "r+b") as handle:
        handle.seek(4096)
        handle.write(b"\x00" * 4096)

    result = check_db_integrity(str(copy))
    assert result["ok"] is False
    assert result["result"] == "unreadable"
    assert "malformed" in result["errors"][0] or \
        "not a database" in result["errors"][0] or \
        "integrity check failed" in result["errors"][0]


def test_corrupt_copy_refused_at_open(tmp_path) -> None:
    """A corrupted store is detected before any read/write proceeds.

    The plaintext copy is corrupted the same way as before: the
    migration's integrity check refuses it with DatabaseError
    instead of returning a store whose ``integrity_check`` would
    fail. The raise IS the detection for the live path: Peter
    never silently uses a damaged database. (The row-level error
    detail is what ``check_db_integrity`` reports — see the
    helper test.) The corrupt file is left exactly as it was:
    the migration never seals or deletes a database it cannot
    verify.
    """
    from peter.store import read_live_db_bytes

    path = tmp_path / "peter.db"
    store = _populated_store(path)
    store.checkpoint()
    store.close()

    copy = tmp_path / "corrupt-open.db"
    copy.write_bytes(read_live_db_bytes(str(path)))
    with open(copy, "r+b") as handle:
        handle.seek(CORRUPT_OFFSET)
        byte = handle.read(1)
        handle.seek(CORRUPT_OFFSET)
        handle.write(bytes([byte[0] ^ 0xFF]))

    with pytest.raises(sqlite3.DatabaseError,
                       match="cannot migrate corrupt database"):
        PeterStore(str(copy))
    # Still plaintext, still there — the failed migration changed
    # nothing about the file.
    assert copy.read_bytes()[:6] == b"SQLite"


def test_corrupt_sealed_copy_refused_at_open(tmp_path) -> None:
    """A corrupted SEALED copy fails the envelope integrity check.

    Same setup as the plaintext refusal, but the sealed file is
    corrupted directly: opening raises ValueError (wrong key or
    corrupted live store), never a store over damaged bytes.
    """
    path = tmp_path / "peter.db"
    store = _populated_store(path)
    store.checkpoint()
    store.close()

    copy = tmp_path / "corrupt-sealed.db"
    shutil.copyfile(path, copy)
    _flip_sealed_ciphertext_char(copy)

    with pytest.raises(ValueError, match="integrity check failed"):
        PeterStore(str(copy))


def test_check_db_integrity_missing_file(tmp_path) -> None:
    result = check_db_integrity(str(tmp_path / "no-such.db"))
    assert result == {"ok": False, "result": "missing file",
                      "errors": [f"no such database file: {tmp_path / 'no-such.db'}"]}


def test_crash_recovery_replays_wal(tmp_path) -> None:
    """A writer killed mid-flight loses nothing committed.

    The child writes one committed memory and then dies with
    ``os._exit`` — no close, no checkpoint, so the WAL still holds
    uncheckpointed frames. Reopening the same path must replay the
    WAL and return the row, with a clean integrity check.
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
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr

    # The crash leaves the WORKING file + its WAL behind (the
    # sealed store was never written — the child never closed).
    # The WAL must hold uncheckpointed frames.
    wal_path = str(path) + ".live-wal"
    assert os.path.exists(wal_path), "crash must leave a WAL behind"
    assert os.path.getsize(wal_path) > 0, "WAL must hold uncheckpointed frames"
    assert not os.path.exists(path), \
        "no sealed copy exists before the first close/checkpoint"

    store = PeterStore(str(path))
    try:
        texts = [row["text"] for row in store.list_memories(
            category="probe", limit=10)]
        assert marker in texts
        assert store.integrity_check()["ok"] is True
    finally:
        store.close()
