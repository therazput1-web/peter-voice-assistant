"""Daily AI Planner (PETER 4.0, Phase 6, item 3E.29).

Builds a day plan from structured inputs passed in as data — tasks
with deadlines, habits and routines. Pure logic: there is no live
calendar access here, no network, and no file I/O. The caller is
responsible for supplying the inputs (from the user's own data, with
their opt-in); this module only prioritises and lays them out in
time blocks.

Prioritisation (highest first):
  1. overdue tasks (due before the plan date),
  2. tasks due today,
  3. ``must_do`` tasks,
  4. higher ``priority`` (1-5), then sooner deadline, then longer
     estimate (so big work is not starved by small work).

Habits are anchored at their preferred time when that slot is free;
otherwise they are placed in the first free gap that fits. Anything
that does not fit inside the day window is reported in
``unscheduled`` with a reason instead of being silently dropped.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field

__all__ = [
    "TaskInput",
    "HabitInput",
    "TimeBlock",
    "DayPlan",
    "build_day_plan",
    "plan_summary",
]

_DEFAULT_START = "09:00"
_DEFAULT_END = "21:00"


@dataclass(frozen=True)
class TaskInput:
    """One task to place in the day plan.

    ``due`` is a date (or None for no deadline); ``priority`` is
    1 (lowest) to 5 (highest); ``estimated_minutes`` must be > 0.
    """

    title: str
    estimated_minutes: int
    due: _dt.date | None = None
    priority: int = 3
    must_do: bool = False
    kind: str = "task"

    def __post_init__(self) -> None:
        if not (self.title or "").strip():
            raise ValueError("task title must not be empty")
        if self.estimated_minutes <= 0:
            raise ValueError("estimated_minutes must be positive")
        if not 1 <= self.priority <= 5:
            raise ValueError("priority must be between 1 and 5")


@dataclass(frozen=True)
class HabitInput:
    """One habit to anchor in the day plan.

    ``preferred_time`` is "HH:MM" (24-hour clock); ``minutes`` > 0.
    """

    name: str
    preferred_time: str
    minutes: int = 30

    def __post_init__(self) -> None:
        if not (self.name or "").strip():
            raise ValueError("habit name must not be empty")
        if self.minutes <= 0:
            raise ValueError("minutes must be positive")
        _parse_hhmm(self.preferred_time)  # raises ValueError if malformed


@dataclass(frozen=True)
class TimeBlock:
    """One scheduled block: what, when, and why it is there."""

    title: str
    start: _dt.datetime
    end: _dt.datetime
    kind: str  # "task" | "study" | "habit" | "busy" | "break"
    reason: str = ""

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


@dataclass
class DayPlan:
    """The result of :func:`build_day_plan`."""

    date: _dt.date
    blocks: list[TimeBlock] = field(default_factory=list)
    unscheduled: list[dict] = field(default_factory=list)

    @property
    def scheduled_minutes(self) -> int:
        return sum(b.minutes for b in self.blocks if b.kind != "break")

    @property
    def free_minutes(self) -> int:
        return sum(b.minutes for b in self.blocks if b.kind == "break")


def _parse_hhmm(value: str) -> _dt.time:
    try:
        hour, minute = value.split(":")
        return _dt.time(int(hour), int(minute))
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"expected HH:MM, got {value!r}") from exc


def _score(task: TaskInput, plan_date: _dt.date) -> tuple:
    """Sort key: smaller tuples schedule first."""
    if task.due is None:
        urgency = 2
        days_left = 10_000
    elif task.due < plan_date:
        urgency = 0  # overdue
        days_left = (task.due - plan_date).days
    elif task.due == plan_date:
        urgency = 1  # due today
        days_left = 0
    else:
        urgency = 2
        days_left = (task.due - plan_date).days
    return (
        urgency,
        0 if task.must_do else 1,
        -task.priority,
        days_left,
        -task.estimated_minutes,
        task.title.lower(),
    )


def _overlaps(start: _dt.datetime, end: _dt.datetime,
              blocks: list[TimeBlock]) -> bool:
    return any(start < b.end and end > b.start for b in blocks)


def _first_gap(blocks: list[TimeBlock], start: _dt.datetime,
               end: _dt.datetime, minutes: int) -> _dt.datetime | None:
    """Earliest start >= ``start`` where ``minutes`` fit before ``end``."""
    cursor = start
    for block in sorted(blocks, key=lambda b: b.start):
        if block.start >= cursor:
            if (block.start - cursor).total_seconds() >= minutes * 60:
                return cursor
            cursor = max(cursor, block.end)
        elif block.end > cursor:
            cursor = block.end
    if (end - cursor).total_seconds() >= minutes * 60:
        return cursor
    return None


def build_day_plan(
    plan_date: _dt.date,
    tasks: list[TaskInput] | None = None,
    habits: list[HabitInput] | None = None,
    day_start: str = _DEFAULT_START,
    day_end: str = _DEFAULT_END,
    break_minutes: int = 10,
    busy: list[tuple[_dt.datetime, _dt.datetime, str]] | None = None,
) -> DayPlan:
    """Build a day plan for ``plan_date``.

    ``tasks`` and ``habits`` are data supplied by the caller. The day
    runs from ``day_start`` to ``day_end`` ("HH:MM"). A short break
    (``break_minutes``, 0 to disable) is inserted between consecutive
    work blocks. ``busy`` is a list of fixed (start, end, title)
    blocks the caller already knows about — e.g. calendar events
    supplied only when the user opted calendar in (Phase 6): they
    reserve their slot and are never moved. Returns a
    :class:`DayPlan`; nothing is executed and nothing is written
    anywhere.
    """
    start_time = _parse_hhmm(day_start)
    end_time = _parse_hhmm(day_end)
    day_start_dt = _dt.datetime.combine(plan_date, start_time)
    day_end_dt = _dt.datetime.combine(plan_date, end_time)
    if day_end_dt <= day_start_dt:
        raise ValueError("day_end must be after day_start")
    if break_minutes < 0:
        raise ValueError("break_minutes must not be negative")

    plan = DayPlan(date=plan_date)
    blocks: list[TimeBlock] = []

    # Busy blocks first: fixed commitments reserve their slot.
    for busy_start, busy_end, busy_title in busy or []:
        if busy_end <= busy_start:
            raise ValueError("busy block end must be after its start")
        if busy_start < day_start_dt or busy_end > day_end_dt:
            plan.unscheduled.append({
                "title": busy_title,
                "kind": "busy",
                "reason": "outside the day window",
            })
            continue
        if _overlaps(busy_start, busy_end, blocks):
            plan.unscheduled.append({
                "title": busy_title,
                "kind": "busy",
                "reason": "overlaps another fixed commitment",
            })
            continue
        blocks.append(TimeBlock(
            title=busy_title, start=busy_start, end=busy_end,
            kind="busy", reason="fixed commitment",
        ))

    # Habits first: anchor each at its preferred time when free.
    for habit in habits or []:
        preferred = _dt.datetime.combine(
            plan_date, _parse_hhmm(habit.preferred_time))
        start = preferred
        end = start + _dt.timedelta(minutes=habit.minutes)
        if start < day_start_dt or end > day_end_dt or _overlaps(
                start, end, blocks):
            gap = _first_gap(blocks, day_start_dt, day_end_dt,
                             habit.minutes)
            if gap is None:
                plan.unscheduled.append({
                    "title": habit.name,
                    "kind": "habit",
                    "reason": "no free slot inside the day window",
                })
                continue
            start = gap
            end = start + _dt.timedelta(minutes=habit.minutes)
        blocks.append(TimeBlock(
            title=habit.name, start=start, end=end, kind="habit",
            reason=f"habit, preferred {habit.preferred_time}",
        ))

    # Tasks in priority order, into the first gap that fits. A short
    # break is reserved after each task so consecutive work blocks
    # are separated; the break is recorded as its own block when it
    # fits without overlapping an already-placed block.
    next_earliest = day_start_dt
    for task in sorted(tasks or [], key=lambda t: _score(t, plan_date)):
        slot = _first_gap(blocks, max(next_earliest, day_start_dt),
                          day_end_dt, task.estimated_minutes)
        if slot is None:
            reason = "does not fit in the remaining day window"
            if task.due is not None and task.due < plan_date:
                reason = "overdue and " + reason
            plan.unscheduled.append({
                "title": task.title,
                "kind": task.kind,
                "reason": reason,
            })
            continue
        start = slot
        end = start + _dt.timedelta(minutes=task.estimated_minutes)
        if task.due is not None and task.due < plan_date:
            why = f"overdue (was due {task.due.isoformat()})"
        elif task.due == plan_date:
            why = "due today"
        elif task.must_do:
            why = "must-do"
        else:
            why = f"priority {task.priority}"
        blocks.append(TimeBlock(
            title=task.title, start=start, end=end, kind=task.kind,
            reason=why,
        ))
        if break_minutes > 0:
            break_start = end
            break_end = end + _dt.timedelta(minutes=break_minutes)
            if break_end <= day_end_dt and not _overlaps(
                    break_start, break_end, blocks):
                blocks.append(TimeBlock(
                    title="Break", start=break_start, end=break_end,
                    kind="break", reason="short break between blocks",
                ))
            next_earliest = break_end
        else:
            next_earliest = end

    blocks.sort(key=lambda b: b.start)

    # A break reserved after the final task is trailing, not between
    # blocks — drop it so the plan ends with real work.
    while blocks and blocks[-1].kind == "break":
        blocks.pop()

    # Label any remaining short natural gap (e.g. before an anchored
    # habit) as a break too.
    if break_minutes > 0 and len(blocks) > 1:
        with_breaks: list[TimeBlock] = []
        for i, block in enumerate(blocks):
            with_breaks.append(block)
            if i + 1 < len(blocks):
                gap_minutes = int((blocks[i + 1].start - block.end)
                                  .total_seconds() // 60)
                if 0 < gap_minutes <= break_minutes * 2:
                    with_breaks.append(TimeBlock(
                        title="Break", start=block.end,
                        end=blocks[i + 1].start, kind="break",
                        reason="short break between blocks",
                    ))
        blocks = with_breaks

    plan.blocks = blocks
    return plan


def plan_summary(plan: DayPlan) -> str:
    """One short human-readable summary of a :class:`DayPlan`."""
    lines = [
        f"Plan for {plan.date.isoformat()}: "
        f"{len([b for b in plan.blocks if b.kind != 'break'])} blocks, "
        f"{plan.scheduled_minutes} minutes scheduled.",
    ]
    for block in plan.blocks:
        lines.append(
            f"{block.start.strftime('%H:%M')}-{block.end.strftime('%H:%M')} "
            f"{block.title} ({block.kind}; {block.reason})"
        )
    for item in plan.unscheduled:
        lines.append(f"Not scheduled: {item['title']} — {item['reason']}.")
    return "\n".join(lines)
