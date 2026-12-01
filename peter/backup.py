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
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time

#: Profile files that are part of a backup (only when present).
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
