"""Routine learning v1 + data inventory (v3.6.0, A9).

No machine learning, no model: routine learning here is *counting*.
Peter already logs every command to ``history.json``; this module
counts which commands the user runs, per hour-of-day and day-of-week,
and returns the top patterns ("You usually ask for the weather at
7 am on weekdays"). The patterns live in a local-only file
(``routine_patterns.json``) and only exist when the user opts in —
learning is OFF until he says "learn my routine".

Privacy rules (enforced here, not just documented):
- History only. Never SMS bodies, message content, or anything the
  user did not ask Peter to do.
- The user can see the patterns ("what have you learned about my
  routine?") and delete them ("forget my routine").
- The wipe ("delete everything you know about me") deletes local
  data files only — never code, never the repo.
"""

from __future__ import annotations

import collections
import datetime
import json
import os
import shutil

ROUTINE_PATTERNS_FILE = "routine_patterns.json"
ROUTINE_LEARNING_FILE = "routine_learning.json"

#: Local-only data files Peter keeps, and what each one holds — the
#: answer to "what data do you keep about me?". Files that do not
#: exist yet are listed as "not created yet", never invented.
DATA_INVENTORY = [
    ("memory.json", "facts you taught Peter ('remember that ...')"),
    ("history.json", "your recent commands, with the time"),
    ("notes.txt", "notes you asked Peter to take"),
    ("schedules.json", "your daily reminders"),
    ("alarms.json", "your daily recurring alarms"),
    ("expenses.json", "expenses you recorded by voice"),
    ("habits.json", "habits you track, with streaks"),
    ("deadlines.json", "assignment deadlines and your exam date"),
    ("timetable.json", "your college timetable (you fill it in)"),
    ("routine_patterns.json", "routine patterns Peter learned (opt-in only)"),
    ("contacts.json", "contacts you saved for 'call mom'"),
    ("payees.json", "UPI payees you saved (names + UPI IDs)"),
    ("study.json", "completed Pomodoro sessions per day"),
    ("emergency_contact.json", "your SOS contact (name + number)"),
    ("my_train.json", "your saved train PNR / train number"),
    ("voiceprint.json", "your voice embedding (numbers only, no audio)"),
    ("peter-sync.json", "the sync file you move between devices"),
]

#: Data files the wipe deletes. Code, config examples and the repo
#: itself are never touched. ``notes.txt`` and ``timetable.json``
#: are deliberately NOT here: they are documents the user wrote himself
#: (notes he dictated, classes he typed in) — the wipe deletes what
#: Peter *learned or recorded about him*, not his own documents.
WIPE_FILES = [
    "memory.json",
    "history.json",
    "schedules.json",
    "alarms.json",
    "expenses.json",
    "habits.json",
    "deadlines.json",
    "routine_patterns.json",
    "routine_learning.json",
    "contacts.json",
    "payees.json",
    "study.json",
    "emergency_contact.json",
    "my_train.json",
    "voiceprint.json",
    "peter-sync.json",
]


