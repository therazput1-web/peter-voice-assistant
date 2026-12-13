"""Local JSON stores (moved verbatim from ``android/peter_android.py``).

Phone-only JSON files (``expenses.json``, ``deadlines.json``,
``study.json``) plus the tiny ``load_json_file`` / ``save_json_file``
primitives they are built on. Mirrors ``peter/expenses.py``,
``peter/deadlines.py`` and ``peter/study.py`` on the laptop side.
"""

from __future__ import annotations

import datetime
import json
import re
import threading


# --- JSON file helpers -------------------------------------------------------

def load_json_file(path: str):
    """Load a JSON file; {} when it is missing or broken."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, (dict, list)) else {}
    except (OSError, ValueError):
        return {}


def save_json_file(path: str, data) -> bool:
    """Write JSON to a file. False when it fails."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return True
    except OSError:
        return False


# --- expenses (mirror peter/expenses.py) ------------------------------------

_EXPENSE_AMOUNT_RE = re.compile(r"(\d+(?:\.\d{1,2})?)")
_RUPEE_WORDS = ("rupay", "rupaye", "rupees", "rs", "₹")


def parse_expense(text: str) -> tuple[float, str] | None:
    """Parse "kharcha 100 chai" / "100 rupay kharcha likh lo" -> (100.0, "chai").

    The amount is the first number in the sentence; the note is whatever
    words are left after removing the amount, "kharcha"/"expense" and
    rupee words. Returns None when no amount is found.
    """
    low = (text or "").strip().lower()
    match = _EXPENSE_AMOUNT_RE.search(low)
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


def _load_expenses(path: str) -> list:
    data = load_json_file(path)
    return data if isinstance(data, list) else []


def add_expense(
    path: str, amount: float, note: str = "", when: datetime.datetime | None = None
) -> dict | None:
    """Append one expense. Returns the saved entry or None on failure."""
    when = when or datetime.datetime.now()
    entry = {
        "amount": round(float(amount), 2),
        "note": (note or "").strip(),
        "date": when.strftime("%Y-%m-%d"),
        "time": when.strftime("%H:%M"),
    }
    expenses = _load_expenses(path)
    expenses.append(entry)
    return entry if save_json_file(path, expenses) else None


def delete_expense(path: str, index: int) -> dict | None:
    """Delete the expense at ``index`` (0-based, oldest first). None when invalid."""
    expenses = _load_expenses(path)
    if index < 0 or index >= len(expenses):
        return None
    removed = expenses.pop(index)
    return removed if save_json_file(path, expenses) else None


def expenses_on(path: str, day: datetime.date | None = None) -> list[dict]:
    """Expenses for one day (today by default), oldest first."""
    day = day or datetime.date.today()
    return [e for e in _load_expenses(path) if e.get("date") == day.isoformat()]


def expenses_month(path: str, year: int | None = None, month: int | None = None) -> list[dict]:
    """Expenses for one month (this month by default)."""
    today = datetime.date.today()
    year = year or today.year
    month = month or today.month
    prefix = f"{year:04d}-{month:02d}"
    return [e for e in _load_expenses(path) if str(e.get("date", "")).startswith(prefix)]


def total_expenses(expenses: list[dict]) -> float:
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


def expense_summary(path: str) -> dict:
    """Totals for today + this month + per-note breakdown of the month."""
    today = datetime.date.today()
    month_expenses = expenses_month(path, today.year, today.month)
    return {
        "today": total_expenses(expenses_on(path, today)),
        "month": total_expenses(month_expenses),
        "month_count": len(month_expenses),
        "by_note": totals_by_note(month_expenses),
    }


# --- deadlines + exam countdown (mirror peter/deadlines.py) -----------------

_DEADLINE_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}
_DEADLINE_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

_DEADLINE_DATE_RE = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:\s+(\d{4}))?", re.IGNORECASE
)
_DEADLINE_ISO_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_DEADLINE_DMY_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2,4})")


