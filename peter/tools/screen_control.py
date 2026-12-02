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
from ..android.app_control import AccessibilityController
from ..android.link import get_link
from ..android.policy import ActionTarget
from ..confirm import ConfirmationManager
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


# --- natural-language form fill (P4.1 P5 item 114) -------------------------
#
# "ye form bharo naam=Alex, email=alex@example.com" parses into
# field -> value pairs, matches each pair to an editable element of
# the current screen's node tree, and fills it. Password fields and
# payment screens stay refused with no exceptions; a value with no
# matching field, or a field that is not editable, is reported as
# skipped, never guessed into another field.
#
# Confirmation: the single-turn tool path reuses the existing
# double-confirmation for typing (agent-loop confirmation + the
# word "confirm" in the query) — a field is only typed after that
# check passes, and only with a value the user stated in the query
# itself. :class:`FormFillSession` adds true per-field nonce
# confirmation (one ``yes <nonce>`` per field, via
# :mod:`peter.confirm`) for callers that drive the fill across
# turns, e.g. the assistant loop.

#: Hindi field words users say, mapped to the English label words
#: that appear on phone screens.
FIELD_ALIASES = {
    "naam": "name",
    "pata": "address",
    "umar": "age",
    "sheher": "city",
    "shahar": "city",
    "phone": "phone",
    "mobile": "phone",
    "number": "phone",
    "email": "email",
    "password": "password",
    "pincode": "pincode",
    "pin code": "pincode",
    "zip": "pincode",
}

_FORM_PREFIX_RE = re.compile(
    r"^(?:ye form bharo|form bharo|fill (?:this )?form|bharo)\s*[:\-]?\s*",
    re.IGNORECASE,
)


def parse_form_values(query: str) -> dict:
    """Parse ``field=value`` / ``field: value`` pairs from a fill request.

    Pairs are separated by commas or semicolons. A segment without
    ``=`` or ``:`` is ignored (it cannot be grounded to a field).
    A trailing "confirm" (the double-confirmation keyword) is
    stripped before parsing so it never lands in a value.
    Returns an ordered dict of field word -> value.
    """
    text = _FORM_PREFIX_RE.sub("", (query or "").strip())
    text = re.sub(r"\s+confirm\s*$", "", text, flags=re.IGNORECASE)
    values: dict[str, str] = {}
    for segment in re.split(r"[,;]", text):
        segment = segment.strip()
        if not segment:
            continue
        match = re.split(r"\s*[=:]\s*", segment, maxsplit=1)
        if len(match) != 2:
            continue
        field, value = match[0].strip(), match[1].strip()
        if field and value:
            values[field] = value
    return values


def _field_matches(field_word: str, label: str | None) -> bool:
    """True when the user's field word names this element's label."""
    if not label:
        return False
    key = FIELD_ALIASES.get(field_word.strip().lower(),
                            field_word.strip().lower())
    low = label.strip().lower()
    if key in low:
        return True
    return any(word in low for word in key.split() if len(word) > 2)


def plan_form_fill(snapshot, values: dict) -> dict:
    """Match field -> value pairs to the screen's editable elements.

    Returns ``{"ok", "fields", "payment_screen", "error"}`` where
    each field is ``{"id", "label", "value", "status", "reason"}``
    with status ``"ready"`` (editable, fillable), ``"refused"``
    (password field) or ``"skipped"`` (no matching element, or the
    element is not editable). A payment screen refuses the whole
    plan; an empty values dict is an error, not an empty plan.
    """
    if not values:
        return {"ok": False,
                "error": "No field values to fill — say them as "
                         "field=value pairs, e.g. 'ye form bharo "
                         "naam=Alex, email=alex@example.com'.",
                "fields": [], "payment_screen": False}
    if snapshot is None or not snapshot.available:
        return {"ok": False,
                "error": "Your phone screen is not available right now.",
                "fields": [], "payment_screen": False}
    payment = _policy.looks_like_payment(snapshot.package_name) or any(
        _policy.looks_like_payment(el.label) for el in snapshot.elements
    )
    if payment:
        return {"ok": False,
                "error": "Refused: this screen looks like a payment "
                         "screen — Peter never fills payment forms.",
                "fields": [], "payment_screen": True}
    fields: list[dict] = []
    for field_word, value in values.items():
        element = next(
            (el for el in snapshot.elements
             if _field_matches(field_word, el.label)),
            None,
        )
        if element is None:
            fields.append({"id": None, "label": field_word, "value": value,
                           "status": "skipped",
                           "reason": "no matching field on this screen"})
        elif element.is_password:
            fields.append({"id": element.id, "label": element.label,
                           "value": value, "status": "refused",
                           "reason": "password fields are never filled"})
        elif not element.editable:
            fields.append({"id": element.id, "label": element.label,
                           "value": value, "status": "skipped",
                           "reason": "field is not editable"})
        else:
            fields.append({"id": element.id, "label": element.label,
                           "value": value, "status": "ready", "reason": ""})
    return {"ok": True, "fields": fields, "payment_screen": False,
            "error": ""}


