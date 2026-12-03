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

Encrypted backups (PETER 5.0 Phase 6, item 6.3): ``create_backup``
takes ``encrypted=True`` to seal every file in the snapshot with
the device key (same envelope construction as memory exports —
HMAC-SHA256 keystream XOR + HMAC tag, NOT AES), each file marked
by its ``peter-backup-encrypted-v1`` format and the manifest by
``"encrypted": true``.

ENCRYPTED is the default since PETER 6.0 Phase 2 (G1/G7, ADR
0014): backups follow the live store, which is itself a sealed
envelope — a backup of it must not silently drop back to
plaintext. Pass ``encrypted=False`` only when you explicitly
want a plaintext copy. The ONE deliberate exception is the wipe
(``peter/routine.py``): it takes its pre-wipe backup plaintext
on purpose, because the wipe then deletes the device key — an
encrypted pre-wipe backup would be unrecoverable, and the
safety-net backup would be no safety net at all. A plaintext
backup holds the DECRYPTED live-store bytes (see
:func:`create_backup`), so it stays restorable after a key
loss; the G6 warning about it names its exact path.

Encrypted backups are verified (hashes AND integrity tags) and
restored (decrypted) by the same functions, which pick the
current or the preserved previous key generation from each
file's envelope. A passphrase-encrypted backup needs its
passphrase at verify/restore time.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import time
from typing import Any

log = logging.getLogger(__name__)

from .store import (
    DEVICE_KEY_FILENAME,
    LIVE_DB_SUFFIX,
    current_key_generation,
    current_live_db_bytes,
    decrypt_bytes_envelope,
    encrypt_bytes_envelope,
    key_directory_for_db,
    load_device_key_if_present,
)

#: Profile files that are part of a backup (only when present).
#: DECISION 1: the device encryption key file is deliberately NOT
#: in this allow-list — it is never backed up, never synced, and
#: never leaves the device (see the module docstring).
PROFILE_FILES = ("config.json", "knowledge.json")

