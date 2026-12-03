"""Small deterministic answers (PETER 6.0 Phase 2, F2).

The on-device 1.5B model gets simple reasoning wrong ("५+३" as 15,
"Feb 2028" as 28 days, day arithmetic wrong), so prompts that have
one exact, computable answer are routed here instead of the LLM —
before the router, the web fallback and the LLM path in
:meth:`peter.assistant.Assistant._handle_inner`.

Bounded on purpose — only what is deterministic from the prompt
itself, no fact database:

- simple arithmetic on plain numbers (add / subtract / multiply /
  divide, including Devanagari numerals) is already handled by
  :func:`peter.core.safe_calculate` via the assistant's arithmetic
  branch; this module adds the "percent of" form, which is the same
  multiply/divide on plain numbers;
- simple calendar: days in a month (leap years included, via
  :func:`calendar.monthrange`) and day-of-week arithmetic ("if today
  is Tuesday, what day is it in 3 days", "what day was it
  yesterday", "what day is it tomorrow").

Fact questions ("what is the national animal of India") stay with
the LLM: a facts list would be unmaintainable and would be tuning
to a prompt. This module returns None for anything it cannot
compute exactly, and the caller falls through to the normal path.
"""

from __future__ import annotations

import calendar
import datetime
import re

_WEEKDAYS = (
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
    "sunday",
)

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
    "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
    "november": 11, "december": 12,
}

#: "how many days are there in february 2028" / "days in february
#: 2028" — trailing noise ("umm", "batao" normalised to "tell") is
#: tolerated because this is a search, not a full match. The year is
#: required: without it there is no single answer (leap years).
_DAYS_IN_MONTH_RE = re.compile(
    r"(?:how many days (?:are there )?in|days in)\s+"
    r"(january|february|march|april|may|june|july|august|september|"
    r"october|november|december)\s+(\d{4})\b"
)

#: "if today is tuesday, what day is it in 3 days" / "what day was
#: it 2 days ago" / "what day is it tomorrow" / "what day was it
#: yesterday". The named base day is hypothetical ("if today is
#: Tuesday") and wins over the real today; with no base day the real
#: today is the base.
_DAY_ARITHMETIC_RE = re.compile(
    r"(?:if today is\s+(monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday)[, ]+)?"
    r"what day (?:is it|was it)\s+"
    r"(?:in\s+(\d+)\s+days?|(\d+)\s+days?\s+ago|tomorrow|yesterday)"
)

#: "what is 25 percent of 200" — multiply/divide on plain numbers.
_PERCENT_OF_RE = re.compile(
    r"what is\s+(\d+(?:\.\d+)?)\s*percent of\s+(\d+(?:\.\d+)?)"
)


def _format_number(value: float) -> str:
    """Drop the ".0" (50, not 50.0) — spoken answers stay short."""
    if float(value).is_integer():
        return str(int(value))
    return str(value)


def _days_in_month(query: str) -> str | None:
    """"how many days are there in february 2028" -> "There are 29 ..."."""
    match = _DAYS_IN_MONTH_RE.search(query)
    if not match:
        return None
    month_name, year = match.group(1), int(match.group(2))
    days = calendar.monthrange(year, _MONTHS[month_name])[1]
    return (
        f"There are {days} days in "
        f"{month_name.capitalize()} {year}."
    )


def _day_of_week(query: str) -> str | None:
    """Day-of-week arithmetic, from a named base day or the real today."""
    match = _DAY_ARITHMETIC_RE.search(query)
    if not match:
        return None
    base_name, ahead, behind = match.group(1), match.group(2), match.group(3)
    if base_name is not None:
        base = _WEEKDAYS.index(base_name)
    else:
        base = datetime.date.today().weekday()
    if ahead is not None:
        offset = int(ahead)
    elif behind is not None:
        offset = -int(behind)
    elif "tomorrow" in match.group(0):
        offset = 1
    else:  # "yesterday"
        offset = -1
    return _WEEKDAYS[(base + offset) % 7].capitalize() + "."


def _percent_of(query: str) -> str | None:
    """"what is 25 percent of 200" -> "The answer is 50."."""
    match = _PERCENT_OF_RE.search(query)
    if not match:
        return None
    percent, value = float(match.group(1)), float(match.group(2))
    return f"The answer is {_format_number(percent * value / 100)}."


def answer_deterministic(query: str) -> str | None:
    """The exact answer for a small deterministic prompt, or None.

    ``query`` is the lowercased, Hinglish-normalised command. None
    means "not a deterministic prompt" — the caller falls through
    to the normal router / web / LLM path, which keeps answering
    fact questions.
    """
    low = (query or "").strip().lower()
    if not low:
        return None
    for answer_fn in (_days_in_month, _day_of_week, _percent_of):
        answer = answer_fn(low)
        if answer is not None:
            return answer
    return None
