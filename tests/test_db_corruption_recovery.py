"""PETER 5.0 Section 10, item 10.31: database corruption recovery.

End-to-end tests of the recovery path in ``peter.reliability``:
a real ``PeterStore`` is filled with known data, backed up with
``peter.backup.create_backup``, then corrupted three different
ways (bit-flip, truncation, bad header). Each time the startup
check must detect the corruption, quarantine the damaged file,
restore the latest verified backup, and return the store with
NO data silently lost — the exact rows written before the
corruption are read back afterwards. Two more cases pin the
edges: no verified backup means an empty rebuild (Peter starts
again instead of crashing), and a tampered backup is skipped,
never restored.
"""

import os

import pytest

from peter.backup import create_backup, list_backups
from peter.reliability import check_store_on_startup, recover_corrupt_store
from peter.store import PeterStore

REMINDER_TITLE = "dentist appointment"
META_KEY = "corruption_test_marker"
META_VALUE = "marker-value-12345"


@pytest.fixture(autouse=True)
def _isolate_profile(tmp_path, monkeypatch):
    """Backups are encrypted by default (PETER 6.0 Phase 2, G7),
    so every backup mints/uses the device key — point the profile
    at a temp dir, never the real ``~/.peter``."""
    profile = tmp_path / "profile"
    profile.mkdir(exist_ok=True)
    monkeypatch.setenv("PETER_PROFILE_DIR", str(profile))
    return profile


def _build_store(db_path: str) -> dict:
    """A store with known data, checkpointed so the .db file alone
    is complete. Returns the rows the test later expects back."""
    store = PeterStore(db_path)
    try:
        store.meta_set(META_KEY, META_VALUE)
        reminder_id = store.add_reminder(REMINDER_TITLE, "2030-06-01 09:00:00")
        store.checkpoint("TRUNCATE")
    finally:
        store.close()
    return {"reminder_id": reminder_id}


def _read_back(db_path: str) -> dict:
    store = PeterStore(db_path)
    try:
        reminders = store.list_reminders(active_only=False)
        return {
            "meta": store.meta_get(META_KEY),
            "reminders": [r["title"] for r in reminders],
        }
    finally:
        store.close()


def _corrupt_bit_flip(db_path: str) -> None:
    data = bytearray(open(db_path, "rb").read())
    middle = len(data) // 2
    data[middle] ^= 0xFF
    open(db_path, "wb").write(bytes(data))


def _corrupt_truncate(db_path: str) -> None:
    data = open(db_path, "rb").read()
    open(db_path, "wb").write(data[: max(100, len(data) // 3)])


def _corrupt_bad_header(db_path: str) -> None:
    with open(db_path, "r+b") as handle:
        handle.write(b"NOT-A-SQLITE-FILE!")


@pytest.fixture
def backed_up_store(tmp_path):
    """(db_path, backup_root) with one verified backup of known data."""
    db_path = str(tmp_path / "peter.db")
    backup_root = str(tmp_path / "backups")
    _build_store(db_path)
    backup = create_backup(db_path, backup_root)
    assert os.path.isdir(backup["path"])
    assert list_backups(backup_root)[0]["ok"] is True
    return db_path, backup_root


@pytest.mark.parametrize("corrupt", [
    pytest.param(_corrupt_bit_flip, id="bit-flip"),
    pytest.param(_corrupt_truncate, id="truncated"),
    pytest.param(_corrupt_bad_header, id="bad-header"),
])
def test_corruption_detected_backup_restored_no_data_lost(
        backed_up_store, corrupt, tmp_path) -> None:
    """Each corruption kind: detected, quarantined, restored from
    the verified backup, and every row survives."""
    db_path, backup_root = backed_up_store
    corrupt(db_path)
    profile_dir = str(tmp_path / "profile")
    result = check_store_on_startup(db_path, backup_root=backup_root,
                                    profile_dir=profile_dir)
    assert result["status"] == "recovered", result
    assert result["integrity"]["ok"] is True
    recovery = result["recovery"]
    assert recovery["action"] == "restored_from_backup"
    assert recovery["ok"] is True
    assert recovery["backup"] is not None
    assert recovery["skipped_backups"] == []
    # The corrupt file was quarantined, never deleted outright.
    assert recovery["quarantined"] is not None
    assert os.path.exists(recovery["quarantined"])
    assert recovery["quarantined"].startswith(db_path + ".corrupt-")
    # No data silently lost: the exact rows written before.
    after = _read_back(db_path)
    assert after["meta"] == META_VALUE
    assert after["reminders"] == [REMINDER_TITLE]
    # The recovery itself was logged.
    assert os.path.exists(os.path.join(profile_dir, "recovery.log"))


def test_healthy_store_passes_startup_check(tmp_path) -> None:
    db_path = str(tmp_path / "peter.db")
    _build_store(db_path)
    result = check_store_on_startup(db_path)
    assert result["status"] == "ok"
    assert result["integrity"]["ok"] is True
    assert result["recovery"] is None


def test_missing_store_reports_no_database(tmp_path) -> None:
    result = check_store_on_startup(str(tmp_path / "peter.db"))
    assert result["status"] == "no_database"
    assert result["recovery"] is None


def test_no_verified_backup_rebuilds_empty_store(tmp_path) -> None:
    """Corrupt + no backup: Peter rebuilds an empty store and
    starts again instead of crashing on the corrupt DB."""
    db_path = str(tmp_path / "peter.db")
    _build_store(db_path)
    _corrupt_bad_header(db_path)
    result = check_store_on_startup(
        db_path, backup_root=str(tmp_path / "backups-empty"))
    assert result["status"] == "recovered"
    assert result["recovery"]["action"] == "rebuilt_empty"
    assert result["integrity"]["ok"] is True
    after = _read_back(db_path)
    assert after["meta"] is None  # empty rebuild: old data is gone, honestly
    assert after["reminders"] == []


def test_tampered_backup_is_skipped_never_restored(
        backed_up_store, tmp_path) -> None:
    """A backup whose files no longer match its manifest fails
    verification, is skipped, and the recovery rebuilds empty
    rather than restoring tampered data."""
    db_path, backup_root = backed_up_store
    backup_dir = list_backups(backup_root)[0]["path"]
    backup_db = os.path.join(backup_dir, "peter.db")
    with open(backup_db, "r+b") as handle:
        handle.seek(100)
        handle.write(b"TAMPERED")
    assert list_backups(backup_root)[0]["ok"] is False
    _corrupt_bad_header(db_path)
    result = check_store_on_startup(db_path, backup_root=backup_root)
    assert result["status"] == "recovered"
    recovery = result["recovery"]
    assert recovery["action"] == "rebuilt_empty"
    assert recovery["skipped_backups"] == [backup_dir]
    assert result["integrity"]["ok"] is True


def test_recover_corrupt_store_directly(tmp_path) -> None:
    """The recovery function itself, without the startup wrapper."""
    db_path = str(tmp_path / "peter.db")
    backup_root = str(tmp_path / "backups")
    _build_store(db_path)
    create_backup(db_path, backup_root)
    _corrupt_truncate(db_path)
    report = recover_corrupt_store(db_path, backup_root=backup_root)
    assert report["action"] == "restored_from_backup"
    assert report["ok"] is True
    assert _read_back(db_path)["meta"] == META_VALUE
