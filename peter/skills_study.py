"""Study mode + deadlines + exam handlers.

Moved verbatim from ``peter/skills.py`` (P6 item 130). Importing this
module registers the handlers into the shared ``COMMANDS`` list
(``peter/skill_registry.py``) in their original position.
"""

from __future__ import annotations

import os

from .deadlines import (
    DEADLINES_FILE,
    add_deadline,
    exam_countdown,
    parse_date,
    parse_deadline,
    set_exam,
    upcoming_deadlines,
)
from .skill_registry import command
from .study import STUDY_FILE, Pomodoro, pomodoros_today


# ------------------------------------------------------------- study mode


def _study_focus_done(ctx) -> None:
    ctx.say(ctx.t("study_focus_done"))


def _study_break_done(ctx) -> None:
    ctx.say(ctx.t("study_break_done"))


@command(["study mode", "padhai mode", "focus mode"], "Start a 25-minute Pomodoro focus timer")
def study_mode(ctx, query):
    pomodoro = getattr(ctx, "_pomodoro", None)
    if pomodoro is not None and pomodoro.state in ("focus", "break"):
        ctx.say(ctx.t("study_already"))
        return
    pomodoro = Pomodoro(
        os.path.join(ctx.project_root, STUDY_FILE),
        on_focus_done=lambda: _study_focus_done(ctx),
        on_break_done=lambda: _study_break_done(ctx),
    )
    ctx._pomodoro = pomodoro
    pomodoro.start()
    ctx.say(ctx.t("study_started", minutes=pomodoro.focus_seconds // 60))


@command(["study stop", "stop study", "padhai band"], "Stop the focus timer")
def study_stop(ctx, query):
    pomodoro = getattr(ctx, "_pomodoro", None)
    if pomodoro is None or pomodoro.state not in ("focus", "break"):
        ctx.say(ctx.t("study_stopped"))
        return
    pomodoro.stop()
    ctx.say(ctx.t("study_stopped"))


@command(["pomodoro", "kitne pomodoro"], "How many focus sessions completed today")
def study_today(ctx, query):
    count = pomodoros_today(os.path.join(ctx.project_root, STUDY_FILE))
    ctx.say(ctx.t("study_today", count=count))


# ------------------------------------------------------------- deadlines + exam


@command(["assignment", "deadline", "yaad rakhna"], "Remember an assignment deadline")
def deadline_add(ctx, query):
    parsed = parse_deadline(query)
    if not parsed:
        # "my deadlines" / "deadlines" with no date is a list request,
        # not a new deadline (it contains the "deadline" keyword too).
        if (
            any(word in query for word in ("my deadlines", "upcoming", "list", "show"))
            or query.strip() in ("deadline", "deadlines")
        ):
            return deadline_list(ctx, query)
        ctx.say(ctx.t("deadline_how"))
        return
    subject, date = parsed
    path = os.path.join(ctx.project_root, DEADLINES_FILE)
    if add_deadline(path, subject, date,
                    store=getattr(ctx, "store", None)) is None:
        ctx.say(ctx.t("deadline_how"))
        return
    ctx.say(ctx.t("deadline_saved", subject=subject, date=date.isoformat()))


@command(["my deadlines", "upcoming deadlines", "deadlines list"], "List upcoming deadlines")
def deadline_list(ctx, query):
    items = upcoming_deadlines(os.path.join(ctx.project_root, DEADLINES_FILE),
                               store=getattr(ctx, "store", None))
    if not items:
        ctx.say(ctx.t("deadlines_empty"))
        return
    text = "; ".join(f"{d['subject']} ({d['date']})" for d in items)
    ctx.say(ctx.t("deadlines_list", items=text))


@command(["exam countdown", "exam kitne din", "my exam date",
          "what is my exam date"],
         "Days left to the exam")
def exam_countdown_handler(ctx, query):
    result = exam_countdown(os.path.join(ctx.project_root, DEADLINES_FILE),
                            store=getattr(ctx, "store", None))
    if result is None:
        ctx.say(ctx.t("exam_none"))
        return
    days = result.get("days_left", 0)
    subject = result.get("subject", "exam")
    date = result.get("date", "")
    if days == 0:
        ctx.say(ctx.t("exam_countdown_today", subject=subject))
    else:
        ctx.say(ctx.t("exam_countdown", days=days, subject=subject, date=date))


@command(["exam date", "set exam", "mera exam", "exam on", "exam "], "Store the exam date")
def exam_set(ctx, query):
    date = parse_date(query)
    if date is None:
        ctx.say(ctx.t("deadline_how"))
        return
    path = os.path.join(ctx.project_root, DEADLINES_FILE)
    if set_exam(path, date, store=getattr(ctx, "store", None)) is None:
        ctx.say(ctx.t("deadline_how"))
        return
    ctx.say(ctx.t("exam_set", subject="exam", date=date.isoformat()))
