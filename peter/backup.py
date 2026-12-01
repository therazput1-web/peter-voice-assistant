"""Backup and recovery for the local store + profile (Phase 8, 3F.42).

Peter's state lives in two places: ``peter.db`` (memories, expenses,
deadlines, goals, reminders, feedback, failures, audit log) and the
local profile directory (``config.json``, ``knowledge.json`` — both
local-only, never in the repo). This module snapshots both into a
timestamped directory with a SHA-256 manifest, verifies a snapshot
before trusting it, and restores only after verification passes.

Rules:
- A backup never includes anything outside the store + profile
  (no ``~/.peter/models/``, no logs, no traces).
- A restore never runs on an unverified backup: hashes are
  recomputed and a mismatch refuses the restore outright.
- Restoring replaces the live database file. The caller is told to
  stop Peter first; the function itself refuses when the database
  file is open is not detectable portably, so the CLI prints the
  warning and requires ``--confirm``.
- The device encryption key (DECISION 1, ``memory_encryption.key``)
  is NEVER backed up: the profile copy is an allow-list
  (``PROFILE_FILES``) that deliberately does not contain it, and
  ``create_backup`` asserts it was not copied. A backup must never
  be a second copy of the key — if the key file is lost, encrypted
  exports made with it are unrecoverable by design.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time

from .store import DEVICE_KEY_FILENAME

#: Profile files that are part of a backup (only when present).
#: DECISION 1: the device encryption key file is deliberately NOT
#: in this allow-list — it is never backed up, never synced, and
#: never leaves the device (see the module docstring).
PROFILE_FILES = ("config.json", "knowledge.json")

#: Database sidecar files copied alongside peter.db when present.
DB_SIDECARS = ("-wal", "-shm")


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def create_backup(db_path: str, dest_root: str,
                  profile_dir: str | None = None) -> dict:
    """Snapshot the store (+ profile files) into a new directory.

    Returns ``{"path", "files": [relative names], "manifest": ...}``.
    Raises FileNotFoundError when the database does not exist.
    """
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"database not found: {db_path}")
    dest = os.path.join(dest_root, f"peter-backup-{_stamp()}")
    # Two backups in the same second must not collide.
    suffix = 2
    while os.path.exists(dest):
        dest = os.path.join(dest_root, f"peter-backup-{_stamp()}-{suffix}")
        suffix += 1
    os.makedirs(dest, exist_ok=False)
    files: dict[str, str] = {}

    def _copy(src: str, name: str) -> None:
        shutil.copy2(src, os.path.join(dest, name))
        files[name] = _sha256(os.path.join(dest, name))

    _copy(db_path, "peter.db")
    for suffix in DB_SIDECARS:
        sidecar = db_path + suffix
        if os.path.exists(sidecar):
            _copy(sidecar, "peter.db" + suffix)
    if profile_dir:
        for name in PROFILE_FILES:
            src = os.path.join(profile_dir, name)
            if os.path.exists(src):
                _copy(src, name)
    # DECISION 1: the device encryption key must never land in a
    # backup. The allow-list above already excludes it; this is
    # the explicit guard so a future edit to PROFILE_FILES cannot
    # silently start copying it.
    assert DEVICE_KEY_FILENAME not in files, (
        "device encryption key must never be backed up")
    manifest = {
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "files": files,
        "note": "Peter backup. Restore only with `main.py backup restore`.",
    }
    with open(os.path.join(dest, "manifest.json"), "w",
              encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
    return {"path": dest, "files": sorted(files), "manifest": manifest}


def verify_backup(backup_dir: str) -> dict:
    """Recompute every hash in the manifest. Returns
    ``{"ok": bool, "problems": [...], "files": [...]}``."""
    manifest_path = os.path.join(backup_dir, "manifest.json")
    try:
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": [f"cannot read manifest: {exc}"],
                "files": []}
    problems: list[str] = []
    files = manifest.get("files") or {}
    if "peter.db" not in files:
        problems.append("manifest has no peter.db entry")
    for name, expected in files.items():
        path = os.path.join(backup_dir, name)
        if not os.path.exists(path):
            problems.append(f"missing file: {name}")
            continue
        if _sha256(path) != expected:
            problems.append(f"hash mismatch: {name}")
    return {"ok": not problems, "problems": problems,
            "files": sorted(files)}


def restore_backup(backup_dir: str, db_path: str,
                   profile_dir: str | None = None) -> dict:
    """Restore a verified backup over the live store + profile.

    Verification runs first and a failed verification refuses the
    restore — nothing is copied. On success the live files are
    replaced and ``{"restored": [...]}`` is returned.
    """
    check = verify_backup(backup_dir)
    if not check["ok"]:
        raise ValueError(
            "backup verification failed: " + "; ".join(check["problems"]))
    restored: list[str] = []
    parent = os.path.dirname(db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    for suffix in ("",) + DB_SIDECARS:
        src = os.path.join(backup_dir, "peter.db" + suffix)
        if os.path.exists(src):
            shutil.copy2(src, db_path + suffix)
            restored.append("peter.db" + suffix)
    if profile_dir:
        os.makedirs(profile_dir, exist_ok=True)
        for name in PROFILE_FILES:
            src = os.path.join(backup_dir, name)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(profile_dir, name))
                restored.append(name)
    return {"restored": restored, "path": backup_dir}


def list_backups(dest_root: str) -> list[dict]:
    """Backup directories under ``dest_root``, newest first. A
    directory only counts when it has a readable manifest."""
    if not os.path.isdir(dest_root):
        return []
    found: list[dict] = []
    for name in sorted(os.listdir(dest_root)):
        path = os.path.join(dest_root, name)
        if not os.path.isdir(path) or not name.startswith("peter-backup-"):
            continue
        check = verify_backup(path)
        found.append({"path": path, "name": name,
                      "ok": check["ok"], "files": check["files"],
                      "problems": check["problems"]})
    return sorted(found, key=lambda row: row["name"], reverse=True)


def default_backup_root() -> str:
    return os.path.expanduser("~/.peter/backups")


# ----------------------------------------------------------------------
# Scheduled backups (PETER 4.1 P9 item 175)
# ----------------------------------------------------------------------

#: DurableScheduler job name for the recurring backup.
BACKUP_JOB_NAME = "backup"
#: Default hours between scheduled backups.
DEFAULT_BACKUP_INTERVAL_HOURS = 24


def load_backup_schedule(config: dict | None) -> dict:
    """Merge a ``"backup"`` config dict over the schedule defaults.

    ``{"enabled": True, "interval_hours": 24}`` by default: scheduled
    backups are on, once a day. ``interval_hours`` must be a positive
    number (int or float); anything else falls back to 24. Unknown
    keys are ignored.
    """
    schedule = {"enabled": True,
                "interval_hours": DEFAULT_BACKUP_INTERVAL_HOURS}
    if not isinstance(config, dict):
        return schedule
    raw = config.get("backup", config) if isinstance(config, dict) else {}
    if not isinstance(raw, dict):
        return schedule
    if isinstance(raw.get("enabled"), bool):
        schedule["enabled"] = raw["enabled"]
    interval = raw.get("interval_hours")
    if isinstance(interval, (int, float)) and not isinstance(interval, bool) \
            and interval > 0:
        schedule["interval_hours"] = interval
    return schedule


def backup_schedule_for_profile(profile_dir: str) -> dict:
    """Backup schedule from the profile's ``config.json`` (defaults
    when the file is missing or broken — never a crash)."""
    path = os.path.join(profile_dir, "config.json")
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return load_backup_schedule(None)
    return load_backup_schedule(data if isinstance(data, dict) else None)


def _next_run_at(now_s: str, interval_hours: float) -> str:
    """``now_s`` + ``interval_hours``, as ``"YYYY-MM-DD HH:MM:SS"``."""
    import datetime as _dt

    now_dt = _dt.datetime.strptime(now_s, "%Y-%m-%d %H:%M:%S")
    return (now_dt + _dt.timedelta(hours=interval_hours)).strftime(
        "%Y-%m-%d %H:%M:%S")


def schedule_backup_job(store, interval_hours: float = DEFAULT_BACKUP_INTERVAL_HOURS,
                        backup_root: str | None = None,
                        now: str | None = None) -> dict:
    """Register the recurring backup as a DurableScheduler job.

    The first run is due immediately (``run_at`` = ``now``), so the
    first scheduled backup lands on the next maintenance run; later
    runs are ``interval_hours`` apart (see
    :func:`peter.reliability.run_due_maintenance_jobs`). Idempotent:
    when a pending ``"backup"`` job already exists, it is returned
    unchanged instead of stacking up a second one. Returns
    ``{"job_id", "name", "run_at", "interval_hours", "backup_root"}``.
    """
    from .scheduler import DurableScheduler

    now_s = now or time.strftime("%Y-%m-%d %H:%M:%S")
    for job in store.due_jobs("9999-12-31 23:59:59"):
        if job["name"] == BACKUP_JOB_NAME and job["status"] == "pending":
            payload = json.loads(job.get("payload") or "{}")
            return {"job_id": job["id"], "name": BACKUP_JOB_NAME,
                    "run_at": job["run_at"],
                    "interval_hours": payload.get(
                        "interval_hours", interval_hours),
                    "backup_root": payload.get("backup_root", backup_root)}
    job_id = DurableScheduler(store).schedule(
        BACKUP_JOB_NAME, now_s,
        {"kind": BACKUP_JOB_NAME, "interval_hours": interval_hours,
         "backup_root": backup_root})
    return {"job_id": job_id, "name": BACKUP_JOB_NAME, "run_at": now_s,
            "interval_hours": interval_hours, "backup_root": backup_root}


def run_backup_job(store, backup_root: str | None = None) -> dict:
    """Run one scheduled backup now; returns the ``create_backup``
    result. The WAL is checkpointed first so the ``.db`` file alone
    is a complete copy. Raises FileNotFoundError when there is no
    database yet and OSError when the destination cannot be written
    — the maintenance runner marks the job failed on those.
    """
    from .knowledge import profile_dir as _profile_dir

    root = backup_root or default_backup_root()
    try:
        store.checkpoint("TRUNCATE")
    except Exception:
        pass  # a checkpoint failure must not block the backup itself
    return create_backup(store.db_path, root,
                         profile_dir=_profile_dir())
