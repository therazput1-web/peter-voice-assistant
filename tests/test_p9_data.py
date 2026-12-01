"""PETER 4.1 P9 tests: safety + data slice (items 189, 174, 175, 173, 182).

Item 189 (top priority): a "delete everything" wipe must actually
delete the authoritative ``peter.db`` — the old wipe only removed
legacy JSON files, so the SQLite store survived.

All tests isolate via ``PETER_PROFILE_DIR`` / ``PETER_DB_PATH`` temp
dirs — never the real ``~/.peter``.
"""

import os
import shutil

import pytest

from peter import routine
from peter.backup import create_backup, list_backups, verify_backup
from peter.store import PeterStore


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------

def _isolate(monkeypatch, tmp_path, name="profile"):
    """Point the profile dir + DB path at a temp dir; return it."""
    profile = tmp_path / name
    profile.mkdir()
    monkeypatch.setenv("PETER_PROFILE_DIR", str(profile))
    monkeypatch.setenv("PETER_DB_PATH", str(profile / "peter.db"))
    return profile


def _seed_store(profile, memories=("Alex likes morning runs",)):
    """Create a store in ``profile`` with rows + WAL sidecars; closed."""
    store = PeterStore(str(profile / "peter.db"))
    for text in memories:
        store.add_memory(text, category="preferences")
    store.conn.execute(
        "INSERT INTO expenses(amount, note, date, created_at) "
        "VALUES (250, 'test expense', '2026-12-01', '2026-12-01 10:00:00')")
    store.conn.commit()
    store.checkpoint("TRUNCATE")
    store.close()
    return str(profile / "peter.db")


def _corrupt_copy(src, dest):
    """Copy ``src`` to ``dest`` and damage bytes mid-file (a corrupt copy)."""
    shutil.copy2(src, dest)
    with open(dest, "r+b") as handle:
        handle.seek(100)
        handle.write(b"\x00\xff\x00\xff" * 64)
    return dest


# ----------------------------------------------------------------------
# item 189 — complete data deletion
# ----------------------------------------------------------------------

def test_wipe_deletes_db_sidecars_and_profile_files(monkeypatch, tmp_path):
    """189: wipe removes peter.db (+ -wal/-shm), legacy JSONs and every
    store under the profile dir; reopening proves the data is GONE."""
    profile = _isolate(monkeypatch, tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    db_path = _seed_store(profile)
    # Legacy JSONs in the project dir + profile files.
    (project / "memory.json").write_text('{"x": 1}', encoding="utf-8")
    (project / "history.json").write_text("[]", encoding="utf-8")
    (profile / "knowledge.json").write_text('{"name": "Alex"}', encoding="utf-8")
    (profile / "config.json").write_text('{"user_name": "Alex"}', encoding="utf-8")
    (profile / "my_info_private.json").write_text('{"phone": "1"}', encoding="utf-8")
    # User-written documents must survive.
    (project / "notes.txt").write_text("My own notes.", encoding="utf-8")
    (project / "timetable.json").write_text('{"Monday": []}', encoding="utf-8")
    (profile / "notes.txt").write_text("Profile notes.", encoding="utf-8")

    deleted = routine.wipe_data(str(project), backup_root=str(tmp_path / "backups"))

    assert not os.path.exists(db_path)
    assert not os.path.exists(db_path + "-wal")
    assert not os.path.exists(db_path + "-shm")
    assert not os.path.exists(str(project / "memory.json"))
    assert not os.path.exists(str(project / "history.json"))
    assert not os.path.exists(str(profile / "knowledge.json"))
    assert not os.path.exists(str(profile / "config.json"))
    assert not os.path.exists(str(profile / "my_info_private.json"))
    assert "peter.db" in deleted
    # Documents the user wrote himself survive.
    assert (project / "notes.txt").exists()
    assert (project / "timetable.json").exists()
    assert (profile / "notes.txt").exists()
    # Reopening proves the data is GONE (fresh empty store).
    store = PeterStore(db_path)
    try:
        assert store.list_memories() == []
        assert store.conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0] == 0
    finally:
        store.close()