#: Encrypted-backup envelope format marker (item 6.3). Every file
#: of an encrypted backup is a JSON envelope with this format; the
#: manifest carries ``"encrypted": true``. A plaintext backup has
#: neither, so the two are always distinguishable.
_ENCRYPTED_BACKUP_FORMAT = "peter-backup-encrypted-v1"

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
                  profile_dir: str | None = None, *,
                  encrypted: bool = True,
                  directory: str | None = None,
                  passphrase: str | None = None) -> dict:
    """Snapshot the store (+ profile files) into a new directory.

    Returns ``{"path", "files": [relative names], "manifest": ...,
    "encrypted": bool}``. Raises FileNotFoundError when the
    database does not exist, and ValueError when a sealed live
    store cannot be decrypted (missing device key — a backup
    cannot be made of data it cannot open).

    The database bytes written into the snapshot are the
    DECRYPTED live-store bytes
    (:func:`peter.store.current_live_db_bytes`): a sealed live
    store is opened first, so a plaintext backup is a true
    plaintext copy of the live store's contents (restorable
    without the key — the wipe's safety net depends on this),
    and an encrypted backup seals those same bytes once, with
    one envelope layer instead of two. When the store is open
    and holds uncheckpointed writes, the working file is
    checkpointed first so the backup sees everything committed
    so far. WAL sidecars are only copied for a plaintext
    database: a sealed store has no sidecars of its own (the
    working file's sidecars belong to the open store, and the
    sealed file is complete by construction — a backup is taken
    after a checkpoint).

    ``encrypted`` (item 6.3, default True since PETER 6.0 Phase 2,
    G7) seals every file in the snapshot with the device key
    (``directory`` overrides the profile dir the key is loaded
    from, mainly for tests) — same envelope construction as
    memory exports, each file marked
    ``peter-backup-encrypted-v1`` and the manifest marked
    ``"encrypted": true``. Pass a ``passphrase`` to seal with that
    instead (never stored, never logged); the restore then needs
    the same passphrase. Pass ``encrypted=False`` only when you
    explicitly want a plaintext copy — the wipe does exactly
    that, because it deletes the key right after the backup. The
    key file itself is never included (see the assert below).
    """
    # The sealed file may not exist yet when the store is open and
    # never checkpointed (only the working file does) — so the
    # not-found check covers both files, before the destination
    # directory is created.
    if not os.path.exists(db_path) and not os.path.exists(
            db_path + LIVE_DB_SUFFIX):
        raise FileNotFoundError(f"database not found: {db_path}")
    dest = os.path.join(dest_root, f"peter-backup-{_stamp()}")
    # Two backups in the same second must not collide.
    suffix = 2
    while os.path.exists(dest):
        dest = os.path.join(dest_root, f"peter-backup-{_stamp()}-{suffix}")
        suffix += 1
    os.makedirs(dest, exist_ok=False)
    files: dict[str, str] = {}
    # The key directory is resolved once and used for BOTH the
    # decrypt step and the seal step, so the two can never
    # disagree: an explicit ``directory`` wins, else the profile
    # dir the profile files come from, else the live store's own
    # key resolution (see ``peter.store.key_directory_for_db``).
    key_directory = key_directory_for_db(
        db_path, directory or profile_dir)

    def _copy(src: str, name: str) -> None:
        shutil.copy2(src, os.path.join(dest, name))
        files[name] = _sha256(os.path.join(dest, name))

    def _write_bytes(data: bytes, name: str) -> None:
        path = os.path.join(dest, name)
        with open(path, "wb") as handle:
            handle.write(data)
        files[name] = _sha256(path)

    # The live store's bytes, decrypted when sealed (see the
    # docstring). A missing key raises ValueError here — a
    # backup of data Peter cannot open would be useless. When
    # the store is open and holds uncheckpointed writes, the
    # working file is checkpointed first so the backup sees
    # everything committed so far.
    db_bytes, source = current_live_db_bytes(
        db_path, key_directory=key_directory)
    _write_bytes(db_bytes, "peter.db")
    if source == "plaintext":
        # Only a plaintext database has WAL sidecars of its own:
        # a sealed store has none, and a working file's sidecars
        # are empty after the checkpoint above.
        for sidecar_suffix in DB_SIDECARS:
            sidecar = db_path + sidecar_suffix
            if os.path.exists(sidecar):
                _copy(sidecar, "peter.db" + sidecar_suffix)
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
        "encrypted": False,
        "note": "Peter backup. Restore only with `main.py backup restore`.",
    }
    if encrypted:
        # Seal every snapshotted file in place; the manifest then
        # hashes the SEALED bytes, so verify_backup works unchanged
        # on the stored files, and the marker is unambiguous.
        # ``key_directory`` is the one resolved above — the same
        # key that decrypted the live store — so the seal and the
        # decrypt can never disagree about which key sealed what.
        for name in list(files):
            path = os.path.join(dest, name)
            with open(path, "rb") as handle:
                data = handle.read()
            envelope = encrypt_bytes_envelope(
                data, directory=key_directory, passphrase=passphrase,
                format_marker=_ENCRYPTED_BACKUP_FORMAT)
            with open(path, "w", encoding="utf-8") as out_handle:
                json.dump(envelope, out_handle, indent=2)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            files[name] = _sha256(path)
        manifest["encrypted"] = True
        manifest["key_source"] = (
            "passphrase" if passphrase is not None else "device")
        if passphrase is None:
            manifest["key_generation"] = current_key_generation(
                key_directory)
        manifest["note"] = (
            "Peter backup (encrypted). Restore only with "
            "`main.py backup restore` — it needs the device key "
            "(or the passphrase) that sealed it.")
    with open(os.path.join(dest, "manifest.json"), "w",
              encoding="utf-8") as manifest_handle:
        json.dump(manifest, manifest_handle, indent=2)
    return {"path": dest, "files": sorted(files), "manifest": manifest,
            "encrypted": encrypted}


