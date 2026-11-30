"""Expense tracking by voice (v3.3.0).

"100 rupay kharcha likh lo" / "kharcha 100 chai" records an expense
(amount + note + date) in a local-only ``expenses.json`` (gitignored,
never pushed). "aaj ka kharcha", "is mahine ka kharcha" and "kharcha
summary" speak the totals. The file is plain JSON so the user can read
or edit it himself; sync moves it through the existing sync
export/import (see ``peter/sync.py``).
"""

from __future__ import annotations

import datetime
import os
import re

from .features import load_json_file, save_json_file

EXPENSES_FILE = "expenses.json"


def _use_store(store, path: str) -> bool:
    """True when the store holds this domain (Phase 2, A2.11).

    The store is authoritative only once it has rows (migration ran)
    or the JSON file is gone; otherwise the JSON file stays the
    source of truth, so a pre-migration install never splits state.
    """
    if store is None:
        return False
    from .store import table_has_rows

    return table_has_rows(store, "expenses") or not os.path.exists(path)


def _store_rows(store) -> list[dict]:
    rows = store.conn.execute(
        "SELECT id, amount, note, date FROM expenses ORDER BY id"
    ).fetchall()
    return [dict(r) for r in rows]

_AMOUNT_RE = re.compile(r"(\d+(?:\.\d{1,2})?)")
_RUPEE_WORDS = ("rupay", "rupaye", "rupees", "rs", "₹")


def parse_expense(text: str) -> tuple[float, str] | None:
    """Parse "kharcha 100 chai" / "100 rupay kharcha likh lo" -> (100.0, "chai").

    The amount is the first number in the sentence; the note is whatever
    words are left after removing the amount, "kharcha"/"expense" and
    rupee words. Returns None when no amount is found.
    """
    low = (text or "").strip().lower()
    match = _AMOUNT_RE.search(low)
    if not match:
        return None
    try:
        amount = float(match.group(1))
    except ValueError:
        return None
    if amount <= 0:
        return None
    note = low[: match.start()] + " " + low[match.end():]
    for word in ("kharcha", "expense", "likh lo", "likh", "add", "karo", "kar do"):
        note = note.replace(word, " ")
    for word in _RUPEE_WORDS:
        note = re.sub(rf"\b{re.escape(word)}\b", " ", note)
    note = " ".join(note.split()).strip(" .")
    return amount, note


def _load(path: str) -> list:
    data = load_json_file(path)
    return data if isinstance(data, list) else []


def add_expense(
    path: str, amount: float, note: str = "", when: datetime.datetime | None = None,
    store=None,
) -> dict | None:
    """Append one expense. Returns the saved entry or None on failure.

    Phase 2 (A2.11): with ``store`` (a :class:`peter.store.PeterStore`)
    the row goes to ``peter.db`` once the store holds this domain;
    otherwise the JSON file is written, exactly as before. Either way
    the JSON file is kept as a live mirror: it is the file the user
    reads/edits and the file sync exports, so a store write that
    skipped it would silently stop sync from seeing new expenses.
    """
    when = when or datetime.datetime.now()
    entry = {
        "amount": round(float(amount), 2),
        "note": (note or "").strip(),
        "date": when.strftime("%Y-%m-%d"),
        "time": when.strftime("%H:%M"),
    }
    if _use_store(store, path):
        store.conn.execute(
            "INSERT INTO expenses(amount, note, date, created_at) "
            "VALUES (?, ?, ?, ?)",
            (entry["amount"], entry["note"], entry["date"],
             when.strftime("%Y-%m-%d %H:%M:%S")),
        )
        store.conn.commit()
        expenses = _load(path)
        expenses.append(entry)
        save_json_file(path, expenses)  # mirror; the store is authoritative
        return entry
    expenses = _load(path)
    expenses.append(entry)
    return entry if save_json_file(path, expenses) else None


def delete_expense(path: str, index: int, store=None) -> dict | None:
    """Delete the expense at ``index`` (0-based, oldest first). None when invalid."""
    if _use_store(store, path):
        rows = _store_rows(store)
        if index < 0 or index >= len(rows):
            return None
        removed = rows[index]
        store.conn.execute("DELETE FROM expenses WHERE id = ?", (removed["id"],))
        store.conn.commit()
        expenses = _load(path)
        if 0 <= index < len(expenses):
            expenses.pop(index)
            save_json_file(path, expenses)  # mirror; the store is authoritative
        return removed
    expenses = _load(path)
    if index < 0 or index >= len(expenses):
        return None
    removed = expenses.pop(index)
    return removed if save_json_file(path, expenses) else None


def expenses_on(path: str, day: datetime.date | None = None, store=None) -> list[dict]:
    """Expenses for one day (today by default), oldest first."""
    day = day or datetime.date.today()
    if _use_store(store, path):
        return [e for e in _store_rows(store) if e.get("date") == day.isoformat()]
    return [e for e in _load(path) if e.get("date") == day.isoformat()]


def expenses_month(path: str, year: int | None = None, month: int | None = None,
                   store=None) -> list[dict]:
    """Expenses for one month (this month by default)."""
    today = datetime.date.today()
    year = year or today.year
    month = month or today.month
    prefix = f"{year:04d}-{month:02d}"
    if _use_store(store, path):
        return [e for e in _store_rows(store)
                if str(e.get("date", "")).startswith(prefix)]
    return [e for e in _load(path) if str(e.get("date", "")).startswith(prefix)]


def total(expenses: list[dict]) -> float:
    """Sum of amounts (ignores broken entries)."""
    result = 0.0
    for entry in expenses:
        try:
            result += float(entry.get("amount", 0))
        except (TypeError, ValueError):
            continue
    return round(result, 2)


def totals_by_note(expenses: list[dict]) -> dict[str, float]:
    """Total spent per note ("" becomes "other")."""
    totals: dict[str, float] = {}
    for entry in expenses:
        try:
            amount = float(entry.get("amount", 0))
        except (TypeError, ValueError):
            continue
        key = (entry.get("note") or "").strip() or "other"
        totals[key] = round(totals.get(key, 0.0) + amount, 2)
    return totals


def expense_summary(path: str, store=None) -> dict:
    """Totals for today + this month + per-note breakdown of the month."""
    today = datetime.date.today()
    month_expenses = expenses_month(path, today.year, today.month, store=store)
    return {
        "today": total(expenses_on(path, today, store=store)),
        "month": total(month_expenses),
        "month_count": len(month_expenses),
        "by_note": totals_by_note(month_expenses),
    }
