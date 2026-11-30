"""Built-in declarative tools (Phase 1, F1.10; expanded Phase 2, A2.2).

Importing this package registers every tool module below. Keep the
list explicit: a tool exists only when its file is imported here.
"""

from __future__ import annotations

from . import (  # noqa: F401
    about_user,
    alarm,
    automation,
    browser_automation,
    brightness,
    call,
    change_voice,
    coding,
    coding_agent,
    convert,
    cricket,
    date,
    deadline_add,
    deadlines_list,
    desktop,
    desktop_control,
    diary,
    dictionary,
    directions,
    expenses,
    file_intelligence,
    habit_add,
    habits_list,
    hello,
    help,
    history,
    introduce,
    joke,
    morning_briefing,
    news,
    open_file,
    quiz,
    quote,
    recall,
    remember,
    reminders,
    schedule_reminder,
    search_notes,
    speed_test,
    stop,
    system_status,
    take_note,
    time,
    timer,
    train,
    translate,
    vision,
    weather,
    wifi,
    wiki,
)

from .registry import Tool, all_tools, get_tool, register

__all__ = ["Tool", "all_tools", "get_tool", "register"]