def verify_backup(backup_dir: str, *, directory: str | None = None,
                  passphrase: str | None = None) -> dict:
    """Recompute every hash in the manifest. Returns
    ``{"ok": bool, "problems": [...], "files": [...],
    "encrypted": bool}``.

    For an encrypted backup the integrity tag of every file is
    ALSO verified (the envelope's key generation picks the current
    or the preserved previous device key), so a backup sealed
    with a key this device no longer has fails verification
    instead of failing at restore time. ``directory`` overrides
    the profile dir the device key is loaded from (mainly for
    tests); a passphrase-sealed backup needs its ``passphrase``.
    Verification NEVER creates a device key — a missing key is
    reported as a problem. A hash mismatch already fails the
    backup before any tag is checked.
    """
    manifest_path = os.path.join(backup_dir, "manifest.json")
    try:
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": [f"cannot read manifest: {exc}"],
                "files": [], "encrypted": False}
    problems: list[str] = []
    files = manifest.get("files") or {}
    encrypted = bool(manifest.get("encrypted"))
    if "peter.db" not in files:
        problems.append("manifest has no peter.db entry")
    for name, expected in files.items():
        path = os.path.join(backup_dir, name)
        if not os.path.exists(path):
            problems.append(f"missing file: {name}")
            continue
        if _sha256(path) != expected:
            problems.append(f"hash mismatch: {name}")
    if encrypted and not problems:
        # One pre-check, so a missing key is one problem, not one
        # per file — and so the per-file loop never mints a key.
        key_source = manifest.get("key_source", "device")
        blocked: str | None = None
        if key_source == "passphrase" and not passphrase:
            blocked = ("cannot verify encrypted contents: this "
                       "backup was sealed with a passphrase")
        elif key_source == "device" and passphrase is not None:
            blocked = ("cannot verify encrypted contents: this "
                       "backup was sealed with the device key — "
                       "verify it without a passphrase")
        elif key_source == "device":
            try:
                if load_device_key_if_present(
                        directory) is None:
                    blocked = ("cannot verify encrypted contents: "
                               "device key is missing")
            except ValueError as exc:
                blocked = ("cannot verify encrypted contents: "
                           f"{exc}")
        if blocked is not None:
            problems.append(blocked)
        else:
            for name in files:
                path = os.path.join(backup_dir, name)
                try:
                    with open(path, encoding="utf-8") as handle:
                        envelope = json.load(handle)
                except (OSError, ValueError):
                    problems.append(
                        f"not a readable encrypted file: {name}")
                    continue
                try:
                    decrypt_bytes_envelope(
                        envelope, directory=directory,
                        passphrase=passphrase,
                        format_marker=_ENCRYPTED_BACKUP_FORMAT,
                        format_error=(
                            f"not an encrypted Peter backup file: {name}"),
                        field_error=(
                            "corrupt encrypted backup: missing or "
                            f"malformed envelope fields ({name})"),
                        integrity_error=(
                            "wrong key or corrupted backup: "
                            "integrity check failed — nothing was "
                            f"restored ({name})"))
                except ValueError as exc:
                    problems.append(str(exc))
    return {"ok": not problems, "problems": problems,
            "files": sorted(files), "encrypted": encrypted}


