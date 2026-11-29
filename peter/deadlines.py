"""Assignment deadlines and exam countdown (v3.3.0).

"assignment dbms 10 december yaad rakhna" stores a deadline in a
local-only ``deadlines.json`` (gitignored, never pushed). The morning
briefing lists upcoming deadlines, "exam countdown" speaks the days
left to a stored exam date, and "my assignments" lists everything due.

Dates are parsed leniently: "10 december", "10 dec", "2026-12-10",
"10/12/2026", "tomorrow", "kal", "next monday". A date without a year
means the next occurrence of that day (this year, or next year when it
already passed).
"""

from __future__ import annotations

import datetime
import re

from .features import load_json_file, save_json_file

DEADLINES_FILE = "deadlines.json"

_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}
_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

_DATE_RE = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:\s+(\d{4}))?", re.IGNORECASE
)
_ISO_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_DMY_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2,4})")


def parse_date(text: str, today: datetime.date | None = None) -> datetime.date | None:
    """Parse a date from free text. None when nothing parseable is found."""
    today = today or datetime.date.today()
    low = (text or "").strip().lower()
    if "tomorrow" in low or re.search(r"\bkal\b", low):
        return today + datetime.timedelta(days=1)
    if "today" in low or re.search(r"\baaj\b", low):
        return today
    match = _ISO_RE.search(low)
    if match:
        try:
            return datetime.date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    match = _DMY_RE.search(low)
    if match:
        day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if year < 100:
            year += 2000
        try:
            return datetime.date(year, month, day)
        except ValueError:
            return None
    match = _DATE_RE.search(low)
    if match:
        day = int(match.group(1))
        month = _MONTHS.get(match.group(2).lower())
        if not month:
            return None
        year = int(match.group(3)) if match.group(3) else today.year
        try:
            parsed = datetime.date(year, month, day)
        except ValueError:
            return None
        if not match.group(3) and parsed < today:
            # No year given and the day already passed: next year.
            try:
                parsed = datetime.date(year + 1, month, day)
            except ValueError:
                return None
        return parsed
    for name, weekday in _WEEKDAYS.items():
        if re.search(rf"\bnext\s+{name}\b", low):
            delta = (weekday - today.weekday()) % 7 or 7
            return today + datetime.timedelta(days=delta + 7)
        if re.search(rf"\b{name}\b", low):
            delta = (weekday - today.weekday()) % 7 or 7
            return today + datetime.timedelta(days=delta)
    return None


def parse_deadline(text: str) -> tuple[str, datetime.date] | None:
    """Parse "assignment dbms 10 december yaad rakhna" -> ("dbms", date).

    Returns None when no date is found or the subject is empty.
    """
    low = (text or "").strip().lower()
    date = parse_date(low)
    if date is None:
        return None
    subject = low
    for word in (
        "assignment", "yaad rakhna", "yaad rakh", "remember", "deadline",
        # "yaad" is translated to "note" before matching, so strip both.
        "note", "rakhna", "rakh",
    ):
        subject = subject.replace(word, " ")
    subject = _ISO_RE.sub(" ", subject)
    subject = _DMY_RE.sub(" ", subject)
    subject = _DATE_RE.sub(" ", subject)
    for name in list(_MONTHS) + list(_WEEKDAYS):
        subject = re.sub(rf"\b{name}\b", " ", subject)
    subject = re.sub(r"\b(tomorrow|today|kal|aaj|next)\b", " ", subject)
    subject = " ".join(subject.split()).strip(" .")
    if not subject:
        return None
    return subject, date


def _load(path: str) -> list:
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
    deadlines = _load(path)
    deadlines.append(entry)
    return entry if save_json_file(path, deadlines) else None


def set_exam(path: str, date: datetime.date, subject: str = "exam") -> dict | None:
    """Store (or replace) the exam date. Only one exam is tracked."""
    deadlines = [e for e in _load(path) if e.get("kind") != "exam"]
    entry = {"subject": (subject or "exam").strip(), "date": date.isoformat(), "kind": "exam"}
    deadlines.append(entry)
    return entry if save_json_file(path, deadlines) else None


def list_deadlines(path: str) -> list[dict]:
    """All stored deadlines, soonest first."""
    entries = [e for e in _load(path) if e.get("date") and e.get("subject")]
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
