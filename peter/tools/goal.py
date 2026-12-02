"""Tool: goal_track — Goal Tracking (Phase 6, 3E.35).

Goals persist in ``peter.db`` (goals + goal_milestones tables):
add a goal with a numeric target, add progress, complete a
milestone, or list progress and status.
"""

from __future__ import annotations

import datetime as _dt
import re

from ..proactive.service import ProactiveService
from .registry import Tool, register


def _service(ctx) -> ProactiveService:
    return ProactiveService(
        store=getattr(ctx, "store", None),
        project_root=getattr(ctx, "project_root", None),
        history_path=getattr(ctx, "history_path", None),
    )


def _goal_handler(ctx, query):
    service = _service(ctx)
    low = (query or "").strip().lower()
    add = re.search(
        r"add (?:a )?goal (.+?) target (\d+(?:\.\d+)?)\s*([a-z]*)\s*"
        r"(?:by (\d{4}-\d{2}-\d{2}))?$", low)
    if add:
        title, target, unit, deadline = add.groups()
        when = None
        if deadline:
            try:
                when = _dt.date.fromisoformat(deadline)
            except ValueError:
                ctx.say(f"That deadline date didn't parse: {deadline}.")
                return
        goal = service.add_goal(title.strip(), float(target),
                                unit or "", when)
        ctx.say(
            f"Goal added: '{goal.title}' — target "
            f"{goal.target:g} {goal.unit}."
            + (f" Deadline {when.isoformat()}." if when else ""))
        return
    progress = re.search(
        r"(?:add )?progress (\d+) (\d+(?:\.\d+)?)", low)
    if progress:
        goal = service.add_goal_progress(
            int(progress.group(1)), float(progress.group(2)))
        if goal is None:
            ctx.say("I couldn't find that goal.")
        else:
            ctx.say(service.goal_report_text(int(progress.group(1))))
        return
    milestone = re.search(r"milestone (\d+) (.+)", low)
    if milestone:
        if service.complete_goal_milestone(
                int(milestone.group(1)), milestone.group(2).strip()):
            ctx.say("Milestone marked done.")
        else:
            ctx.say("I couldn't find that goal or milestone.")
        return
    report = re.search(r"goal (\d+)", low)
    if report:
        ctx.say(service.goal_report_text(int(report.group(1))))
        return
    ctx.say(service.goals_text())


TOOL = register(
    Tool(
        name="goal_track",
        description="Goal tracking: add goals, add progress, complete milestones, see status",
        keywords=("my goals", "add a goal", "goal progress",
                  "track my goal", "mere goals"),
        examples=("my goals", "add a goal read 12 books target 12 books"),
        permissions=("read", "write"),
        handler=_goal_handler,
    )
)

__all__ = ["TOOL"]