def restore_backup(backup_dir: str, db_path: str,
                   profile_dir: str | None = None, *,
                   directory: str | None = None,
                   passphrase: str | None = None) -> dict:
    """Restore a verified backup over the live store + profile.

    Verification runs first and a failed verification refuses the
    restore — nothing is copied. On success the live files are
    replaced and ``{"restored": [...], "encrypted": bool}`` is
    returned. An encrypted backup is decrypted file by file (the
    envelope's key generation picks the current or the preserved
    previous device key); a passphrase-sealed backup needs its
    ``passphrase``. ``directory`` overrides the profile dir the
    device key is loaded from (mainly for tests); by default the
    key comes from the standard profile dir — NOT from
    ``profile_dir``, which is only where the restored profile
    files land. Restoring never creates a device key.
    """
    # The key lives in the profile dir — NOT in the restore target
    # (``profile_dir`` is where the restored profile files LAND,
    # which in tests is a fresh directory with no key). So the key
    # directory is only the caller's explicit ``directory``; when
    # it is None the standard profile dir applies, and verification
    # must look in the same place the decryption does.
    check = verify_backup(backup_dir, directory=directory,
                          passphrase=passphrase)
    if not check["ok"]:
        raise ValueError(
            "backup verification failed: " + "; ".join(check["problems"]))
    encrypted = check["encrypted"]
    restored: list[str] = []
    parent = os.path.dirname(db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    def _restore_file(name: str, dest: str) -> None:
        src = os.path.join(backup_dir, name)
        if encrypted:
            with open(src, encoding="utf-8") as handle:
                envelope = json.load(handle)
            data = decrypt_bytes_envelope(
                envelope, directory=directory,
                passphrase=passphrase,
                format_marker=_ENCRYPTED_BACKUP_FORMAT,
                format_error=f"not an encrypted Peter backup file: {name}",
                field_error=("corrupt encrypted backup: missing or "
                             f"malformed envelope fields ({name})"),
                integrity_error=("wrong key or corrupted backup: "
                                 "integrity check failed — nothing "
                                 f"was restored ({name})"))
            with open(dest, "wb") as handle:
                handle.write(data)
        else:
            shutil.copy2(src, dest)

    for suffix in ("",) + DB_SIDECARS:
        src = os.path.join(backup_dir, "peter.db" + suffix)
        if os.path.exists(src):
            _restore_file("peter.db" + suffix, db_path + suffix)
            restored.append("peter.db" + suffix)
    if profile_dir:
        os.makedirs(profile_dir, exist_ok=True)
        for name in PROFILE_FILES:
            src = os.path.join(backup_dir, name)
            if os.path.exists(src):
                _restore_file(name, os.path.join(profile_dir, name))
                restored.append(name)
    return {"restored": restored, "path": backup_dir,
            "encrypted": encrypted}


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
                      "encrypted": check["encrypted"],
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

    ``{"enabled": True, "interval_hours": 24, "encrypted": True}``
    by default: scheduled backups are on, once a day, ENCRYPTED
    (PETER 6.0 Phase 2, G7 — backups follow the live store).
    ``interval_hours`` must be a positive number (int or float);
    anything else falls back to 24. Unknown keys are ignored.
    ``"encrypted": false`` in the config opts scheduled backups
    back out to plaintext — the only caller that needs that is
    the wipe, which takes its pre-wipe backup through
    :func:`create_backup` directly, not through the schedule.
    """
    schedule: dict[str, Any] = {"enabled": True,
                               "interval_hours": DEFAULT_BACKUP_INTERVAL_HOURS,
                               "encrypted": True}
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
    if isinstance(raw.get("encrypted"), bool):
        schedule["encrypted"] = raw["encrypted"]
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
                        encrypted: bool = True,
                        now: str | None = None) -> dict:
    """Register the recurring backup as a DurableScheduler job.

    The first run is due immediately (``run_at`` = ``now``), so the
    first scheduled backup lands on the next maintenance run; later
    runs are ``interval_hours`` apart (see
    :func:`peter.reliability.run_due_maintenance_jobs`). Idempotent:
    when a pending ``"backup"`` job already exists, it is returned
    unchanged instead of stacking up a second one. ``encrypted``
    (item 6.3, True by default since PETER 6.0 Phase 2, G7)
    seals scheduled backups with the device key; it is carried in
    the job payload so the maintenance runner applies it.
    Returns ``{"job_id", "name", "run_at", "interval_hours",
    "backup_root", "encrypted"}``.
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
                    "backup_root": payload.get("backup_root", backup_root),
                    "encrypted": payload.get("encrypted", encrypted)}
    job_id = DurableScheduler(store).schedule(
        BACKUP_JOB_NAME, now_s,
        {"kind": BACKUP_JOB_NAME, "interval_hours": interval_hours,
         "backup_root": backup_root, "encrypted": bool(encrypted)})
    return {"job_id": job_id, "name": BACKUP_JOB_NAME, "run_at": now_s,
            "interval_hours": interval_hours, "backup_root": backup_root,
            "encrypted": bool(encrypted)}


def run_backup_job(store, backup_root: str | None = None,
                   *, encrypted: bool = True) -> dict:
    """Run one scheduled backup now; returns the ``create_backup``
    result. The WAL is checkpointed first so the sealed store is
    refreshed and the ``.db`` file alone is a complete copy.
    ``encrypted`` (item 6.3, True by default since PETER 6.0
    Phase 2, G7) seals the backup with the device key. Raises
    FileNotFoundError when there is no database yet and OSError
    when the destination cannot be written — the maintenance
    runner marks the job failed on those. A checkpoint failure
    that is a plain SQLite error does not block the backup (the
    sealed file may be one checkpoint stale, as before); a
    checkpoint that fails to SEAL (ValueError — the live store
    cannot be sealed) propagates, so the job fails instead of
    backing up a stale sealed file as if it were current.
    """
    from .knowledge import profile_dir as _profile_dir

    root = backup_root or default_backup_root()
    profile = _profile_dir()
    try:
        store.checkpoint("TRUNCATE")
    except sqlite3.Error:
        log.debug("pre-backup checkpoint failed; continuing with backup",
                  exc_info=True)
        # a WAL checkpoint failure must not block the backup itself
    return create_backup(store.db_path, root,
                         profile_dir=profile, encrypted=encrypted,
                         directory=profile)