def parse_date(text: str, today: datetime.date | None = None) -> datetime.date | None:
    """Parse a date from free text. None when nothing parseable is found.

    Understands "10 december", "10 dec", "2026-12-10", "10/12/2026",
    "tomorrow"/"kal", "today"/"aaj" and weekday names. A date without a
    year means the next occurrence of that day.
    """
    today = today or datetime.date.today()
    low = (text or "").strip().lower()
    if "tomorrow" in low or re.search(r"\bkal\b", low):
        return today + datetime.timedelta(days=1)
    if "today" in low or re.search(r"\baaj\b", low):
        return today
    match = _DEADLINE_ISO_RE.search(low)
    if match:
        try:
            return datetime.date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    match = _DEADLINE_DMY_RE.search(low)
    if match:
        day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if year < 100:
            year += 2000
        try:
            return datetime.date(year, month, day)
        except ValueError:
            return None
    match = _DEADLINE_DATE_RE.search(low)
    if match:
        day = int(match.group(1))
        month = _DEADLINE_MONTHS.get(match.group(2).lower())
        if not month:
            return None
        year = int(match.group(3)) if match.group(3) else today.year
        try:
            parsed = datetime.date(year, month, day)
        except ValueError:
            return None
        if not match.group(3) and parsed < today:
            try:
                parsed = datetime.date(year + 1, month, day)
            except ValueError:
                return None
        return parsed
    for name, weekday in _DEADLINE_WEEKDAYS.items():
        if re.search(rf"\bnext\s+{name}\b", low):
            delta = (weekday - today.weekday()) % 7 or 7
            return today + datetime.timedelta(days=delta + 7)
        if re.search(rf"\b{name}\b", low):
            delta = (weekday - today.weekday()) % 7 or 7
            return today + datetime.timedelta(days=delta)
    return None


def parse_deadline(
    text: str, today: datetime.date | None = None
) -> tuple[str, datetime.date] | None:
    """Parse "assignment dbms 10 december yaad rakhna" -> ("dbms", date).

    Returns None when no date is found or the subject is empty.
    ``today`` pins the reference day for bare dates (a day without a
    year means its next occurrence); it exists so tests do not depend
    on the real calendar.
    """
    low = (text or "").strip().lower()
    date = parse_date(low, today)
    if date is None:
        return None
    subject = low
    for word in (
        "assignment", "yaad rakhna", "yaad rakh", "remember", "deadline",
        # "yaad" is translated to "note" before matching, so strip both.
        "note", "rakhna", "rakh",
    ):
        subject = subject.replace(word, " ")
    subject = _DEADLINE_ISO_RE.sub(" ", subject)
    subject = _DEADLINE_DMY_RE.sub(" ", subject)
    subject = _DEADLINE_DATE_RE.sub(" ", subject)
    for name in list(_DEADLINE_MONTHS) + list(_DEADLINE_WEEKDAYS):
        subject = re.sub(rf"\b{name}\b", " ", subject)
    subject = re.sub(r"\b(tomorrow|today|kal|aaj|next)\b", " ", subject)
    subject = " ".join(subject.split()).strip(" .")
    if not subject:
        return None
    return subject, date


def _load_deadlines(path: str) -> list:
    data = load_json_file(path)
    return data if isinstance(data, list) else []


def add_deadline(
    path: str, subject: str, date: datetime.date, kind: str = "assignment"
) -> dict | None:
    """Store one deadline. Returns the saved entry or None on failure."""
    entry = {
        "subject": (subject or "").strip(),
        "date": date.isoformat(),
        "kind": kind,
    }
    deadlines = _load_deadlines(path)
    deadlines.append(entry)
    return entry if save_json_file(path, deadlines) else None


def set_exam(path: str, date: datetime.date, subject: str = "exam") -> dict | None:
    """Store (or replace) the exam date. Only one exam is tracked."""
    deadlines = [e for e in _load_deadlines(path) if e.get("kind") != "exam"]
    entry = {"subject": (subject or "exam").strip(), "date": date.isoformat(), "kind": "exam"}
    deadlines.append(entry)
    return entry if save_json_file(path, deadlines) else None


def list_deadlines(path: str) -> list[dict]:
    """All stored deadlines, soonest first."""
    entries = [e for e in _load_deadlines(path) if e.get("date") and e.get("subject")]
    return sorted(entries, key=lambda e: str(e.get("date")))