def _parse_time(entry_time: str):
    """("2026-11-30 07:05") -> datetime, or None when unparseable."""
    try:
        return datetime.datetime.strptime(entry_time, "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None


def learn_routines(history: list, top_n: int = 3) -> list[dict]:
    """Top ``top_n`` (weekday, hour, command) patterns in ``history``.

    ``history`` is the list from ``history.json`` ({"time": ...,
    "command": ...}). Commands are grouped by their first two words
    ("weather in" / "kharcha 100" is noise — the *intent* is what
    repeats), counted per hour-of-day and day-of-week, and ranked by
    count. Returns [{"weekday": "Monday", "hour": 7, "command":
    "weather in", "count": 5}, ...]. Empty when there is no history.
    """
    counts: collections.Counter = collections.Counter()
    for entry in history or []:
        if not isinstance(entry, dict):
            continue
        when = _parse_time(entry.get("time", ""))
        command = (entry.get("command") or "").strip().lower()
        if when is None or not command:
            continue
        words = command.split()
        intent = " ".join(words[:2])
        counts[(when.strftime("%A"), when.hour, intent)] += 1
    patterns = [
        {
            "weekday": weekday,
            "hour": hour,
            "command": intent,
            "count": count,
        }
        for (weekday, hour, intent), count in counts.most_common(top_n)
    ]
    return patterns


def format_patterns(patterns: list[dict]) -> str:
    """One spoken line per pattern, e.g. "weather in — Mondays, 7 am (5 times)"."""
    if not patterns:
        return ""
    lines = []
    for pattern in patterns:
        hour = pattern["hour"]
        am_pm = "am" if hour < 12 else "pm"
        hour12 = hour % 12 or 12
        lines.append(
            f"{pattern['command']} — {pattern['weekday']}s, "
            f"{hour12} {am_pm} ({pattern['count']} times)"
        )
    return "; ".join(lines)


def load_patterns(path: str) -> list[dict]:
    """Patterns from ``path`` ([]) when missing or broken."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def save_patterns(path: str, patterns: list[dict]) -> bool:
    """Write patterns to ``path`` (0600 — local-only data)."""
    from .privacy import write_private_json

    return write_private_json(path, patterns)


def learning_opted_in(path: str) -> bool:
    """True when the user has said "learn my routine"."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    return bool(isinstance(data, dict) and data.get("enabled"))


def set_learning_opt_in(path: str, enabled: bool) -> bool:
    """Record the opt-in choice (0600 — local-only data)."""
    from .privacy import write_private_json

    return write_private_json(path, {"enabled": bool(enabled)})


def data_inventory(project_root: str) -> list[dict]:
    """What Peter keeps: [{"file": ..., "holds": ..., "exists": bool}]."""
    out = []
    for name, holds in DATA_INVENTORY:
        out.append(
            {
                "file": name,
                "holds": holds,
                "exists": os.path.isfile(os.path.join(project_root, name)),
            }
        )
    return out


#: Files inside the profile directory that a wipe deliberately
#: KEEPS: documents the user wrote himself (his own notes, classes
#: he typed in) — the wipe deletes what Peter *learned or recorded
#: about him*, not his own documents. Same rule as the project-root
#: wipe below (``notes.txt`` / ``timetable.json`` are not in
#: :data:`WIPE_FILES` for the same reason).
WIPE_KEEP_FILES = frozenset({"notes.txt", "timetable.json"})


def _is_within(path: str, root: str) -> bool:
    """True when ``path`` resolves inside ``root`` (no ``..`` escape,
    no symlink escape — ``realpath`` resolves both)."""
    try:
        real_path = os.path.realpath(path)
        real_root = os.path.realpath(root)
    except OSError:
        return False
    return real_path == real_root or real_path.startswith(real_root + os.sep)


def _safe_profile_dir(profile_dir: str | None) -> str:
    """Resolve the profile dir a wipe may touch, with hard guards.

    Refuses (ValueError) a profile dir that is the filesystem root
    or the user's home directory — deleting "everything under the
    profile dir" there would destroy the machine, not the profile.
    A missing/empty value resolves to the standard profile dir.
    """
    from .knowledge import profile_dir as _default_profile_dir

    resolved = os.path.expanduser(profile_dir) if profile_dir else _default_profile_dir()
    real = os.path.realpath(resolved)
    home = os.path.realpath(os.path.expanduser("~"))
    if real in (os.sep, home):
        raise ValueError(
            f"refusing to wipe profile dir {resolved!r}: it is the "
            "filesystem root or the home directory")
    return resolved


def _default_backup_root_for(profile_dir: str) -> str:
    """Backup root for a wipe: ``<parent of profile dir>/backups``.

    In production the profile dir is ``~/.peter/profile``, so this
    is the standard ``~/.peter/backups``; in tests (``PETER_PROFILE_DIR``
    pointed at a temp dir) it stays inside the temp tree, never the
    real home. Backups live OUTSIDE the profile dir, so a wipe can
    never delete them.
    """
    from .backup import default_backup_root

    if os.environ.get("PETER_PROFILE_DIR"):
        return os.path.join(os.path.dirname(os.path.realpath(profile_dir)),
                            "backups")
    return default_backup_root()


def wipe_data_detailed(project_root: str, profile_dir: str | None = None,
                       *, backup: bool = True,
                       backup_root: str | None = None,
                       delete_backup: bool = False) -> dict:
    """Delete everything Peter knows about the user (item 189).

    Deletes, in order:

    1. A backup is taken first (unless ``backup`` is False): the
       store + profile files are snapshotted into ``backup_root``
       (default: the sibling ``backups`` dir — OUTSIDE the profile
       dir, so the wipe can never destroy it). A backup that cannot
       be taken (no database yet) is recorded, not fatal.
    2. The authoritative store: the sealed ``peter.db`` plus its
       working file (``peter.db.live``) and WAL sidecars,
       resolved from the profile dir. Step 3 below deletes every
       file under the profile dir, so the working file is covered
       there too; it is named here so the store's deletion is
       explicit, not incidental.
    3. Every other regular file directly under the profile dir
       (``knowledge.json``, ``config.json``, ``my_info_private.json``,
       any other ``*.db`` store, …) — except ``notes.txt`` and
       ``timetable.json``, documents the user wrote himself.
    4. The legacy JSON files in :data:`WIPE_FILES` under
       ``project_root`` (the old wipe's scope, unchanged).

    PETER 6.0 Phase 1, G6: the pre-wipe backup is PLAINTEXT and
    lives OUTSIDE the profile dir, so after a wipe a full copy of
    everything just deleted still survives — the wipe alone does
    NOT make the data gone. Two halves, both implemented here:

    (a) WARNING: whenever a backup survives the wipe, the result
        carries ``"warning"`` naming its exact path, so every
        surface that reports the wipe can (and must) tell the user
        the data is NOT fully gone until that backup is deleted.
    (b) ``delete_backup=True`` deletes the backup just taken —
        ONLY when the caller explicitly asks for a full wipe with
        no recovery copy. The default stays backup-first: the
        safety-net backup is never silently deleted. The backup
        dir is removed only when it is a ``peter-backup-*`` dir
        inside the backup root used for this wipe; anything else
        is left alone and reported in ``backup_delete_error``.

    PETER 6.0 Phase 2, G1/G7: backups are ENCRYPTED by default
    now — but the pre-wipe backup is the ONE deliberate
    exception, taken with ``encrypted=False`` on purpose. The
    wipe deletes the device key (see below), so an encrypted
    pre-wipe backup would be unrecoverable and the safety net
    would be no safety net at all. The backup holds the
    DECRYPTED live-store bytes (``create_backup`` decrypts the
    sealed store first), so it stays restorable after the key is
    gone — that is what the G6 warning is warning about.

    The device encryption key (item 6.3, ``memory_encryption.key``)
    IS deleted by a wipe — it is a regular file under the profile
    dir, and so are its previous generation (``.old``), generation
    counter and pending-rotation files. That is deliberate: a wipe
    means "delete everything Peter knows", and the key is part of
    what makes the encrypted copies readable. Consequence, stated
    plainly: after a wipe, encrypted memory exports and encrypted
    backups made with that key are UNRECOVERABLE unless the user
    kept their own copy of the key file (see
    ``docs/encrypted-memory-recovery.md``). The pre-wipe backup
    taken in step 1 stays PLAINTEXT (explicit ``encrypted=False``
    — the Phase 2 exception above), so it remains restorable
    after the key is gone. Restoring it brings the data back; it
    does not bring the key back — a fresh key is generated on
    the next seal, and anything sealed with the wiped key stays
    unrecoverable. The working file (``peter.db.live``) is
    deleted with every other file under the profile dir in
    step 3, together with the sealed store itself.

    Returns ``{"deleted": [names], "backup_path": str | None,
    "backup_error": str | None, "skipped": [names],
    "backup_deleted": bool, "backup_delete_error": str | None,
    "warning": str | None}``. ``deleted``
    names are basenames for profile files and the legacy names for
    project files. Nothing outside ``project_root`` / the profile
    dir is ever removed: every candidate is checked with
    :func:`_is_within` (which resolves symlinks), and anything
    outside is listed in ``skipped``, never deleted. Code, config
    examples and the repo itself are never touched.

    NOTE: a wipe deletes files on disk. An Assistant process holding
    an open store connection still sees its in-memory data until it
    restarts; restart Peter after a wipe for the empty store to take
    effect in-session.
    """
    from .knowledge import profile_dir as _default_profile_dir

    profile = _safe_profile_dir(profile_dir or _default_profile_dir())
    deleted: list[str] = []
    skipped: list[str] = []
    backup_path: str | None = None
    backup_error: str | None = None
    backup_root_used: str | None = None
    backup_deleted = False
    backup_delete_error: str | None = None

    # 1. Backup before wiping (best-effort, never fatal).
    if backup:
        root = backup_root or _default_backup_root_for(profile)
        backup_root_used = root
        db_path = os.path.join(profile, "peter.db")
        if os.path.isfile(db_path):
            try:
                from .backup import create_backup

                # PETER 6.0 Phase 2 (G1/G7): backups are encrypted
                # by default — EXCEPT this one, deliberately. The
                # wipe deletes the device key below, so an
                # encrypted pre-wipe backup would be
                # unrecoverable; the safety net must stay
                # restorable after the key is gone. The backup
                # holds the decrypted live-store bytes.
                result = create_backup(db_path, root,
                                       profile_dir=profile,
                                       encrypted=False)
                backup_path = result["path"]
            except (OSError, ValueError) as exc:
                backup_error = str(exc)

    def _remove(path: str, scope: str, label: str) -> None:
        """Remove ``path`` when it is a regular file inside ``scope``."""
        if not os.path.lexists(path):
            return
        if not _is_within(path, scope):
            skipped.append(label)
            return
        # Never follow a symlink out of the scope: remove the link
        # itself only when it points inside; an outside target is
        # skipped (the link stays, the outside file is untouched).
        if os.path.islink(path) and not _is_within(
                os.path.realpath(path), scope):
            skipped.append(label)
            return
        try:
            if os.path.isfile(path) and not os.path.isdir(path):
                os.remove(path)
                deleted.append(label)
        except OSError:
            skipped.append(label)

    # 2 + 3. The store and every store/file under the profile dir.
    if os.path.isdir(profile):
        try:
            entries = sorted(os.listdir(profile))
        except OSError:
            entries = []
        for name in entries:
            if name in WIPE_KEEP_FILES:
                continue
            path = os.path.join(profile, name)
            if os.path.isdir(path) and not os.path.islink(path):
                # Subdirectories (e.g. a backups dir) are never
                # recursed into — a wipe removes files, not trees.
                skipped.append(name)
                continue
            _remove(path, profile, name)

    # 4. Legacy JSON files under the project root (old scope).
    for name in WIPE_FILES:
        _remove(os.path.join(project_root, name), project_root, name)

    # 5. G6: delete the backup just taken — ONLY on an explicit
    # full wipe with no recovery copy (``delete_backup=True``).
    # The default (False) leaves the safety-net backup alone.
    # Fail-closed: the backup dir is removed only when it is a
    # ``peter-backup-*`` directory inside the backup root used
    # for this wipe; anything else is left alone and reported.
    if delete_backup and backup_path:
        real_backup = os.path.realpath(backup_path)
        real_root = (
            os.path.realpath(backup_root_used)
            if backup_root_used
            else None
        )
        name = os.path.basename(real_backup)
        if (
            real_root is not None
            and _is_within(real_backup, real_root)
            and name.startswith("peter-backup-")
            and os.path.isdir(real_backup)
            and not os.path.islink(backup_path)
        ):
            try:
                shutil.rmtree(real_backup)
                backup_deleted = True
            except OSError as exc:
                backup_delete_error = str(exc)
        else:
            backup_delete_error = (
                f"refusing to delete backup outside the backup root: "
                f"{backup_path}"
            )

    # G6 (a): warn whenever a plaintext backup survives the wipe.
    warning: str | None = None
    if backup_path and not backup_deleted:
        warning = (
            "WARNING: a plaintext backup of everything just deleted "
            f"still exists at {backup_path}. Your data is NOT fully "
            "gone until that backup is deleted too."
        )

    return {"deleted": deleted, "backup_path": backup_path,
            "backup_error": backup_error, "skipped": skipped,
            "backup_deleted": backup_deleted,
            "backup_delete_error": backup_delete_error,
            "warning": warning}


def wipe_data(project_root: str, profile_dir: str | None = None, *,
              backup: bool = True,
              backup_root: str | None = None,
              delete_backup: bool = False) -> list[str]:
    """Delete the local data files in :data:`WIPE_FILES` — plus the
    authoritative store (item 189).

    The old wipe only removed legacy JSON files under ``project_root``
    and left ``peter.db`` (the authoritative SQLite store) untouched,
    so a user who wiped could believe their data was gone when the
    real copy survived. This now deletes the sealed ``peter.db`` +
    its working file (``peter.db.live``) and WAL sidecars and every
    store under the profile dir as well (see :func:`wipe_data_detailed`
    for the full contract, including the backup-before-wipe and the
    path-containment guards).

    ``delete_backup=True`` also deletes the backup just taken
    (explicit full wipe, no recovery copy — see
    :func:`wipe_data_detailed`). The default keeps the backup.
    NOTE: this shorthand returns only the deleted names — it
    cannot carry the G6 plaintext-backup warning. Callers that
    report a wipe to the user must use :func:`wipe_data_detailed`
    and surface its ``"warning"``.

    Returns the names that were actually deleted. Never deletes code
    (only data files, only inside ``project_root`` / the profile
    dir). ``notes.txt`` and ``timetable.json`` survive: they are
    documents the user wrote himself, not things Peter learned
    about him.
    """
    return wipe_data_detailed(project_root, profile_dir,
                              backup=backup,
                              backup_root=backup_root,
                              delete_backup=delete_backup)["deleted"]