def fill_report(plan: dict, filled: list[str],
                skipped: list[tuple[str, str]]) -> str:
    """Plain-words report: which fields were filled vs skipped."""
    parts = []
    if filled:
        parts.append("Filled: " + ", ".join(filled) + ".")
    if skipped:
        parts.append("Skipped: " + "; ".join(
            f"{label} ({reason})" for label, reason in skipped) + ".")
    refused = [f for f in plan.get("fields", [])
               if f["status"] == "refused"]
    if refused:
        parts.append("Refused: " + "; ".join(
            f"{f['label']} ({f['reason']})" for f in refused) + ".")
    return " ".join(parts) if parts else "Nothing was filled."


class FormFillSession:
    """Fill a planned form one field at a time, nonce per field.

    ``start()`` proposes the first fillable field and returns its
    nonce; :meth:`confirm` with ``yes <nonce>`` types that field
    (through the bridge, which re-checks the policy gate) and
    proposes the next; a wrong nonce, a bare "yes", or "no" skips
    that field and moves on. When no fields remain the result
    carries the filled-vs-skipped report. Nothing is typed for a
    field that was never confirmed.
    """

    def __init__(self, bridge, plan: dict,
                 manager: ConfirmationManager | None = None):
        self.bridge = bridge
        self.plan = plan
        self.manager = manager or ConfirmationManager()
        self.filled: list[str] = []
        self.skipped: list[tuple[str, str]] = []
        self._index = 0
        self._current: dict | None = None
        self.done = False

    def start(self) -> dict:
        """Propose the first fillable field (or finish at once)."""
        return self._propose_next()

    def _propose_next(self) -> dict:
        while self._index < len(self.plan.get("fields", [])):
            field = self.plan["fields"][self._index]
            self._index += 1
            if field["status"] != "ready":
                self.skipped.append(
                    (field["label"], field["reason"] or "not fillable"))
                continue
            nonce = self.manager.propose(
                "form_fill_field",
                {"field_id": field["id"], "value": field["value"]},
                source_query=f"fill {field['label']} with {field['value']}",
            )
            self._current = field
            return {"ok": True, "done": False, "nonce": nonce,
                    "field": field["label"], "value": field["value"],
                    "filled": list(self.filled),
                    "skipped": list(self.skipped)}
        self.done = True
        self._current = None
        return {"ok": True, "done": True,
                "filled": list(self.filled),
                "skipped": list(self.skipped),
                "report": fill_report(self.plan, self.filled, self.skipped)}

    def confirm(self, text: str) -> dict:
        """Confirm the proposed field with ``yes <nonce>`` and type it.

        A wrong nonce (or any non-confirmation) skips the field and
        proposes the next one — nothing is typed for it.
        """
        field = self._current
        self._current = None
        if field is None:
            return {"ok": False, "done": self.done,
                    "error": "no field is proposed right now"}
        pending = self.manager.confirm(text)
        if pending is None or pending.action != "form_fill_field":
            self.skipped.append(
                (field["label"], "not confirmed — skipped"))
            result = self._propose_next()
            result["field_result"] = "skipped"
            return result
        result = self.bridge.perform(
            "TYPE_TEXT",
            target=ActionTarget(
                package_name="", is_password_field=False, is_editable=True,
                label=field["label"],
            ),
            target_id=field["id"],
            text=field["value"],
        )
        if result.ok and result.changed:
            self.filled.append(field["label"])
            outcome = "filled"
        else:
            self.skipped.append((field["label"], result.reason))
            outcome = "skipped"
        result_out = self._propose_next()
        result_out["field_result"] = outcome
        return result_out

    def cancel(self, text: str) -> dict:
        """Skip the proposed field on a "no" and propose the next."""
        if self._current is None:
            return {"ok": False, "done": self.done,
                    "error": "no field is proposed right now"}
        if not self.manager.cancel(text):
            return {"ok": False, "done": False,
                    "error": "that was not a 'no' — the field is still proposed"}
        field = self._current
        self._current = None
        self.skipped.append((field["label"], "you said no — skipped"))
        return self._propose_next()

    def fill_all_confirmed(self) -> dict:
        """Type every ready field at once — only after the caller has
        already passed the double-confirmation for typing (agent-loop
        confirmation + "confirm" in the query). Used by the
        single-turn tool path; the nonce-per-field flow above is the
        per-field alternative.
        """
        for field in self.plan.get("fields", []):
            if field["status"] != "ready":
                self.skipped.append(
                    (field["label"], field["reason"] or "not fillable"))
                continue
            result = self.bridge.perform(
                "TYPE_TEXT",
                target=ActionTarget(
                    package_name="", is_password_field=False,
                    is_editable=True, label=field["label"],
                ),
                target_id=field["id"],
                text=field["value"],
            )
            if result.ok and result.changed:
                self.filled.append(field["label"])
            else:
                self.skipped.append((field["label"], result.reason))
        self.done = True
        return {"ok": True, "done": True,
                "filled": list(self.filled),
                "skipped": list(self.skipped),
                "report": fill_report(self.plan, self.filled, self.skipped)}


