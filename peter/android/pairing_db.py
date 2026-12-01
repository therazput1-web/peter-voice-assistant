"""Pairing sessions in ``peter.db`` (Phase 5, 3D.28).

The file store (:class:`peter.pairing.pairing.PairingStore`) keeps
session keys in a plain JSON file (mode 0600). This module moves
that state into ``peter.db`` — the same database that already
holds memories, jobs and audit entries — so session keys live
under the database's handling instead of a loose file. The state
machine is unchanged: :class:`DbPairingStore` is a
:class:`~peter.pairing.pairing.PairingStore` that only overrides
persistence (``_load`` / ``_save``). Revocation, expiry, the
5-attempt lockout and the two-sided confirm all behave exactly
as in the file store, and the same tests cover both.

Migration: :meth:`DbPairingStore.migrate_from_file` imports an
existing file store once (the file is left in place — the caller
decides when to delete it).
"""

from __future__ import annotations

import json
import os
import sqlite3

from ..pairing.pairing import (
    DEFAULT_CODE_TTL_SECONDS,
    DEFAULT_SESSION_TTL_SECONDS,
    PairingSession,
    PairingStore,
)

TABLE_SQL = """
CREATE TABLE IF NOT EXISTS pairing_sessions (
    session_id TEXT PRIMARY KEY,
    payload TEXT NOT NULL
)
"""


class DbPairingStore(PairingStore):
    """A pairing store backed by a ``pairing_sessions`` table."""

    def __init__(
        self,
        db_path: str,
        code_ttl_seconds: int = DEFAULT_CODE_TTL_SECONDS,
        session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
    ) -> None:
        self.db_path = db_path
        # The base __init__ takes a file path and calls _load(); this
        # subclass replaces persistence entirely, so set the fields
        # directly instead of going through it.
        self.path = db_path
        self.code_ttl_seconds = code_ttl_seconds
        self.session_ttl_seconds = session_ttl_seconds
        self._sessions: dict[str, PairingSession] = {}
        self._load()

    def _connect(self) -> sqlite3.Connection:
        directory = os.path.dirname(os.path.abspath(self.db_path))
        os.makedirs(directory, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.execute(TABLE_SQL)
        conn.commit()
        return conn

    def _load(self) -> None:
        if not os.path.exists(self.db_path):
            return
        try:
            conn = self._connect()
        except sqlite3.Error:
            return
        try:
            rows = conn.execute(
                "SELECT payload FROM pairing_sessions").fetchall()
        except sqlite3.Error:
            return
        finally:
            conn.close()
        for (raw,) in rows:
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(data, dict) or not data.get("session_id"):
                continue
            try:
                session = PairingSession.from_dict(data)
            except TypeError:
                continue
            self._sessions[session.session_id] = session

    def _save(self) -> None:
        conn = self._connect()
        try:
            conn.execute("DELETE FROM pairing_sessions")
            conn.executemany(
                "INSERT INTO pairing_sessions(session_id, payload) "
                "VALUES (?, ?)",
                [
                    (s.session_id, json.dumps(s.to_dict()))
                    for s in self._sessions.values()
                ],
            )
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def migrate_from_file(
        cls, file_path: str, db_path: str
    ) -> DbPairingStore:
        """Import sessions from a file store into the database.

        Returns the new store. The file is NOT deleted — the caller
        removes it only after verifying the import.
        """
        store = cls(db_path)
        file_store = PairingStore(file_path)
        for session in file_store.list_sessions():
            store._sessions[session.session_id] = session
        if store._sessions:
            store._save()
        return store