def upcoming_deadlines(path: str, days: int = 14, today: datetime.date | None = None) -> list[dict]:
    """Deadlines due within ``days`` (including overdue ones)."""
    today = today or datetime.date.today()
    limit = today + datetime.timedelta(days=days)
    result = []
    for entry in list_deadlines(path):
        try:
            due = datetime.date.fromisoformat(str(entry["date"]))
        except ValueError:
            continue
        if due <= limit:
            result.append({**entry, "days_left": (due - today).days})
    return result


def days_until(date: datetime.date, today: datetime.date | None = None) -> int:
    """Days from today until ``date`` (negative when past)."""
    today = today or datetime.date.today()
    return (date - today).days


def exam_countdown(path: str, today: datetime.date | None = None) -> dict | None:
    """The stored exam entry with days left, or None when no exam is set."""
    today = today or datetime.date.today()
    exams = [e for e in list_deadlines(path) if e.get("kind") == "exam"]
    if not exams:
        return None
    entry = exams[-1]
    try:
        due = datetime.date.fromisoformat(str(entry["date"]))
    except ValueError:
        return None
    return {**entry, "days_left": (due - today).days}


# --- study mode / Pomodoro (mirror peter/study.py) --------------------------

STUDY_FOCUS_SECONDS = 25 * 60
STUDY_BREAK_SECONDS = 5 * 60


def _load_study(path: str) -> dict:
    data = load_json_file(path)
    return data if isinstance(data, dict) else {}


def pomodoros_today(path: str, today: datetime.date | None = None) -> int:
    """Completed focus sessions today."""
    today = today or datetime.date.today()
    data = _load_study(path)
    days = data.get("days", {})
    if not isinstance(days, dict):
        return 0
    try:
        return int(days.get(today.isoformat(), 0))
    except (TypeError, ValueError):
        return 0


def record_pomodoro(path: str, today: datetime.date | None = None) -> int:
    """Count one completed focus session for today. Returns the new total."""
    today = today or datetime.date.today()
    data = _load_study(path)
    days = data.get("days", {})
    if not isinstance(days, dict):
        days = {}
    key = today.isoformat()
    try:
        count = int(days.get(key, 0)) + 1
    except (TypeError, ValueError):
        count = 1
    days[key] = count
    data["days"] = days
    save_json_file(path, data)
    return count


class Pomodoro:
    """One focus session: focus timer, then a break timer.

    ``on_focus_done`` / ``on_break_done`` are called (in timer
    threads) when each part ends. The session records itself in
    ``study.json`` when the focus part finishes.
    """

    def __init__(
        self,
        study_path: str,
        on_focus_done=None,
        on_break_done=None,
        focus_seconds: int = STUDY_FOCUS_SECONDS,
        break_seconds: int = STUDY_BREAK_SECONDS,
    ):
        self.study_path = study_path
        self.on_focus_done = on_focus_done
        self.on_break_done = on_break_done
        self.focus_seconds = focus_seconds
        self.break_seconds = break_seconds
        self.state = "idle"  # idle | focus | break | done
        self._focus_timer: threading.Timer | None = None
        self._break_timer: threading.Timer | None = None

    def start(self) -> bool:
        """Start the focus timer. False when a session is already running."""
        if self.state in ("focus", "break"):
            return False
        self.state = "focus"
        self._focus_timer = threading.Timer(
            self.focus_seconds, self._focus_finished
        )
        self._focus_timer.daemon = True
        self._focus_timer.start()
        return True

    def _focus_finished(self) -> None:
        record_pomodoro(self.study_path)
        self.state = "break"
        if self.on_focus_done is not None:
            self.on_focus_done()
        self._break_timer = threading.Timer(
            self.break_seconds, self._break_finished
        )
        self._break_timer.daemon = True
        self._break_timer.start()

    def _break_finished(self) -> None:
        self.state = "done"
        if self.on_break_done is not None:
            self.on_break_done()

    def stop(self) -> None:
        """Cancel any running timers."""
        for timer in (self._focus_timer, self._break_timer):
            if timer is not None:
                timer.cancel()
        self.state = "idle"
