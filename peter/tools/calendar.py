"""Tool: calendar — calendar awareness (Phase 5, 1D.3 + G8).

Read and add events on the local calendar, behind the
``calendar`` opt-in. Google Calendar is not wired: it stays
honestly unavailable until the user opts in AND supplies
credentials. Dates are ``YYYY-MM-DD``; times ``HH:MM``.
"""

from __future__ import annotations

import re

from ..android.integrations import (
    GoogleCalendarProvider,
    IntegrationNotEnabled,
    calendar_add,
    calendar_events,
    calendar_upcoming,
)
from ..android.optins import OptInStore
from .registry import Tool, register


def _calendar_handler(ctx, query):
    optins = OptInStore()
    low = (query or "").strip().lower()
    if "google calendar" in low:
        available, reason = GoogleCalendarProvider().available(optins)
        ctx.say(
            "Google Calendar is available."
            if available else f"Google Calendar: {reason}"
        )
        return
    match = re.search(
        r"add (?:to calendar\s+)?(.+?)\s+on\s+(\d{4}-\d{2}-\d{2})"
        r"(?:\s+at\s+(\d{1,2}:\d{2}))?",
        low,
    )
    if match:
        title, date, time = match.groups()
        try:
            event = calendar_add(
                title.strip(), date, time or "", optins=optins)
        except IntegrationNotEnabled as exc:
            ctx.say(str(exc))
            return
        except ValueError as exc:
            ctx.say(f"Could not add that event: {exc}")
            return
        ctx.say(
            f"Added to your calendar: {event['title']} on {event['date']}"
            + (f" at {event['time']}." if event["time"] else ".")
        )
        return
    if "upcoming" in low or "this week" in low or "next" in low:
        try:
            events = calendar_upcoming(days=7, optins=optins)
        except IntegrationNotEnabled as exc:
            ctx.say(str(exc))
            return
        if not events:
            ctx.say("Nothing on your calendar in the next 7 days.")
            return
        ctx.say("Upcoming: " + "; ".join(
            f"{e['title']} on {e['date']}"
            + (f" at {e['time']}" if e.get("time") else "")
            for e in events) + ".")
        return
    match = re.search(r"calendar\s+(?:on\s+)?(\d{4}-\d{2}-\d{2})", low)
    try:
        events = calendar_events(
            match.group(1) if match else None, optins=optins)
    except IntegrationNotEnabled as exc:
        ctx.say(str(exc))
        return
    if not events:
        ctx.say("Nothing on your calendar"
                + (f" on {match.group(1)}." if match else "."))
        return
    ctx.say("Your calendar: " + "; ".join(
        f"{e['title']} on {e['date']}"
        + (f" at {e['time']}" if e.get("time") else "")
        for e in events[:10]) + ".")


TOOL = register(
    Tool(
        name="calendar",
        description="Calendar: list and add events on the local calendar (opt-in)",
        keywords=("my calendar", "calendar today", "upcoming calendar",
                  "add to calendar", "google calendar", "what is on my calendar"),
        examples=("my calendar", "add to calendar dentist on 2026-12-10 at 09:00",
                  "upcoming calendar events"),
        permissions=("write",),
        handler=_calendar_handler,
    )
)

__all__ = ["TOOL"]
