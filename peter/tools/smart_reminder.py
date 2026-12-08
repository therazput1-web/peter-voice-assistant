"""Tool: smart_reminder — Smart Reminder Engine (Phase 6, 3E.30).

Reminders persist in ``peter.db`` and fire through the durable
scheduler, so they survive restarts. Snooze / done / recurrence
are handled end-to-end here; a snoozed reminder's old job stays
quiet (the service checks the stored effective due on firing).
"""

from __future__ import annotations

import re

from ..proactive.service import ProactiveService, parse_reminder_request
from .registry import Tool, register


def _service(ctx) -> ProactiveService:
    return ProactiveService(
        store=getattr(ctx, "store", None),
        project_root=getattr(ctx, "project_root", None),
        history_path=getattr(ctx, "history_path", None),
    )


def _smart_reminder_handler(ctx, query):
    service = _service(ctx)
    low = (query or "").strip().lower()
    if "list" in low or "show" in low or "my smart reminders" in low:
        ctx.say(service.reminders_text())
        return
    snooze = re.search(r"snooze (?:reminder )?(\d+)(?: by)? (\d+)", low)
    if snooze:
        reminder = service.snooze_reminder(
            int(snooze.group(1)), int(snooze.group(2)))
        if reminder is None:
            ctx.say("I couldn't find that reminder, or it is already done.")
        else:
            ctx.say(
                f"Snoozed '{reminder.title}' until "
                f"{reminder.effective_due.strftime('%a %d %b, %H:%M')}.")
        return
    done = re.search(r"(?:mark )?(?:reminder )?(\d+) (?:as )?done", low)
    if done:
        if service.complete_reminder(int(done.group(1))):
            ctx.say("Reminder marked done.")
        else:
            ctx.say("I couldn't find that reminder.")
        return
    parsed = parse_reminder_request(query)
    if parsed is None:
        ctx.say(
            "Tell me what to remind you about and when — for example, "
            "'remind me to call Alex at 5 pm' or 'remind me to drink "
            "water in 30 minutes'.")
        return
    title, due, recurrence = parsed
    reminder = service.add_reminder(title, due, recurrence)
    recur = (f", repeating {recurrence}" if recurrence != "none" else "")
    ctx.say(
        f"Reminder set: '{reminder.title}' at "
        f"{due.strftime('%a %d %b, %H:%M')}{recur}.")


TOOL = register(
    Tool(
        name="smart_reminder",
        description="Smart reminders: set, snooze, complete and list reminders (durable, recurring)",
        keywords=("remind me", "set a reminder", "add a reminder",
                  "smart reminder",
                  "snooze reminder", "my smart reminders"),
        examples=("remind me to call Alex at 5 pm",
                  "remind me to drink water in 30 minutes",
                  "snooze reminder 2 by 15"),
        permissions=("read", "write"),
        handler=_smart_reminder_handler,
    )
)

__all__ = ["TOOL"]
