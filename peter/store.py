"""One SQLite database for all of Peter's state (Phase 1, F1.8).

Replaces the 20+ JSON state files (``memory.json``, ``expenses.json``,
``deadlines.json``, …) with a single ``peter.db`` (SQLite, WAL mode,
proper transactions). The database lives in the user's own profile
directory (``~/.peter/profile/peter.db``), never in the repo.

Backward compatibility (audit item G2): :func:`migrate_from_json`
imports every legacy JSON file it finds. The import is
lossless-by-construction — the raw content of each file is preserved
verbatim in the ``legacy_files`` table — and typed rows are
best-effort extracted into the typed tables. The JSON files are left
in place, so the old readers keep working and the migration can be
rolled back by deleting ``peter.db``. Migration is idempotent: a file
already recorded in ``meta`` (key ``migrated:<filename>``) is skipped
unless its content changed.

New Phase 1 features (audit log, idempotency keys, durable scheduler,
memory schema) store here directly. Legacy modules keep their JSON
readers during Phase 1; switching each reader to this store is
Phase 2 work, done one module at a time with its tests.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time

from .knowledge import profile_dir
from .proactive.goals import GOALS_TABLE_SCHEMA

#: Phase 6 (3E.35): v3 adds the ``goals`` + ``goal_milestones``
#: tables (schema owned by ``peter.proactive.goals``) and the
#: ``reminders`` table (3E.30). Both are created by the
#: ``executescript(_SCHEMA)`` in ``__init__``, so opening an existing
#: v2 database gains them with all existing rows preserved; the
#: version bump only records that the migration has happened.
#: v4 (Phase 8): ``beta_feedback`` + ``failures`` tables for the beta
#: program (1F.3/1F.4) — same pattern, created by ``CREATE TABLE IF
#: NOT EXISTS`` in ``_SCHEMA``; the bump only records the version.
SCHEMA_VERSION = 4
DB_FILENAME = "peter.db"

#: Legacy JSON files the migration looks for (project root first,
#: then the profile directory). Missing files are simply skipped.
LEGACY_FILES = (
    "memory.json", "history.json", "schedules.json", "expenses.json",
    "deadlines.json", "contacts.json", "study.json", "habits.json",
    "alarms.json", "timetable.json", "payees.json",
    "routine_patterns.json", "routine_learning.json",
    "sms_autopilot.json", "my_train.json", "emergency_contact.json",
    "voiceprint.json", "diary.json",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS legacy_files (
    filename TEXT PRIMARY KEY, raw_json TEXT NOT NULL, migrated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL DEFAULT 'general',
    text TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'user',
    confidence REAL NOT NULL DEFAULT 1.0,
    created_at TEXT NOT NULL, expires_at TEXT,
    superseded_by INTEGER, data TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category);
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    amount REAL NOT NULL, note TEXT NOT NULL DEFAULT '',
    date TEXT NOT NULL, created_at TEXT NOT NULL,
    idempotency_key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS deadlines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, due TEXT NOT NULL,
    created_at TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'assignment');
CREATE TABLE IF NOT EXISTS habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE, streak INTEGER NOT NULL DEFAULT 0,
    last_done TEXT, data TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS alarms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    time TEXT NOT NULL, label TEXT NOT NULL DEFAULT '',
    recurring TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL, due TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'reminder',
    done INTEGER NOT NULL DEFAULT 0,
    idempotency_key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS diary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL UNIQUE, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS study_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started TEXT NOT NULL, minutes INTEGER NOT NULL DEFAULT 0,
    topic TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS routine_patterns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pattern TEXT NOT NULL UNIQUE, count INTEGER NOT NULL DEFAULT 0,
    data TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL, actor TEXT NOT NULL DEFAULT 'user',
    action TEXT NOT NULL, target TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '', undone INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY, scope TEXT NOT NULL,
    created_at TEXT NOT NULL, result TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, run_at TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'pending',
    last_run TEXT, last_error TEXT);
"""
# Phase 6 (3E.35 / 3E.30): goals tables come from the Stream G schema
# (single source of truth — do not retype them here), reminders get
# their own table so snooze/recurrence/done survive restarts.
_SCHEMA += GOALS_TABLE_SCHEMA + """
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, due TEXT NOT NULL,
    recurrence TEXT NOT NULL DEFAULT 'none',
    snoozed_until TEXT, done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS beta_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL DEFAULT 'other',
    text TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS failures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL UNIQUE, area TEXT NOT NULL DEFAULT '',
    first_seen TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL);
"""


