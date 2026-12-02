"""Contradiction resolution (PETER 5.0, Section 10, item 10.11).

When a new fact contradicts a stored one, Peter must NOT silently
delete the older fact and must NOT silently keep the wrong one
either. The rule here:

1. Detect — a new fact is parsed into an ``(attribute, value)``
   pair; a live memory with the same attribute but a different
   value is a contradiction.
2. Keep both — the conflict is recorded in ``memory_conflicts``
   (old id, new id, attribute, both values, when it was detected).
3. Prefer the newer one for answers — the old memory is marked
   superseded (``store.supersede_memory``), so ``list_memories``
   no longer returns it, but the row itself survives in the
   database and the conflict row names it, so nothing is lost.
4. Flag the conflict — :func:`current_answer` returns the newer
   value *and* says an older value exists, instead of answering
   as if the fact had always been that way.

Scope is deliberately small and honest: only facts that parse into
one of the recognised templates are checked (``"my favourite X is
Y"``, ``"my X is Y"``, ``"I live in Y"``). Anything that does not
parse is stored as an ordinary memory and never claimed to be
checked — a detector that pretends to understand free text would
invent conflicts.
"""

from __future__ import annotations

import datetime as _dt
import re

_CONFLICTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_conflicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attribute TEXT NOT NULL,
    old_memory_id INTEGER NOT NULL,
    new_memory_id INTEGER NOT NULL,
    old_value TEXT NOT NULL,
    new_value TEXT NOT NULL,
    detected_at TEXT NOT NULL,
    resolution TEXT NOT NULL DEFAULT 'newer_preferred'
);
CREATE INDEX IF NOT EXISTS idx_conflicts_attribute
    ON memory_conflicts(attribute);
