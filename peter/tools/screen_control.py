"""Tool: screen_control — act on the phone screen (Phase 5, 1D.1).

Tap, scroll, type, go back/home, or screenshot on the paired
phone through its Accessibility Service. Every request passes
the policy gate twice: once here (the Python port of the Kotlin
gate) and once on the phone itself. Password fields and payment
screens are always refused; actions the user has not opted in
to are refused; a phone that is not connected is reported, never
assumed.

This tool is ``write`` + ``sensitive``: the agent loop only runs
it after the user's explicit confirmation. Typing text needs
that confirmation *again* inside the handler (the query must say
"confirm" or the agent loop must have marked the call
confirmed) — taps, scrolls, back and home are reversible and run
on the loop's confirmation alone.
"""

from __future__ import annotations

import re

from ..android import policy as _policy
from ..android.link import get_link
from ..android.policy import ActionTarget
from .registry import Tool, register


def _bridge(ctx):
    bridge = getattr(ctx, "phone_bridge", None)
    if bridge is not None:
        return bridge
    link = get_link(ctx)
    return link.bridge if link is not None else None


def _confirmed(ctx, query: str) -> bool:
    return "confirm" in (query or "").lower() or bool(
        getattr(ctx, "agent_confirmed", False))


def _say_result(ctx, result, what: str) -> None:
    if result.ok and result.changed:
        ctx.say(f"Done on your phone: {what}.")
    elif result.ok:
        ctx.say(
            f"The phone accepted {what}, but the screen did not change — "
            "treating that as failed, not done."
        )
    else:
        ctx.say(f"Could not do that on your phone: {result.reason}")


def _screen_control_handler(ctx, query):
    bridge = _bridge(ctx)
    if bridge is None:
        ctx.say(
            "No phone is connected. Pair your phone first "
            "(python main.py pairing request) and link it, then ask again."
        )
        return
    low = (query or "").strip().lower()
    # Sync the phone's enabled-action set first (a fresh describe
    # reports it); without this the laptop-side gate would refuse
    # everything on a newly linked phone.
    snapshot = bridge.describe()
    if not snapshot.available:
        ctx.say(f"Your phone screen is not available: {snapshot.describe()}")
        return
    match = re.search(r"(?:tap|click)(?:\s+on my phone)?\s+(\S+)", low)
    if match:
        target_id = match.group(1).strip()
        element = next(
            (el for el in snapshot.elements if el.id == target_id), None)
        if element is None:
            ctx.say(
                f"There is no element {target_id!r} on your phone screen "
                "right now — describe your phone screen first to see the ids."
            )
            return
        if element.is_password:
            ctx.say("I never tap password fields on your phone.")
            return
        result = bridge.perform(
            "CLICK",
            target=ActionTarget(
                package_name=element.package_name,
                class_name=element.class_name,
                is_password_field=element.is_password,
                is_editable=element.editable,
                label=element.label,
                is_payment_screen=_policy.looks_like_payment(element.label),
            ),
            target_id=target_id,
        )
        _say_result(ctx, result, f"tap on {element.label or target_id!r}")
        return
    if "scroll down" in low or "scroll" in low and "up" not in low:
        result = bridge.perform(
            "SCROLL_FORWARD",
            target=ActionTarget(package_name=snapshot.package_name))
        _say_result(ctx, result, "scroll down")
        return
    if "scroll up" in low:
        result = bridge.perform(
            "SCROLL_BACKWARD",
            target=ActionTarget(package_name=snapshot.package_name))
        _say_result(ctx, result, "scroll up")
        return
    if "go back" in low or low.strip() == "back":
        result = bridge.perform(
            "GLOBAL_BACK",
            target=ActionTarget(package_name=snapshot.package_name))
        _say_result(ctx, result, "go back")
        return
    if "go home" in low or "home screen" in low:
        result = bridge.perform(
            "GLOBAL_HOME",
            target=ActionTarget(package_name=snapshot.package_name))
        _say_result(ctx, result, "go to the home screen")
        return
    match = re.search(r"type\s+(.+?)\s+into\s+(\S+)", low)
    if match:
        text, target_id = match.group(1).strip(), match.group(2).strip()
        element = next(
            (el for el in snapshot.elements if el.id == target_id), None)
        if element is None:
            ctx.say(
                f"There is no element {target_id!r} on your phone screen "
                "right now."
            )
            return
        if element.is_password or not element.editable:
            ctx.say(
                "I can only type into an editable field that is not a "
                "password field."
            )
            return
        if not _confirmed(ctx, query):
            ctx.say(
                f"To type {text!r} into {element.label or target_id!r}, "
                "say it again with 'confirm'."
            )
            return
        result = bridge.perform(
            "TYPE_TEXT",
            target=ActionTarget(
                package_name=element.package_name,
                class_name=element.class_name,
                is_password_field=False,
                is_editable=True,
                label=element.label,
            ),
            target_id=target_id,
            text=text,
        )
        _say_result(ctx, result, f"type into {element.label or target_id!r}")
        return
    if "screenshot" in low:
        shot = bridge.screenshot()
        ctx.say(
            "Screenshot taken on your phone."
            if shot.get("ok")
            else f"Could not take a screenshot: {shot.get('reason')}"
        )
        return
    ctx.say(
        "Say what to do on your phone: 'tap 0/1', 'scroll down', "
        "'go back', 'go home', or 'type hello into 0/2 confirm'."
    )


TOOL = register(
    Tool(
        name="screen_control",
        description="Phone app control through Accessibility: tap, scroll, type, back, home",
        keywords=("tap on my phone", "click on my phone", "scroll on my phone",
                  "go back on my phone", "go home on my phone",
                  "type on my phone", "phone tap", "tap 0/"),
        examples=("tap on my phone 0/1", "scroll down on my phone",
                  "go back on my phone"),
        permissions=("write", "sensitive"),
        handler=_screen_control_handler,
    )
)

__all__ = ["TOOL"]