def table_has_rows(store: "PeterStore", table: str) -> bool:
    """True when ``table`` has at least one row (Phase 2, A2.11).

    The migrated readers use the store only once it actually holds
    that domain's rows (or the JSON file is gone); before migration
    the JSON file stays authoritative, so no data is ever stranded.

    A missing table (e.g. a v1 database opened before its migration)
    is simply "no rows", not an error — checked via ``sqlite_master``
    so no exception is needed for the normal case. Only a genuine
    database error (``sqlite3.Error``) falls through to False.
    """
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table or ""):
        return False
    try:
        exists = store.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table,),
        ).fetchone()
        if exists is None:
            return False
        return (
            store.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            > 0
        )
    except sqlite3.Error:
        return False


def default_db_path() -> str:
    """``<profile dir>/peter.db`` (``PETER_DB_PATH`` overrides, for tests)."""
    override = os.environ.get("PETER_DB_PATH")
    if override:
        return os.path.expanduser(override)
    return os.path.join(profile_dir(), DB_FILENAME)


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


class PeterStore:
    """SQLite store (WAL, one connection, explicit transactions)."""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or default_db_path()
        directory = os.path.dirname(self.db_path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        # Phase 7: one connection per thread. The store is used from
        # the dashboard's handler threads and the scheduler thread as
        # well as the main thread, and a single sqlite3 connection
        # refuses cross-thread use (sqlite3.ProgrammingError). Each
        # thread lazily gets its own connection to the same WAL
        # database; `store.conn` keeps working exactly as before.
        self._local = threading.local()
        self._connections: set = set()
        self._connections_lock = threading.Lock()
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self.conn.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        self._migrate_schema()
        self.conn.commit()

    @property
    def conn(self):
        """This thread's connection, created on first use."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path, timeout=30.0,
                                    check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            with self._connections_lock:
                self._connections.add(conn)
            self._local.conn = conn
        return conn

    @conn.setter
    def conn(self, value) -> None:
        # Tests and legacy code never set .conn; refuse loudly instead
        # of silently breaking the thread-local invariant.
        raise AttributeError("PeterStore.conn is read-only (one connection per thread)")

    def _migrate_schema(self) -> None:
        """Bring an existing database up to :data:`SCHEMA_VERSION`.

        v1 -> v2: add ``deadlines.kind``. ``ALTER TABLE`` is a no-op
        when the column already exists, so opening a v2 database
        twice is safe, and a v1 database keeps all its rows.
        v2 -> v3: the ``goals`` / ``goal_milestones`` / ``reminders``
        tables are created by the ``executescript(_SCHEMA)`` that
        already ran in ``__init__`` (``CREATE TABLE IF NOT EXISTS``),
        so this only records the new version.
        v3 -> v4: the ``beta_feedback`` / ``failures`` tables are
        created the same way (Phase 8); this only records the version.
        """
        columns = [
            row[1]
            for row in self.conn.execute("PRAGMA table_info(deadlines)")
        ]
        if "kind" not in columns:
            self.conn.execute(
                "ALTER TABLE deadlines ADD COLUMN kind TEXT "
                "NOT NULL DEFAULT 'assignment'"
            )
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES ('schema_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(SCHEMA_VERSION),),
        )

    def close(self) -> None:
        with self._connections_lock:
            connections = list(self._connections)
            self._connections.clear()
        for conn in connections:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        self._local.conn = None

    # -- meta ------------------------------------------------------
    def meta_get(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def meta_set(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    # -- audit log (S5.1) ------------------------------------------
    def audit(self, action: str, target: str = "", detail: str = "",
              actor: str = "user") -> int:
        cur = self.conn.execute(
            "INSERT INTO audit_log(ts, actor, action, target, detail) "
            "VALUES (?, ?, ?, ?, ?)", (_now(), actor, action, target, detail))
        self.conn.commit()
        return cur.lastrowid

    def audit_list(self, limit: int = 100) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # -- idempotency (S5.8) ----------------------------------------
    def claim_idempotency_key(self, scope: str, key: str) -> bool:
        """True when this (scope, key) is new; False when already seen."""
        try:
            self.conn.execute(
                "INSERT INTO idempotency_keys(key, scope, created_at) "
                "VALUES (?, ?, ?)", (f"{scope}:{key}", scope, _now()))
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def idempotency_seen(self, scope: str, key: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM idempotency_keys WHERE key = ?",
            (f"{scope}:{key}",)).fetchone()
        return row is not None

    # -- memories (F1.18 schema) -----------------------------------
    @staticmethod
    def _normalize(text: str) -> str:
        """Lowercase + collapse whitespace/punctuation for duplicates."""
        import re

        return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()

    def find_duplicate_memory(self, text: str, category: str = "general") -> int | None:
        """Id of a live memory with the same normalized text, if any (G7)."""
        normalized = self._normalize(text)
        for row in self.list_memories(category=category, limit=1000):
            if self._normalize(row["text"]) == normalized:
                return row["id"]
        return None

    def add_memory(self, text: str, category: str = "general",
                   source: str = "user", confidence: float = 1.0,
                   expires_at: str | None = None,
                   data: dict | None = None) -> int:
        # G7: a near-identical live memory is a duplicate, not a new
        # fact — return the existing id instead of storing it twice.
        existing = self.find_duplicate_memory(text, category)
        if existing is not None:
            return existing
        cur = self.conn.execute(
            "INSERT INTO memories(category, text, source, confidence, "
            "created_at, expires_at, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (category, text, source, confidence, _now(), expires_at,
             json.dumps(data or {})),
        )
        self.conn.commit()
        return cur.lastrowid

    def list_memories(self, category: str | None = None,
                      limit: int = 100) -> list[dict]:
        if category:
            rows = self.conn.execute(
                "SELECT * FROM memories WHERE category = ? AND superseded_by IS NULL "
                "ORDER BY id DESC LIMIT ?", (category, limit)).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM memories WHERE superseded_by IS NULL "
                "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def update_memory(self, memory_id: int, text: str,
                      category: str | None = None) -> bool:
        """Edit a stored memory's text (F1.26 / AD.7)."""
        if category is not None:
            cur = self.conn.execute(
                "UPDATE memories SET text = ?, category = ? WHERE id = ?",
                (text, category, memory_id))
        else:
            cur = self.conn.execute(
                "UPDATE memories SET text = ? WHERE id = ?", (text, memory_id))
        self.conn.commit()
        return cur.rowcount > 0

    def delete_memory(self, memory_id: int) -> bool:
        """Delete one memory (F1.26); True when a row was removed."""
        cur = self.conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        self.conn.commit()
        return cur.rowcount > 0

    def export_memories(self, path: str) -> int:
        """Export live memories to a JSON file (F1.25); returns count."""
        rows = self.list_memories(limit=10000)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(rows, handle, ensure_ascii=False, indent=2)
        return len(rows)

    def import_memories(self, path: str) -> int:
        """Import memories from a JSON file (F1.25); returns new count.

        Duplicates (same normalized text + category) are skipped.
        """
        with open(path, encoding="utf-8") as handle:
            rows = json.load(handle)
        added = 0
        for row in rows:
            if not isinstance(row, dict) or not row.get("text"):
                continue
            before = self.conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            self.add_memory(
                row["text"], category=row.get("category", "general"),
                source=row.get("source", "import"),
                confidence=float(row.get("confidence", 1.0)),
                expires_at=row.get("expires_at"),
                data=json.loads(row["data"]) if isinstance(row.get("data"), str) else row.get("data"),
            )
            after = self.conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            added += after - before
        return added

    def supersede_memory(self, memory_id: int, replacement_id: int) -> None:
        self.conn.execute(
            "UPDATE memories SET superseded_by = ? WHERE id = ?",
            (replacement_id, memory_id))
        self.conn.commit()

    # -- durable scheduler jobs (S5.7) -----------------------------
    def add_job(self, name: str, run_at: str, payload: dict | None = None) -> int:
        cur = self.conn.execute(
            "INSERT INTO jobs(name, run_at, payload) VALUES (?, ?, ?)",
            (name, run_at, json.dumps(payload or {})))
        self.conn.commit()
        return cur.lastrowid

    def due_jobs(self, now: str | None = None) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM jobs WHERE status = 'pending' AND run_at <= ? "
            "ORDER BY run_at", (now or _now(),)).fetchall()
        return [dict(r) for r in rows]

    def mark_job(self, job_id: int, status: str, error: str = "") -> None:
        self.conn.execute(
            "UPDATE jobs SET status = ?, last_run = ?, last_error = ? WHERE id = ?",
            (status, _now(), error, job_id))
        self.conn.commit()

    # -- goals (Phase 6, 3E.35) --------------------------------------
    def add_goal(self, title: str, target: float, unit: str = "",
                 deadline: str | None = None,
                 milestones: list[str] | None = None,
                 created_at: str | None = None) -> int:
        """Insert a goal + its milestones; returns the goal id."""
        cur = self.conn.execute(
            "INSERT INTO goals(title, target, unit, current, deadline, "
            "created_at, data) VALUES (?, ?, ?, 0, ?, ?, '{}')",
            (title, target, unit, deadline,
             created_at or _now()[:10]))
        goal_id = cur.lastrowid
        for name in milestones or []:
            self.conn.execute(
                "INSERT INTO goal_milestones(goal_id, title, done) "
                "VALUES (?, ?, 0)", (goal_id, name))
        self.conn.commit()
        return goal_id

    def list_goals(self) -> list[dict]:
        """All goals, each with a ``milestones`` list of dicts."""
        rows = self.conn.execute(
            "SELECT * FROM goals ORDER BY id").fetchall()
        goals = []
        for row in rows:
            goal = dict(row)
            goal["milestones"] = [
                dict(m) for m in self.conn.execute(
                    "SELECT id, title, done FROM goal_milestones "
                    "WHERE goal_id = ? ORDER BY id", (goal["id"],)).fetchall()
            ]
            goals.append(goal)
        return goals

    def get_goal(self, goal_id: int) -> dict | None:
        for goal in self.list_goals():
            if goal["id"] == goal_id:
                return goal
        return None

    def update_goal_current(self, goal_id: int, current: float) -> bool:
        cur = self.conn.execute(
            "UPDATE goals SET current = ? WHERE id = ?",
            (current, goal_id))
        self.conn.commit()
        return cur.rowcount > 0

    def set_milestone_done(self, goal_id: int, title: str) -> bool:
        cur = self.conn.execute(
            "UPDATE goal_milestones SET done = 1 WHERE goal_id = ? "
            "AND lower(title) = lower(?)", (goal_id, title.strip()))
        self.conn.commit()
        return cur.rowcount > 0

    def delete_goal(self, goal_id: int) -> bool:
        self.conn.execute(
            "DELETE FROM goal_milestones WHERE goal_id = ?", (goal_id,))
        cur = self.conn.execute(
            "DELETE FROM goals WHERE id = ?", (goal_id,))
        self.conn.commit()
        return cur.rowcount > 0

    # -- smart reminders (Phase 6, 3E.30) ---------------------------
    def add_reminder(self, title: str, due: str,
                     recurrence: str = "none") -> int:
        """Insert a reminder; ``due`` is \"YYYY-MM-DD HH:MM:SS\"."""
        cur = self.conn.execute(
            "INSERT INTO reminders(title, due, recurrence, created_at) "
            "VALUES (?, ?, ?, ?)",
            (title, due, recurrence, _now()))
        self.conn.commit()
        return cur.lastrowid

    def list_reminders(self, active_only: bool = True) -> list[dict]:
        query = "SELECT * FROM reminders"
        if active_only:
            query += " WHERE done = 0"
        rows = self.conn.execute(query + " ORDER BY due, id").fetchall()
        return [dict(r) for r in rows]

    def get_reminder(self, reminder_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        return dict(row) if row else None

    def update_reminder(self, reminder_id: int, **fields) -> bool:
        """Update reminder columns (title/due/recurrence/snoozed_until/done)."""
        allowed = {"title", "due", "recurrence", "snoozed_until", "done"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return False
        assignments = ", ".join(f"{k} = ?" for k in updates)
        cur = self.conn.execute(
            f"UPDATE reminders SET {assignments} WHERE id = ?",
            (*updates.values(), reminder_id))
        self.conn.commit()
        return cur.rowcount > 0

    def delete_reminder(self, reminder_id: int) -> bool:
        cur = self.conn.execute(
            "DELETE FROM reminders WHERE id = ?", (reminder_id,))
        self.conn.commit()
        return cur.rowcount > 0


def _typed_import(store: PeterStore, filename: str, data) -> int:
    """Best-effort typed import; returns rows imported (0 on unknown shape)."""
    conn = store.conn
    if filename == "expenses.json" and isinstance(data, list):
        for e in data:
            if isinstance(e, dict) and "amount" in e:
                conn.execute(
                    "INSERT OR IGNORE INTO expenses(amount, note, date, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (float(e["amount"]), str(e.get("note", "")),
                     str(e.get("date", "")), _now()))
        return len(data)
    if filename == "deadlines.json" and isinstance(data, list):
        for d in data:
            if isinstance(d, dict):
                conn.execute(
                    "INSERT INTO deadlines(title, due, created_at, kind) "
                    "VALUES (?, ?, ?, ?)",
                    (str(d.get("title", d.get("text", ""))),
                     str(d.get("due", d.get("date", ""))), _now(),
                     str(d.get("kind", "assignment"))))
        return len(data)
    if filename == "schedules.json" and isinstance(data, list):
        for s in data:
            if isinstance(s, dict):
                conn.execute(
                    "INSERT INTO schedules(text, due, kind) VALUES (?, ?, ?)",
                    (str(s.get("text", s.get("task", ""))),
                     str(s.get("due", s.get("time", ""))),
                     str(s.get("kind", "reminder"))))
        return len(data)
    if filename == "alarms.json" and isinstance(data, list):
        for a in data:
            if isinstance(a, dict):
                conn.execute(
                    "INSERT INTO alarms(time, label, recurring) VALUES (?, ?, ?)",
                    (str(a.get("time", "")), str(a.get("label", "")),
                     str(a.get("recurring", ""))))
        return len(data)
    if filename == "contacts.json":
        items = data.items() if isinstance(data, dict) else (
            [(d.get("name", ""), d.get("phone", "")) for d in data]
            if isinstance(data, list) else [])
        for name, phone in items:
            conn.execute(
                "INSERT INTO contacts(name, phone) VALUES (?, ?)",
                (str(name), str(phone)))
        return len(list(items))
    if filename == "habits.json" and isinstance(data, dict):
        for name, value in data.items():
            streak = value.get("streak", 0) if isinstance(value, dict) else 0
            conn.execute(
                "INSERT OR IGNORE INTO habits(name, streak, data) VALUES (?, ?, ?)",
                (str(name), int(streak), json.dumps(value if isinstance(value, dict) else {})))
        return len(data)
    if filename == "memory.json" and isinstance(data, dict):
        for key, value in data.items():
            store.add_memory(f"{key}: {value}", category="taught",
                             source="memory.json")
        return len(data)
    if filename == "history.json" and isinstance(data, list):
        return 0  # history stays a plain log; raw copy is preserved below
    return 0


def migrate_from_json(store: PeterStore, *source_dirs: str) -> dict:
    """Import legacy JSON state files into the store.

    Returns ``{"imported": {filename: rows}, "preserved": [filenames],
    "skipped": [filenames]}``. Every file found is preserved verbatim
    in ``legacy_files`` even when its shape has no typed importer, so
    the migration can never lose data. Re-running is a no-op for
    unchanged files.
    """
    imported: dict[str, int] = {}
    preserved: list[str] = []
    skipped: list[str] = []
    seen_dirs: list[str] = []
    for source_dir in source_dirs:
        if source_dir and os.path.isdir(source_dir) and source_dir not in seen_dirs:
            seen_dirs.append(source_dir)
    for filename in LEGACY_FILES:
        raw = None
        for source_dir in seen_dirs:
            path = os.path.join(source_dir, filename)
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    raw = f.read()
                break
        if raw is None:
            skipped.append(filename)
            continue
        marker = f"migrated:{filename}"
        if store.meta_get(marker) == raw:
            preserved.append(filename)
            continue
        try:
            data = json.loads(raw) if raw.strip() else None
        except ValueError:
            data = None
        with store.conn:
            store.conn.execute(
                "INSERT INTO legacy_files(filename, raw_json, migrated_at) "
                "VALUES (?, ?, ?) ON CONFLICT(filename) DO UPDATE SET "
                "raw_json = excluded.raw_json, migrated_at = excluded.migrated_at",
                (filename, raw, _now()))
            rows = 0
            if data is not None:
                try:
                    rows = _typed_import(store, filename, data)
                except (ValueError, TypeError, sqlite3.Error):
                    rows = 0
            store.meta_set(marker, raw)
            imported[filename] = rows
        preserved.append(filename)
    return {"imported": imported, "preserved": preserved, "skipped": skipped}