"""

_TS_FORMAT = "%Y-%m-%d %H:%M:%S"


def _now() -> str:
    return _dt.datetime.now().strftime(_TS_FORMAT)


#: ``"my favourite colour is red"`` / ``"my favorite color is blue"``.
_FAVOURITE_RE = re.compile(
    r"^\s*my\s+(?:favourite|favorite)\s+(\w+)\s+is\s+(.+?)\s*$",
    re.IGNORECASE)
#: ``"my city is Delhi"`` / ``"my goal is to learn piano"``.
_MY_IS_RE = re.compile(r"^\s*my\s+(\w+)\s+is\s+(.+?)\s*$", re.IGNORECASE)
#: ``"I live in Mumbai"`` — the city attribute, in the user's words.
_LIVE_IN_RE = re.compile(r"^\s*i\s+live\s+in\s+(.+?)\s*$", re.IGNORECASE)

#: Spelling normalisation so "favourite colour" and "favorite
#: color" are the same attribute, not two different ones.
_ATTRIBUTE_ALIASES = {
    "favourite": "favorite",
    "colour": "color",
}


def _clean_value(value: str) -> str:
    """Lower-case, strip trailing punctuation/whitespace."""
    return value.strip().lower().rstrip(".!").strip()


def _normalise_attribute(attribute: str) -> str:
    return _ATTRIBUTE_ALIASES.get(attribute.strip().lower(),
                                  attribute.strip().lower())


def parse_fact(text: str) -> tuple[str, str] | None:
    """Parse ``text`` into ``(attribute, value)``, or None.

    Recognised shapes (case-insensitive):

    - ``"my favourite <attr> is <value>"`` -> ``("favorite_<attr>", value)``
    - ``"my <attr> is <value>"`` -> ``("<attr>", value)``
    - ``"I live in <place>"`` -> ``("city", place)``

    Anything else returns None — it is not a checkable fact.
    """
    if not text:
        return None
    match = _FAVOURITE_RE.match(text)
    if match:
        attr = _normalise_attribute(match.group(1))
        return (f"favorite_{attr}", _clean_value(match.group(2)))
    match = _LIVE_IN_RE.match(text)
    if match:
        return ("city", _clean_value(match.group(1)))
    match = _MY_IS_RE.match(text)
    if match:
        return (_normalise_attribute(match.group(1)),
                _clean_value(match.group(2)))
    return None


def ensure_schema(store) -> None:
    """Create the ``memory_conflicts`` table if it is missing."""
    store.conn.executescript(_CONFLICTS_SCHEMA)
    store.conn.commit()


def find_conflict(store, attribute: str,
                  value: str) -> dict | None:
    """A live memory with the same attribute but a different value.

    Returns the conflicting memory row, or None when there is no
    conflict (same value, or no live memory with that attribute).
    Only memories that parse into the same attribute are compared —
    free-text memories are never matched against a parsed fact.
    """
    ensure_schema(store)
    for row in store.list_memories(limit=10000):
        parsed = parse_fact(row["text"])
        if parsed is None:
            continue
        old_attr, old_value = parsed
        if old_attr == attribute and old_value != value:
            return row
    return None


def record_fact(store, text: str, category: str = "general",
                source: str = "user",
                confidence: float = 1.0) -> dict:
    """Store a fact, resolving any contradiction it creates.

    Returns ``{"memory_id", "conflict": dict | None}``. When the
    fact contradicts a live memory, the old memory is superseded
    (kept in the database, no longer live), the conflict is
    recorded with both values and both ids, and the new memory is
    the live one. When there is no contradiction, ``conflict`` is
    None and this is a plain :meth:`store.add_memory` — including
    its duplicate guard, so re-stating the same fact returns the
    existing id and records no conflict.
    """
    ensure_schema(store)
    parsed = parse_fact(text)
    memory_id = store.add_memory(text=text, category=category,
                                 source=source, confidence=confidence)
    if parsed is None:
        return {"memory_id": memory_id, "conflict": None}
    attribute, value = parsed
    conflict_row = None
    conflict_old_value = None
    for row in store.list_memories(limit=10000):
        if row["id"] == memory_id:
            continue
        other = parse_fact(row["text"])
        if other is None:
            continue
        old_attr, old_value = other
        if old_attr == attribute and old_value != value:
            conflict_row = row
            conflict_old_value = old_value
            break
    if conflict_row is None or conflict_old_value is None:
        return {"memory_id": memory_id, "conflict": None}
    store.supersede_memory(conflict_row["id"], memory_id)
    cur = store.conn.execute(
        "INSERT INTO memory_conflicts(attribute, old_memory_id,"
        " new_memory_id, old_value, new_value, detected_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (attribute, conflict_row["id"], memory_id,
         conflict_old_value, value, _now()),
    )
    store.conn.commit()
    return {
        "memory_id": memory_id,
        "conflict": {
            "id": int(cur.lastrowid),
            "attribute": attribute,
            "old_memory_id": conflict_row["id"],
            "new_memory_id": memory_id,
            "old_value": conflict_old_value,
            "new_value": value,
            "detected_at": _now(),
            "resolution": "newer_preferred",
        },
    }


def list_conflicts(store, attribute: str | None = None) -> list[dict]:
    """All recorded conflicts, newest first (optionally one attribute)."""
    ensure_schema(store)
    if attribute:
        rows = store.conn.execute(
            "SELECT * FROM memory_conflicts WHERE attribute = ?"
            " ORDER BY id DESC", (attribute,)).fetchall()
    else:
        rows = store.conn.execute(
            "SELECT * FROM memory_conflicts ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


def conflict_count(store) -> int:
    """Number of recorded conflicts."""
    ensure_schema(store)
    row = store.conn.execute(
        "SELECT COUNT(*) FROM memory_conflicts").fetchone()
    return int(row[0])


def current_answer(store, attribute: str) -> dict | None:
    """The live value for ``attribute``, with its conflict history.

    Returns ``{"attribute", "value", "memory_id",
    "has_conflict", "previous_values": [...]}`` or None when no
    live memory carries that attribute. ``has_conflict`` is True
    when an older value was superseded for this attribute — the
    caller should say so instead of answering as if the value had
    never changed.
    """
    ensure_schema(store)
    attribute = _normalise_attribute(attribute)
    live = None
    for row in store.list_memories(limit=10000):
        parsed = parse_fact(row["text"])
        if parsed is not None and parsed[0] == attribute:
            live = (row, parsed[1])
            break
    if live is None:
        return None
    row, value = live
    conflicts = list_conflicts(store, attribute=attribute)
    previous = [c["old_value"] for c in conflicts]
    return {
        "attribute": attribute,
        "value": value,
        "memory_id": row["id"],
        "has_conflict": bool(conflicts),
        "previous_values": previous,
    }


__all__ = [
    "conflict_count",
    "current_answer",
    "ensure_schema",
    "find_conflict",
    "list_conflicts",
    "parse_fact",
    "record_fact",
]