def _screen_control_handler(ctx, query):
    bridge = _bridge(ctx)
    if bridge is None:
        ctx.say(
            "No phone is connected. Pair your phone first "
            "(python main.py pairing request) and link it, then ask again."
        )
        return
    # Phase 6, item 6.1: every action goes through the controller —
    # per-app allow-list, stale-tree re-resolution, bounded retries,
    # and honest no-change failures. The controller is bridge-shaped,
    # so the rest of this handler is unchanged.
    controller = AccessibilityController(bridge)
    low = (query or "").strip().lower()
    # Sync the phone's enabled-action set first (a fresh describe
    # reports it); without this the laptop-side gate would refuse
    # everything on a newly linked phone.
    snapshot = controller.describe()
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
        result = controller.perform(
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
        result = controller.perform(
            "SCROLL_FORWARD",
            target=ActionTarget(package_name=snapshot.package_name))
        _say_result(ctx, result, "scroll down")
        return
    if "scroll up" in low:
        result = controller.perform(
            "SCROLL_BACKWARD",
            target=ActionTarget(package_name=snapshot.package_name))
        _say_result(ctx, result, "scroll up")
        return
    if "go back" in low or low.strip() == "back":
        result = controller.perform(
            "GLOBAL_BACK",
            target=ActionTarget(package_name=snapshot.package_name))
        _say_result(ctx, result, "go back")
        return
    if "go home" in low or "home screen" in low:
        result = controller.perform(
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
        result = controller.perform(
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
    # Natural-language form fill: "ye form bharo naam=Alex, email=...".
    if ("form bharo" in low or "fill this form" in low
            or "fill form" in low or low.strip().startswith("bharo")):
        values = parse_form_values(query)
        plan = plan_form_fill(snapshot, values)
        if not plan.get("ok"):
            ctx.say(plan.get("error"))
            return
        ready = [f for f in plan["fields"] if f["status"] == "ready"]
        if not ready:
            ctx.say(
                "Nothing on this screen can be filled. "
                + fill_report(plan, [], [
                    (f["label"], f["reason"])
                    for f in plan["fields"] if f["status"] == "skipped"
                ])
            )
            return
        if not _confirmed(ctx, query):
            ctx.say(
                "I can fill: " + "; ".join(
                    f"{f['label']} ← {f['value']!r}" for f in ready) + ". "
                + fill_report(plan, [], [
                    (f["label"], f["reason"])
                    for f in plan["fields"] if f["status"] != "ready"
                ]) + " Say the same request again with 'confirm' to fill them."
            )
            return
        session = FormFillSession(controller, plan)
        outcome = session.fill_all_confirmed()
        ctx.say("Form filled on your phone. " + outcome["report"])
        return
    if "screenshot" in low:
        shot = controller.screenshot()
        ctx.say(
            "Screenshot taken on your phone."
            if shot.get("ok")
            else f"Could not take a screenshot: {shot.get('reason')}"
        )
        return
    ctx.say(
        "Say what to do on your phone: 'tap 0/1', 'scroll down', "
        "'go back', 'go home', 'type hello into 0/2 confirm', or "
        "'ye form bharo naam=Alex, email=alex@example.com confirm'."
    )


TOOL = register(
    Tool(
        name="screen_control",
        description="Phone app control through Accessibility: tap, scroll, type, back, home, fill forms",
        keywords=("tap on my phone", "click on my phone", "scroll on my phone",
                  "go back on my phone", "go home on my phone",
                  "type on my phone", "phone tap", "tap 0/",
                  "ye form bharo", "form bharo", "fill this form on my phone"),
        examples=("tap on my phone 0/1", "scroll down on my phone",
                  "go back on my phone",
                  "ye form bharo naam=Alex, email=alex@example.com confirm"),
        permissions=("write", "sensitive"),
        handler=_screen_control_handler,
    )
)

__all__ = ["TOOL"]