def test_wipe_backs_up_before_deleting(monkeypatch, tmp_path):
    """189: backup-before-wipe — the wipe creates a verified backup
    first, and the wipe itself never destroys that backup."""
    profile = _isolate(monkeypatch, tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    _seed_store(profile)
    backup_root = str(tmp_path / "backups")

    detail = routine.wipe_data_detailed(str(project), backup_root=backup_root)

    assert detail["backup_path"], "wipe must record the backup it made"
    assert os.path.isdir(detail["backup_path"])
    assert verify_backup(detail["backup_path"])["ok"] is True
    # The backup still holds the data after the wipe.
    restored = str(tmp_path / "restored.db")
    from peter.backup import restore_backup

    restore_backup(detail["backup_path"], restored)
    store = PeterStore(restored)
    try:
        assert [m["text"] for m in store.list_memories()] == ["Alex likes morning runs"]
    finally:
        store.close()
    # And the live profile is empty.
    assert not os.path.exists(str(profile / "peter.db"))


def test_wipe_never_deletes_outside_profile_or_project(monkeypatch, tmp_path):
    """189: path containment — a wipe refuses profile dirs that are
    the filesystem root or the home dir, and never follows a symlink
    out of the profile dir."""
    profile = _isolate(monkeypatch, tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("do not delete", encoding="utf-8")
    # Symlink inside the profile dir pointing outside: the wipe must
    # remove at most the link, never the target.
    (profile / "memory.json").symlink_to(outside)

    with pytest.raises(ValueError):
        routine.wipe_data(str(project), profile_dir="/")
    with pytest.raises(ValueError):
        routine.wipe_data(str(project), profile_dir=os.path.expanduser("~"))
    routine.wipe_data(str(project), backup=False)
    assert outside.read_text(encoding="utf-8") == "do not delete"


def test_wipe_on_empty_dirs_is_honest(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    deleted = routine.wipe_data(str(project), backup=False)
    assert deleted == []


# ----------------------------------------------------------------------
# item 174 — automatic database integrity checks
# ----------------------------------------------------------------------

def test_check_db_integrity_healthy_and_corrupt_copy(tmp_path):
    """174: check_db_integrity says ok on a healthy DB and fails on a
    corrupted COPY (never the live DB)."""
    from peter.store import check_db_integrity

    db_path = _seed_store(tmp_path)
    assert check_db_integrity(db_path)["ok"] is True
    corrupt = _corrupt_copy(db_path, str(tmp_path / "corrupt-copy.db"))
    report = check_db_integrity(corrupt)
    assert report["ok"] is False
    assert report["errors"]
    # The live DB is untouched by the corruption test.
    assert check_db_integrity(db_path)["ok"] is True


def test_live_store_integrity_check(tmp_path):
    store = PeterStore(str(tmp_path / "peter.db"))
    store.add_memory("hello", category="general")
    try:
        assert store.integrity_check()["ok"] is True
        assert store.checkpoint()["busy"] in (0, 1)
    finally:
        store.close()


def test_startup_check_healthy(monkeypatch, tmp_path):
    """174: the startup check reports ok on a healthy store."""
    from peter.reliability import check_store_on_startup

    profile = _isolate(monkeypatch, tmp_path)
    _seed_store(profile)
    report = check_store_on_startup()
    assert report["status"] == "ok"
    assert report["integrity"]["ok"] is True


def test_schedule_integrity_check_registers_durable_job(tmp_path):
    """174: scheduling the check writes one DurableScheduler job; a
    second call does not duplicate the pending job."""
    from peter.reliability import schedule_integrity_check

    store = PeterStore(str(tmp_path / "peter.db"))
    try:
        first = schedule_integrity_check(store, interval_hours=24,
                                         now="2026-12-01 12:00:00")
        second = schedule_integrity_check(store, interval_hours=24,
                                          now="2026-12-01 12:00:00")
        pending = [j for j in store.due_jobs("2026-12-01 12:00:00")
                   if j["name"] == "db-integrity-check"]
        assert len(pending) == 1
        assert first["job_id"] == second["job_id"]
        assert first["run_at"] == "2026-12-01 12:00:00"
    finally:
        store.close()


def test_run_due_maintenance_runs_integrity_job(tmp_path):
    """174: the maintenance runner executes a due integrity job and
    reschedules the next one interval_hours later."""
    from peter.reliability import (run_due_maintenance_jobs,
                                   schedule_integrity_check)

    store = PeterStore(str(tmp_path / "peter.db"))
    try:
        store.add_memory("hello", category="general")
        schedule_integrity_check(store, interval_hours=24,
                                 now="2026-12-01 12:00:00")
        ran = run_due_maintenance_jobs(store, now="2026-12-01 12:00:00")
        assert [r["name"] for r in ran] == ["db-integrity-check"]
        assert ran[0]["outcome"] == "done"
        assert ran[0]["integrity"]["ok"] is True
        # Next occurrence is scheduled 24h later, not due yet.
        assert store.due_jobs("2026-12-01 13:00:00") == []
        assert len([j for j in store.due_jobs("2026-12-02 12:00:00")
                    if j["name"] == "db-integrity-check"]) == 1
    finally:
        store.close()


def test_db_check_cli(monkeypatch, tmp_path, capsys):
    """174: `main.py db check` exits 0 on a healthy DB, 1 on corrupt."""
    from main import main

    profile = _isolate(monkeypatch, tmp_path)
    _seed_store(profile)
    assert main(["db", "check"]) == 0
    assert "ok" in capsys.readouterr().out.lower()
    # Corrupt the DB file in place for the CLI check (temp profile only).
    store_path = str(profile / "peter.db")
    with open(store_path, "r+b") as handle:
        handle.seek(100)
        handle.write(b"\x00\xff" * 512)
    assert main(["db", "check"]) == 1


# ----------------------------------------------------------------------
# item 175 — reliable backup scheduling
# ----------------------------------------------------------------------

def test_schedule_backup_registers_job_and_first_run(monkeypatch, tmp_path):
    """175: scheduling a backup registers a DurableScheduler job due
    immediately (first run), and running due jobs creates the backup
    and schedules the next run interval_hours later."""
    from peter.backup import schedule_backup_job
    from peter.reliability import run_due_maintenance_jobs

    profile = _isolate(monkeypatch, tmp_path)
    _seed_store(profile)
    backup_root = str(tmp_path / "backups")
    store = PeterStore(str(profile / "peter.db"))
    try:
        job = schedule_backup_job(store, interval_hours=24,
                                  backup_root=backup_root,
                                  now="2026-12-01 12:00:00")
        assert job["run_at"] == "2026-12-01 12:00:00"  # first run: now
        ran = run_due_maintenance_jobs(store, now="2026-12-01 12:00:00",
                                       backup_root=backup_root)
        assert [r["name"] for r in ran] == ["backup"]
        assert ran[0]["outcome"] == "done"
        backups = list_backups(backup_root)
        assert len(backups) == 1
        assert backups[0]["ok"] is True
        # Interval behaviour with a fake clock: 1h later nothing is due.
        assert run_due_maintenance_jobs(store, now="2026-12-01 13:00:00",
                                        backup_root=backup_root) == []
        assert len(list_backups(backup_root)) == 1
        # 24h later the next run fires and creates a second backup.
        ran = run_due_maintenance_jobs(store, now="2026-12-02 12:00:00",
                                       backup_root=backup_root)
        assert [r["name"] for r in ran] == ["backup"]
        assert len(list_backups(backup_root)) == 2
    finally:
        store.close()


def test_schedule_backup_is_idempotent(tmp_path):
    """175: scheduling twice does not stack up pending backup jobs."""
    from peter.backup import schedule_backup_job

    store = PeterStore(str(tmp_path / "peter.db"))
    try:
        a = schedule_backup_job(store, interval_hours=24,
                                backup_root=str(tmp_path / "b"),
                                now="2026-12-01 12:00:00")
        b = schedule_backup_job(store, interval_hours=24,
                                backup_root=str(tmp_path / "b"),
                                now="2026-12-01 12:00:00")
        assert a["job_id"] == b["job_id"]
        pending = [j for j in store.due_jobs("2026-12-01 12:00:00")
                   if j["name"] == "backup"]
        assert len(pending) == 1
    finally:
        store.close()


def test_backup_job_failure_marks_failed_not_done(tmp_path):
    """175: a backup job that cannot write (bad destination) is marked
    failed with the error — never silently 'done'."""
    from peter.backup import schedule_backup_job
    from peter.reliability import run_due_maintenance_jobs

    store = PeterStore(str(tmp_path / "peter.db"))
    try:
        store.add_memory("hello", category="general")
        bad_root = tmp_path / "not-a-dir"
        bad_root.write_text("a file, not a directory", encoding="utf-8")
        schedule_backup_job(store, interval_hours=24,
                            backup_root=str(bad_root),
                            now="2026-12-01 12:00:00")
        ran = run_due_maintenance_jobs(store, now="2026-12-01 12:00:00",
                                       backup_root=str(bad_root))
        assert ran[0]["outcome"] == "failed"
        assert ran[0]["error"]
        # A failed job is not rescheduled (no new pending backup job).
        assert [j for j in store.due_jobs("2026-12-02 12:00:00")
                if j["name"] == "backup"] == []
    finally:
        store.close()


def test_backup_schedule_cli(monkeypatch, tmp_path, capsys):
    """175: `backup schedule [hours]` + `backup run-due` via the CLI."""
    from main import main

    profile = _isolate(monkeypatch, tmp_path)
    _seed_store(profile)
    backup_root = str(tmp_path / "backups")
    assert main(["backup", "schedule", backup_root, "24"]) == 0
    assert main(["backup", "run-due", backup_root]) == 0
    assert len(list_backups(backup_root)) == 1


# ----------------------------------------------------------------------
# item 173 — disaster recovery for DB corruption
# ----------------------------------------------------------------------

def test_corrupt_db_restored_from_latest_verified_backup(monkeypatch, tmp_path):
    """173: a corrupted COPY is restored from the latest verified
    backup; the live DB is never touched."""
    from peter.reliability import recover_corrupt_store

    profile = _isolate(monkeypatch, tmp_path)
    live = _seed_store(profile)
    backup_root = str(tmp_path / "backups")
    made = create_backup(live, backup_root, profile_dir=str(profile))
    assert verify_backup(made["path"])["ok"] is True
    corrupt_copy = _corrupt_copy(live, str(tmp_path / "corrupt-copy.db"))
    assert verify_backup(made["path"])["ok"] is True

    report = recover_corrupt_store(corrupt_copy, backup_root,
                                   profile_dir=str(profile))

    assert report["action"] == "restored_from_backup"
    assert report["ok"] is True
    assert report["backup"] == made["path"]
    assert os.path.exists(report["quarantined"])
    store = PeterStore(corrupt_copy)
    try:
        assert [m["text"] for m in store.list_memories()] == ["Alex likes morning runs"]
        assert store.integrity_check()["ok"] is True
    finally:
        store.close()
    # Live DB untouched: still healthy, still has the data.
    from peter.store import check_db_integrity

    assert check_db_integrity(live)["ok"] is True


def test_corrupt_db_rebuilds_empty_without_backup(tmp_path):
    """173: with no backup, a corrupt DB is quarantined and an empty
    store is rebuilt — Peter starts again instead of crashing."""
    from peter.reliability import recover_corrupt_store

    live = _seed_store(tmp_path)
    corrupt_copy = _corrupt_copy(live, str(tmp_path / "corrupt-copy.db"))
    report = recover_corrupt_store(corrupt_copy, str(tmp_path / "backups"))
    assert report["action"] == "rebuilt_empty"
    assert report["ok"] is True
    store = PeterStore(corrupt_copy)
    try:
        assert store.list_memories() == []
        assert store.integrity_check()["ok"] is True
    finally:
        store.close()


def test_corrupt_db_skips_tampered_backup(tmp_path):
    """173: a tampered backup is never restored — recovery falls back
    to rebuilding an empty store and says so."""
    from peter.reliability import recover_corrupt_store

    live = _seed_store(tmp_path)
    backup_root = str(tmp_path / "backups")
    made = create_backup(live, backup_root)
    with open(made["path"] + "/peter.db", "ab") as handle:
        handle.write(b"tampered")
    assert verify_backup(made["path"])["ok"] is False
    corrupt_copy = _corrupt_copy(live, str(tmp_path / "corrupt-copy.db"))
    report = recover_corrupt_store(corrupt_copy, backup_root)
    assert report["action"] == "rebuilt_empty"
    assert report["ok"] is True
    assert "tampered" in " ".join(report.get("notes", [])).lower() or report.get("skipped_backups")


def test_startup_check_recovers_corrupt_db(monkeypatch, tmp_path):
    """173: the startup check detects corruption and restores from
    backup, reporting exactly what happened."""
    from peter.reliability import check_store_on_startup

    profile = _isolate(monkeypatch, tmp_path)
    live = _seed_store(profile)
    backup_root = str(tmp_path / "backups")
    made = create_backup(live, backup_root, profile_dir=str(profile))
    with open(live, "r+b") as handle:
        handle.seek(100)
        handle.write(b"\x00\xff" * 512)
    report = check_store_on_startup(backup_root=backup_root)
    assert report["status"] == "recovered"
    assert report["recovery"]["action"] == "restored_from_backup"
    assert report["recovery"]["backup"] == made["path"]
    store = PeterStore(live)
    try:
        assert [m["text"] for m in store.list_memories()] == ["Alex likes morning runs"]
    finally:
        store.close()


# ----------------------------------------------------------------------
# item 182 — configurable privacy and data-retention policies
# ----------------------------------------------------------------------

def test_purge_expired_memories_only(tmp_path):
    """182: expired memories are purged; live and undated ones survive."""
    from peter.store import PeterStore as _Store

    store = _Store(str(tmp_path / "peter.db"))
    try:
        store.add_memory("old secret", category="general",
                         expires_at="2026-11-01 00:00:00")
        store.add_memory("still live", category="general",
                         expires_at="2027-01-01 00:00:00")
        store.add_memory("no expiry", category="general")
        report = store.purge_expired(now="2026-12-01 12:00:00")
        assert report["memories"] == 1
        texts = [m["text"] for m in store.list_memories()]
        assert texts == ["no expiry", "still live"]
    finally:
        store.close()


def test_purge_per_category_ttl_and_max_age(tmp_path):
    """182: per-category TTLs and a max age actually delete old rows
    and keep recent ones."""
    from peter.privacy import load_retention_policy
    from peter.store import PeterStore as _Store

    policy = load_retention_policy({
        "memories_ttl_days": {"general": 30},
        "memories_max_age_days": 90,
    })
    store = _Store(str(tmp_path / "peter.db"))
    try:
        old = store.add_memory("older than ttl", category="general")
        store.conn.execute(
            "UPDATE memories SET created_at = '2026-10-01 00:00:00' WHERE id = ?",
            (old,))
        recent = store.add_memory("recent", category="general")
        store.conn.execute(
            "UPDATE memories SET created_at = '2026-11-25 00:00:00' WHERE id = ?",
            (recent,))
        very_old = store.add_memory("very old, other cat", category="notes")
        store.conn.execute(
            "UPDATE memories SET created_at = '2026-08-01 00:00:00' WHERE id = ?",
            (very_old,))
        store.conn.commit()
        report = store.purge_expired(now="2026-12-01 12:00:00", policy=policy)
        assert report["memories"] == 2
        texts = [m["text"] for m in store.list_memories()]
        assert texts == ["recent"]
    finally:
        store.close()


def test_retention_policy_defaults_and_validation():
    """182: policy loading merges defaults and rejects bad values
    instead of crashing or inventing a policy."""
    from peter.privacy import DEFAULT_RETENTION_POLICY, load_retention_policy

    assert load_retention_policy(None) == DEFAULT_RETENTION_POLICY
    assert load_retention_policy({}) == DEFAULT_RETENTION_POLICY
    policy = load_retention_policy({
        "memories_max_age_days": -5,
        "memories_ttl_days": {"general": "soon"},
        "purge_interval_hours": 0,
        "unknown_key": True,
    })
    assert policy["memories_max_age_days"] is None  # negative rejected
    assert policy["memories_ttl_days"] == {}  # non-int TTL rejected
    assert policy["purge_interval_hours"] == DEFAULT_RETENTION_POLICY["purge_interval_hours"]
    assert "unknown_key" not in policy
    policy = load_retention_policy({"memories_max_age_days": 30,
                                    "purge_on_exit": True})
    assert policy["memories_max_age_days"] == 30
    assert policy["purge_on_exit"] is True


def test_retention_purge_scheduled_job(tmp_path):
    """182: a scheduled retention purge runs via the maintenance
    runner and reschedules itself."""
    from peter.privacy import load_retention_policy
    from peter.reliability import (run_due_maintenance_jobs,
                                   schedule_retention_purge)

    store = PeterStore(str(tmp_path / "peter.db"))
    try:
        store.add_memory("old secret", category="general",
                         expires_at="2026-11-01 00:00:00")
        store.add_memory("still live", category="general")
        policy = load_retention_policy({"purge_interval_hours": 24})
        schedule_retention_purge(store, policy=policy,
                                 now="2026-12-01 12:00:00")
        ran = run_due_maintenance_jobs(store, now="2026-12-01 12:00:00")
        assert [r["name"] for r in ran] == ["retention-purge"]
        assert ran[0]["outcome"] == "done"
        assert ran[0]["purged"]["memories"] == 1
        assert [m["text"] for m in store.list_memories()] == ["still live"]
    finally:
        store.close()


def test_db_purge_cli(monkeypatch, tmp_path, capsys):
    """182: `main.py db purge` enforces expiry and prints the counts."""
    from main import main

    profile = _isolate(monkeypatch, tmp_path)
    db_path = _seed_store(profile)
    store = PeterStore(db_path)
    store.add_memory("old secret", category="general",
                     expires_at="2026-11-01 00:00:00")
    store.close()
    assert main(["db", "purge"]) == 0
    out = capsys.readouterr().out
    assert "1" in out
    store = PeterStore(db_path)
    try:
        assert all(m["text"] != "old secret" for m in store.list_memories())
    finally:
        store.close()


# ----------------------------------------------------------------------
# Coordinator close-out: mid-session maintenance dispatch (items 174/175)
# ----------------------------------------------------------------------

def test_assistant_scheduler_executes_due_maintenance_jobs(tmp_path, monkeypatch) -> None:
    """A backup job that comes due mid-session must EXECUTE via
    ``Assistant._fire_due_schedules`` — not be eaten by the
    reminder-only ``run_due`` handler, which marks jobs ``"done"``
    without running them.

    Regression test for the dispatch hook in
    ``peter/assistant.py::_fire_due_schedules``: without it, the job
    below would be marked done and no backup would exist.
    """
    import time

    from peter.assistant import Assistant
    from peter.backup import BACKUP_JOB_NAME, schedule_backup_job
    from peter.config import Config

    _isolate(monkeypatch, tmp_path)  # profile + DB pointed at tmp
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    try:
        store = assistant.store
        assert store is not None
        store.add_memory("backup me", category="test")
        backups_root = tmp_path / "backups"
        schedule_backup_job(store, backup_root=str(backups_root))
        before = time.strftime("%Y-%m-%d %H:%M:%S")
        assistant._fire_due_schedules()
        # The backup actually landed (a peter-backup-* dir with peter.db).
        made = [d for d in backups_root.iterdir()
                if d.is_dir() and (d / "peter.db").exists()] if backups_root.exists() else []
        assert made, "no backup was created by the scheduler firing"
        # The job was rescheduled into the future, not merely done.
        pending = [j for j in store.due_jobs("9999-12-31 23:59:59")
                   if j["name"] == BACKUP_JOB_NAME
                   and j["status"] == "pending"]
        assert pending, "backup job is not pending after firing"
        assert pending[0]["run_at"] > before
    finally:
        assistant.stop_requested = True
        if assistant.store is not None:
            assistant.store.close()
