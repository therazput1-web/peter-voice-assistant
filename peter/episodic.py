"""Episodic memory (PETER 5.0, Section 10, item 10.9).

Semantic memory stores *facts* ("my favourite colour is blue").
Episodic memory stores *events* — what happened, when, with whom,
where: "on 2026-12-01 Aarav met Priya at the library and borrowed
a Python book". The two are deliberately different tables with
different questions: semantic answers "what is true?", episodic
answers "what happened?".

Local-only by design: episodes live in the same SQLite store as the
rest of Peter's memory (``peter.db`` in the profile directory), never
leave the device, and are deleted by the same wipe that deletes the
rest of the store. No personal data in tests — every fixture uses
the fictional user Aarav and fictional friends.
"""

from __future__ import annotations

import datetime as _dt

_EPISODES_SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    what TEXT NOT NULL,
    who TEXT NOT NULL DEFAULT '',
    where_text TEXT NOT NULL DEFAULT '',
    context TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'user',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_episodes_occurred
    ON episodes(occurred_at);
CREATE INDEX IF NOT EXISTS idx_episodes_who ON episodes(who);
"""

#: ISO format used for every timestamp in this module.
_TS_FORMAT = "%Y-%m-%d %H:%M:%S"


def _now() -> str:
    return _dt.datetime.now().strftime(_TS_FORMAT)


def _parse_ts(value: str) -> _dt.datetime | None:
    """Parse an ISO timestamp (date-only values count as midnight)."""
    if not value:
        return None
    for fmt in (_TS_FORMAT, "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


class EpisodicMemory:
    """Timestamped event records over a :class:`peter.store.PeterStore`.

    The table is created on first use (``CREATE TABLE IF NOT
    EXISTS``), so opening an old database never loses data and no
    schema migration is needed.
    """

    def __init__(self, store) -> None:
        self.store = store
        self.store.conn.executescript(_EPISODES_SCHEMA)
        self.store.conn.commit()

    def record(self, what: str, occurred_at: str | _dt.datetime,
               who: str = "", where: str = "", context: str = "",
               source: str = "user") -> int:
        """Store one event. ``occurred_at`` is ISO text or a datetime.

        Returns the episode id. Raises ValueError on an empty
        ``what`` or an unparseable ``occurred_at`` — an event with
        no time is not an episode, it is a fact (see semantic
        memory), so it is refused rather than stored dateless.
        """
        if not (what or "").strip():
            raise ValueError("episode 'what' must not be empty")
        if isinstance(occurred_at, _dt.datetime):
            occurred = occurred_at.strftime(_TS_FORMAT)
        else:
            parsed = _parse_ts(occurred_at)
            if parsed is None:
                raise ValueError(
                    f"unparseable occurred_at: {occurred_at!r}")
            occurred = parsed.strftime(_TS_FORMAT)
        cur = self.store.conn.execute(
            "INSERT INTO episodes(occurred_at, what, who, where_text,"
            " context, source, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (occurred, what.strip(), (who or "").strip(),
             (where or "").strip(), (context or "").strip(),
             source, _now()),
        )
        self.store.conn.commit()
        return int(cur.lastrowid)

    def get(self, episode_id: int) -> dict | None:
        """One episode by id, or None."""
        row = self.store.conn.execute(
            "SELECT * FROM episodes WHERE id = ?", (episode_id,)).fetchone()
        return dict(row) if row is not None else None

    def list_events(self, start: str | _dt.datetime | None = None,
                    end: str | _dt.datetime | None = None,
                    limit: int = 100) -> list[dict]:
        """Events in ``[start, end)``, newest first.

        Either bound may be omitted (open-ended). Date-only bounds
        are midnight at the start of that day; the end bound is
        exclusive, so ``end="2026-12-02"`` stops before that day.
        """
        clauses = ["1 = 1"]
        params: list[str] = []
        if start is not None:
            start_ts = start if isinstance(start, str) else start.strftime(_TS_FORMAT)
            clauses.append("occurred_at >= ?")
            params.append(start_ts)
        if end is not None:
            end_ts = end if isinstance(end, str) else end.strftime(_TS_FORMAT)
            clauses.append("occurred_at < ?")
            params.append(end_ts)
        params.append(str(limit))
        rows = self.store.conn.execute(
            "SELECT * FROM episodes WHERE " + " AND ".join(clauses) +  # nosec B608 -- clauses are fixed literals; every value is a bound param
            " ORDER BY occurred_at DESC, id DESC LIMIT ?",
            params).fetchall()
        return [dict(r) for r in rows]

    def recent(self, limit: int = 10) -> list[dict]:
        """The most recent events, newest first."""
        return self.list_events(limit=limit)

    def by_person(self, who: str, limit: int = 100) -> list[dict]:
        """Events involving ``who`` (substring match, newest first)."""
        rows = self.store.conn.execute(
            "SELECT * FROM episodes WHERE who LIKE ?"
            " ORDER BY occurred_at DESC, id DESC LIMIT ?",
            (f"%{who}%", limit)).fetchall()
        return [dict(r) for r in rows]

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Keyword search over what/who/where/context (newest first).

        Token-overlap ranking: an event matching more query words
        ranks higher; ties break by recency. This is deliberately
        lexical — semantic ranking lives in
        :mod:`peter.embeddings`, and episodic search must work
        offline with no model loaded.
        """
        tokens = [t for t in (query or "").lower().split() if t]
        rows = self.store.conn.execute(
            "SELECT * FROM episodes ORDER BY occurred_at DESC, id DESC"
        ).fetchall()
        if not tokens:
            return [dict(r) for r in rows[:limit]]
        scored = []
        for row in rows:
            text = " ".join(
                str(row[c]) for c in ("what", "who", "where_text", "context")
            ).lower()
            hits = sum(1 for t in tokens if t in text)
            if hits:
                scored.append((hits, row["occurred_at"], dict(row)))
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [row for _, _, row in scored[:limit]]

    def count(self) -> int:
        """Number of stored episodes."""
        row = self.store.conn.execute(
            "SELECT COUNT(*) FROM episodes").fetchone()
        return int(row[0])

    def delete(self, episode_id: int) -> bool:
        """Delete one episode; True when a row was removed."""
        cur = self.store.conn.execute(
            "DELETE FROM episodes WHERE id = ?", (episode_id,))
        self.store.conn.commit()
        return cur.rowcount > 0

    def summarize_day(self, day: str | _dt.date) -> str:
        """One spoken line per event on ``day`` ('' when none).

        ``day`` is an ISO date (``"2026-12-01"``) or a date object.
        """
        if isinstance(day, _dt.date):
            day_str = day.isoformat()
        else:
            day_str = day
        start = f"{day_str} 00:00:00"
        end_dt = _dt.datetime.strptime(day_str, "%Y-%m-%d") + _dt.timedelta(days=1)
        events = self.list_events(start=start,
                                  end=end_dt.strftime(_TS_FORMAT),
                                  limit=100)
        if not events:
            return ""
        lines = []
        for event in reversed(events):  # chronological within the day
            when = event["occurred_at"][11:16]
            who = f" with {event['who']}" if event["who"] else ""
            where = f" at {event['where_text']}" if event["where_text"] else ""
            lines.append(f"{when} — {event['what']}{who}{where}")
        return "; ".join(lines)


__all__ = ["EpisodicMemory"]
