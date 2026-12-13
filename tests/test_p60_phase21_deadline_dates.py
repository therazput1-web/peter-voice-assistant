"""PETER 6.0 Phase 21 — CI date-dependence fix (run 48755512035).

Phase 20's tf34/tf38 fixes worked in CI, but the run on the Phase 20
final head failed with 6 failures, all the same deadline-date issue
in the three v33 test files (test_parse_deadline +
test_deadline_handlers in each). They passed on 10 Dec 2026 and broke
on 11 Dec: the tests parsed a bare "10 december" deadline and
asserted the fixed date 2026-12-10 against the real clock.

Root cause: a TEST bug, not a parser bug. A bare day without a year
means its next occurrence — that is the documented contract in
peter/deadlines.py ("A date without a year means the next occurrence
of that day") and it is pinned hermetically by the Phase 6 test
test_parse_date_past_day_without_year_rolls_to_next_year. It is also
the right product behaviour: the handlers store reminders for
upcoming deadlines/exams, so "assignment dbms 10 december" said on
11 December means the next 10 December; overdue items arise by time
passing after storage, and upcoming_deadlines includes those. The
failing tests simply forgot to pin the clock, unlike test_parse_date
in the same files, which always passed ``today``.

Fix: ``parse_deadline`` gained the same optional ``today`` parameter
``parse_date`` already had (in both peter/deadlines.py and its
Android mirror android/pa_core/local_stores.py), and the three v33
files now pin the reference day (directly, and via monkeypatched
wrappers around the real functions for the handler tests). The same
time-bomb was also sitting in the benchmark: prompt rw06 ("assignment
maths homework 10 december") expected the reply to contain the fixed
ISO date "2026-12-10", which stopped being true on 11 Dec 2026; its
expected value is now the month-day fragment "12-10". The tests
below pin the contract at the deadline layer so it cannot silently
regress: bare dates roll forward, explicit years never do, the
handler flow stores/lists/counts down the exact dates on a pinned
clock, and no prompt expectation contains a fixed ISO date.

No prompts were added or changed in this phase (1576 stands).
No held-out evaluation data was read or run.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from peter import skills, skills_study  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.deadlines import (  # noqa: E402
    exam_countdown,
    list_deadlines,
    parse_date,
    parse_deadline,
    upcoming_deadlines,
)
from peter.strings import get  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")


class _Ctx:
    """Minimal handler context (say/t/lang/project_root/config)."""

    lang = "en"

    def __init__(self, project_root="."):
        self.project_root = project_root
        self.config = Config.load(None)
        self.said = []

    def t(self, key, **kwargs):
        return get(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)


# ------------------------------------------------- parse_deadline clock


def test_parse_deadline_bare_day_before_it_arrives() -> None:
    subject, date = parse_deadline(
        "assignment dbms 10 december note rakhna",
        today=datetime.date(2026, 11, 29),
    )
    assert subject == "dbms"
    assert date == datetime.date(2026, 12, 10)


def test_parse_deadline_bare_day_rolls_to_next_year() -> None:
    # The exact CI failure: on 11 Dec 2026 the bare "10 december"
    # deadline is next year's, by contract.
    subject, date = parse_deadline(
        "assignment dbms 10 december note rakhna",
        today=datetime.date(2026, 12, 11),
    )
    assert subject == "dbms"
    assert date == datetime.date(2027, 12, 10)


def test_parse_deadline_explicit_year_never_rolls() -> None:
    # An explicit year is honoured even when it is already past —
    # only bare days roll to their next occurrence.
    subject, date = parse_deadline(
        "assignment dbms 10 december 2026 note rakhna",
        today=datetime.date(2026, 12, 11),
    )
    assert subject == "dbms"
    assert date == datetime.date(2026, 12, 10)


# ------------------------------------------------------- handler clock


def test_deadline_handlers_on_a_pinned_clock(tmp_path, monkeypatch) -> None:
    today = datetime.date(2026, 11, 29)
    monkeypatch.setattr(
        skills_study,
        "parse_deadline",
        lambda text, _real=parse_deadline: _real(text, today=today),
    )
    monkeypatch.setattr(
        skills_study,
        "parse_date",
        lambda text, _real=parse_date: _real(text, today),
    )
    monkeypatch.setattr(
        skills_study,
        "upcoming_deadlines",
        lambda path, store=None, _real=upcoming_deadlines: _real(path, today=today, store=store),
    )
    monkeypatch.setattr(
        skills_study,
        "exam_countdown",
        lambda path, store=None, _real=exam_countdown: _real(path, today=today, store=store),
    )
    ctx = _Ctx(str(tmp_path))
    skills.deadline_add(ctx, "assignment dbms 10 december note rakhna")
    assert any("dbms" in line and "2026-12-10" in line for line in ctx.said)
    skills.deadline_list(ctx, "my deadlines")
    assert any("dbms" in line and "2026-12-10" in line for line in ctx.said)
    skills.exam_set(ctx, "mera exam 15 december")
    assert any("2026-12-15" in line for line in ctx.said)
    skills.exam_countdown_handler(ctx, "exam countdown")
    # 29 Nov -> 15 Dec is exactly 16 days.
    assert any("16 days" in line for line in ctx.said)
    stored = list_deadlines(str(tmp_path / "deadlines.json"))
    assert {entry["date"] for entry in stored} == {"2026-12-10", "2026-12-15"}


# ------------------------------------------- phase scope: prompts stand


def test_prompt_count_unchanged() -> None:
    with open(PROMPTS_PATH, encoding="utf-8") as handle:
        assert len(json.load(handle)) == 1576


def test_no_prompt_expectation_pins_an_iso_date() -> None:
    # rw06 expected "2026-12-10" for a bare "10 december" prompt and
    # broke the day the reply's year rolled to 2027. A fixed ISO date
    # in an expectation is a calendar time-bomb; use a month-day
    # fragment or a date-independent phrase instead.
    with open(PROMPTS_PATH, encoding="utf-8") as handle:
        prompts = json.load(handle)
    offenders = [
        prompt["id"]
        for prompt in prompts
        for expected in prompt.get("expected") or []
        if re.search(r"20\d\d-\d\d-\d\d", str(expected))
    ]
    assert offenders == []
