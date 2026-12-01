"""Service handlers: snooze, nudges, Telegram, battery saver.

Moved verbatim from ``peter/skills.py`` (P6 item 130). Importing this
module registers the handlers into the shared ``COMMANDS`` list
(``peter/skill_registry.py``) in their original position.

NOTE: the YouTube-stats and Gmail handlers were moved here first and
then moved BACK to ``peter/skills.py`` — their tests patch
``fetch_channel_stats`` / ``GmailClient`` through the ``skills`` module
namespace, so the handlers must live there to stay patchable.
"""

from __future__ import annotations

import threading

from .features import format_duration, parse_timer
from .skill_registry import command


# ------------------------------------------------------------- snooze


def _snooze(ctx, query):
    """Snooze the reminder/alarm that just fired (v3.4.0)."""
    last = getattr(ctx, "_last_fired", None)
    if not last:
        ctx.say(ctx.t("alarm_snooze_none"))
        return
    seconds = parse_timer(query) or 5 * 60
    label = format_duration(seconds, ctx.lang)
    text = last.get("text") or "reminder"

    def _fire():
        ctx._last_fired = {"kind": "snooze", "text": text}
        ctx.say(ctx.t("reminder_fired", task=text))

    timer = threading.Timer(seconds, _fire)
    timer.daemon = True  # never block exiting the program
    timer.start()
    ctx.say(ctx.t("alarm_snoozed", label=label))


@command(["snooze"], "Snooze the last reminder/alarm (default 5 minutes)")
def snooze(ctx, query):
    _snooze(ctx, query)


# ------------------------------------------------------------- nudges


def _nudges_toggle(ctx, query):
    """Switch proactive nudges on/off (v3.4.0)."""
    if "off" in query or "stop" in query:
        ctx.nudges_enabled = False
        ctx.say(ctx.t("nudges_off"))
    else:
        ctx.nudges_enabled = True
        ctx.say(ctx.t("nudges_on"))


@command(["nudges on", "nudges off", "nudge on", "nudge off"], "Turn proactive nudges on/off")
def nudges_toggle(ctx, query):
    _nudges_toggle(ctx, query)


# ------------------------------------------------------------- Telegram


@command(["telegram"], "Start/stop Peter on Telegram")
def telegram_toggle(ctx, query):
    if "off" in query or "stop" in query:
        stopper = getattr(ctx, "stop_telegram", None)
        if callable(stopper):
            stopper()
        else:
            ctx.say(ctx.t("telegram_stopped"))
        return
    starter = getattr(ctx, "start_telegram", None)
    if callable(starter):
        starter()
    else:
        ctx.say(ctx.t("telegram_no_token"))


# ------------------------------------------------------------- battery saver


def _battery_saver_command(ctx, query):
    """Battery saver on/off/status (v3.4.0). Called from system_status."""
    setter = getattr(ctx, "set_battery_saver", None)
    if "off" in query:
        if callable(setter):
            setter(False)
        else:
            ctx.battery_saver = False
        ctx.say(ctx.t("battery_saver_off"))
    elif "on" in query:
        if callable(setter):
            setter(True)
        else:
            ctx.battery_saver = True
        ctx.say(ctx.t("battery_saver_on"))
    else:
        state = getattr(ctx, "battery_saver", False)
        ctx.say(ctx.t("battery_saver_status", state="on" if state else "off"))
