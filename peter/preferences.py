"""Preference learning (PETER 5.0, Section 10, item 10.10).

Routine learning (:mod:`peter.proactive.routines`,
:mod:`peter.routine`) counts *when* the user does things. It never
learns *what the user prefers* — when Peter offers two options and
the user repeatedly picks one, that choice was thrown away. This
module keeps it.

The rule is deliberately conservative, because a wrong "learned
preference" is worse than none:

- A preference is only reported after ``min_observations`` (3)
  recorded choices in the same context.
- The winning option must hold at least ``min_share`` (0.6) of
  those choices — a 2–1 split is noise, not a preference.
- Confidence grows with evidence: share * (1 - 1/(n+1)), so 3/3
  is less confident than 9/10, and the number is always shown
  with the preference instead of hidden behind a bare label.

Counts live in the local store (``preferences`` table, created on
first use), never leave the device, and are deleted by the same
wipe as the rest of the store. Recording a choice is opt-in in
the same sense as routine learning: the caller only records
choices the user actually made in front of Peter.
"""

from __future__ import annotations

_PREFERENCES_SCHEMA = """
CREATE TABLE IF NOT EXISTS preferences (
    context TEXT NOT NULL,
    option_text TEXT NOT NULL,
    chosen_count INTEGER NOT NULL DEFAULT 0,
    shown_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (context, option_text)
);
"""

MIN_OBSERVATIONS = 3
MIN_SHARE = 0.6


def ensure_schema(store) -> None:
    """Create the ``preferences`` table if it is missing."""
    store.conn.executescript(_PREFERENCES_SCHEMA)
    store.conn.commit()


class PreferenceLearner:
    """Learn per-context preferences from repeated user choices."""

    def __init__(self, store) -> None:
        self.store = store
        ensure_schema(store)

    def record_choice(self, context: str, chosen: str,
                      options_shown: list[str] | None = None) -> None:
        """Record that the user picked ``chosen`` in ``context``.

        ``options_shown`` lists every option that was offered (the
        chosen one included); each shown option's ``shown_count``
        rises by one, and only the chosen option's ``chosen_count``
        rises. When ``options_shown`` is omitted, only the chosen
        option is counted. Empty context/choice raises ValueError.
        """
        context = (context or "").strip()
        chosen = (chosen or "").strip()
        if not context:
            raise ValueError("preference context must not be empty")
        if not chosen:
            raise ValueError("chosen option must not be empty")
        shown = options_shown or [chosen]
        shown = [str(o).strip() for o in shown if str(o).strip()]
        if chosen not in shown:
            shown.append(chosen)
        for option in shown:
            self.store.conn.execute(
                "INSERT INTO preferences(context, option_text,"
                " chosen_count, shown_count) VALUES (?, ?, 0, 0)"
                " ON CONFLICT(context, option_text) DO NOTHING",
                (context, option),
            )
        self.store.conn.execute(
            "UPDATE preferences SET chosen_count = chosen_count + 1,"
            " shown_count = shown_count + 1"
            " WHERE context = ? AND option_text = ?",
            (context, chosen),
        )
        for option in shown:
            if option == chosen:
                continue
            self.store.conn.execute(
                "UPDATE preferences SET shown_count = shown_count + 1"
                " WHERE context = ? AND option_text = ?",
                (context, option),
            )
        self.store.conn.commit()

    def _rows(self, context: str) -> list[dict]:
        rows = self.store.conn.execute(
            "SELECT * FROM preferences WHERE context = ?"
            " ORDER BY chosen_count DESC, option_text ASC",
            (context,)).fetchall()
        return [dict(r) for r in rows]

    def get_preference(self, context: str) -> dict | None:
        """The learned preference for ``context``, or None.

        Returns ``{"context", "option", "chosen_count",
        "total_choices", "share", "confidence"}`` when the top
        option meets :data:`MIN_OBSERVATIONS` and
        :data:`MIN_SHARE`; otherwise None — "not enough data" is
        reported as no preference, never as a guess.
        """
        rows = self._rows((context or "").strip())
        total = sum(r["chosen_count"] for r in rows)
        if total < MIN_OBSERVATIONS or not rows:
            return None
        top = rows[0]
        share = top["chosen_count"] / total if total else 0.0
        if share < MIN_SHARE:
            return None
        confidence = round(share * (1.0 - 1.0 / (total + 1.0)), 4)
        return {
            "context": (context or "").strip(),
            "option": top["option_text"],
            "chosen_count": top["chosen_count"],
            "total_choices": total,
            "share": round(share, 4),
            "confidence": confidence,
        }

    def list_preferences(self) -> list[dict]:
        """Every learned preference across contexts (empty when none)."""
        contexts = [r[0] for r in self.store.conn.execute(
            "SELECT DISTINCT context FROM preferences").fetchall()]
        out = []
        for context in sorted(contexts):
            preference = self.get_preference(context)
            if preference is not None:
                out.append(preference)
        return out

    def choice_counts(self, context: str) -> list[dict]:
        """Raw counts per option in ``context`` (for inspection)."""
        return self._rows((context or "").strip())

    def forget_context(self, context: str) -> int:
        """Delete all counts for ``context``; returns rows removed."""
        cur = self.store.conn.execute(
            "DELETE FROM preferences WHERE context = ?",
            ((context or "").strip(),))
        self.store.conn.commit()
        return cur.rowcount


__all__ = [
    "MIN_OBSERVATIONS",
    "MIN_SHARE",
    "PreferenceLearner",
    "ensure_schema",
]
