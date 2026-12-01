"""Phone bridge (Phase 5, 1D.1 / 1D.2): the link from the agent loop to the phone.

A :class:`PhoneBridge` answers three questions: is the phone's
Accessibility Service reachable, what is on its screen, and will
it perform one gated action. Every action passes the policy gate
(:mod:`peter.android.policy`) on this side AND is re-checked by
the service on the phone — a laptop-side "allowed" is never the
final word.

Two implementations ship:

- :class:`LoopbackPhoneBridge` — an in-memory fake phone for tests
  and local development. Labelled as such everywhere; it never
  claims to be a real device.
- :class:`PairedChannelBridge` — the real transport: requests ride
  the authenticated, encrypted channel from :mod:`peter.pairing`
  (TLS + per-message HMAC, replay-checked). It refuses to send
  anything unless the channel is open and the pairing session
  authenticated. The phone side of this protocol — the component
  that receives ``phone.describe`` / ``phone.act`` /
  ``phone.screenshot`` and calls ``PeterAccessibilityService`` —
  is phone-side work (see ``docs/android/phase5.md``); until it
  exists on a real phone, this bridge is loopback-verified only,
  against :class:`LoopbackPhoneResponder`.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..pairing.channel import ChannelAuthError, ChannelError
from . import policy
from .policy import (
    ActionTarget,
    ScreenElement,
    ScreenSnapshot,
)


@dataclass
class ActionResult:
    ok: bool
    allowed: bool
    reason: str
    changed: bool = False
    target: str | None = None


class PhoneBridge:
    """Transport-agnostic link to one phone's Accessibility Service."""

    @property
    def connected(self) -> bool:
        raise NotImplementedError

    def enabled_actions(self) -> set[str]:
        raise NotImplementedError

    def describe(self) -> ScreenSnapshot:
        raise NotImplementedError

    def perform(
        self,
        action: str,
        target: ActionTarget | None = None,
        target_id: str | None = None,
        text: str | None = None,
    ) -> ActionResult:
        raise NotImplementedError

    def screenshot(self) -> dict:
        raise NotImplementedError


class LoopbackPhoneBridge(PhoneBridge):
    """An in-memory fake phone (tests / local dev ONLY).

    ``screens`` maps a package name to its elements; ``current``
    is the package on screen. Clicking an element whose label is
    ``Open <App>`` switches to that app's screen when a screen for
    it exists, so describe → act → re-describe can be tested.
    """

    def __init__(
        self,
        screens: dict[str, list[ScreenElement]] | None = None,
        current: str = "com.example.launcher",
        enabled_actions: set[str] | None = None,
        service_connected: bool = True,
    ) -> None:
        self.screens: dict[str, list[ScreenElement]] = screens or {
            "com.example.launcher": [
                ScreenElement(
                    id="0/0", package_name="com.example.launcher",
                    class_name="android.widget.Button", label="Open WhatsApp",
                    clickable=True,
                ),
                ScreenElement(
                    id="0/1", package_name="com.example.launcher",
                    class_name="android.widget.Button", label="Open Maps",
                    clickable=True,
                ),
                ScreenElement(
                    id="0/2", package_name="com.example.launcher",
                    class_name="android.widget.TextView", label="12:00",
                    clickable=False,
                ),
            ],
            "com.whatsapp": [
                ScreenElement(
                    id="0/0", package_name="com.whatsapp",
                    class_name="android.widget.TextView", label="Chats",
                    clickable=True,
                ),
            ],
        }
        self.current = current
        self._enabled = set(enabled_actions or ())
        self.service_connected = service_connected

    @property
    def connected(self) -> bool:
        return self.service_connected

    def enabled_actions(self) -> set[str]:
        return set(self._enabled)

    def set_enabled_actions(self, actions: set[str]) -> None:
        self._enabled = set(actions)

    def describe(self) -> ScreenSnapshot:
        if not self.service_connected:
            return ScreenSnapshot(
                available=False,
                unavailable_reason="Accessibility service is not connected",
            )
        elements = list(self.screens.get(self.current, []))
        return ScreenSnapshot(
            available=True, package_name=self.current, elements=elements
        )

    def perform(
        self,
        action: str,
        target: ActionTarget | None = None,
        target_id: str | None = None,
        text: str | None = None,
    ) -> ActionResult:
        snapshot = self.describe()
        element = None
        if target_id is not None:
            element = next(
                (el for el in snapshot.elements if el.id == target_id), None
            )
            if element is None:
                return ActionResult(
                    ok=False, allowed=False,
                    reason=f"no element {target_id!r} on the current screen",
                    target=target_id,
                )
            target = ActionTarget(
                package_name=element.package_name,
                class_name=element.class_name,
                is_password_field=element.is_password,
                is_editable=element.editable,
                label=element.label,
                is_payment_screen=policy.looks_like_payment(element.label),
            )
        if target is None:
            target = ActionTarget(package_name=self.current)
        decision = policy.decide(
            action, target, self.enabled_actions(), self.service_connected
        )
        if not decision.allowed:
            return ActionResult(
                ok=False, allowed=False, reason=decision.reason,
                target=target_id,
            )
        changed = False
        if action == "CLICK" and element is not None:
            label = (element.label or "").strip()
            if label.lower().startswith("open "):
                app = label[5:].strip().lower()
                for package in self.screens:
                    if app in package.lower():
                        self.current = package
                        changed = True
                        break
                else:
                    # "Open X" with no screen for X: the tap lands but
                    # the screen does not change — that counts as failed.
                    return ActionResult(
                        ok=False, allowed=True,
                        reason=(f"tapped {element.label!r} but the screen "
                                "did not change"),
                        changed=False, target=target_id,
                    )
            else:
                changed = True
        elif action in ("SCROLL_FORWARD", "SCROLL_BACKWARD",
                        "GLOBAL_BACK", "GLOBAL_HOME"):
            changed = True
        elif action == "TYPE_TEXT":
            changed = text is not None and text != ""
        return ActionResult(
            ok=True, allowed=True, reason=decision.reason,
            changed=changed, target=target_id,
        )

    def screenshot(self) -> dict:
        decision = policy.decide(
            "SCREENSHOT",
            ActionTarget(package_name=self.current),
            self.enabled_actions(),
            self.service_connected,
        )
        if not decision.allowed:
            return {"ok": False, "allowed": False, "reason": decision.reason}
        return {
            "ok": True,
            "allowed": True,
            "reason": decision.reason,
            "note": "loopback bridge: no real screenshot exists; "
                    "use describe() for the screen state",
            "screenshot": None,
        }


#: Wire-protocol message types for the paired-channel phone bridge.
MSG_DESCRIBE = "phone.describe"
MSG_ACT = "phone.act"
MSG_SCREENSHOT = "phone.screenshot"


def snapshot_to_payload(snapshot: ScreenSnapshot) -> dict:
    """Serialise a snapshot for the wire (labels only, never contents)."""
    return {
        "available": snapshot.available,
        "package_name": snapshot.package_name,
        "unavailable_reason": snapshot.unavailable_reason,
        "screenshot_path": snapshot.screenshot_path,
        "elements": [
            {
                "id": el.id,
                "package_name": el.package_name,
                "class_name": el.class_name,
                "label": el.label,
                "clickable": el.clickable,
                "editable": el.editable,
                "is_password": el.is_password,
                "bounds": list(el.bounds) if el.bounds else None,
            }
            for el in snapshot.elements
        ],
    }


def snapshot_from_payload(payload: dict) -> ScreenSnapshot:
    """Rebuild a snapshot from a wire payload (unknown fields ignored)."""
    elements = []
    raw = payload.get("elements") or []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            bounds = item.get("bounds")
            elements.append(ScreenElement(
                id=str(item.get("id", "")),
                package_name=str(item.get("package_name", "")),
                class_name=item.get("class_name"),
                label=item.get("label"),
                clickable=bool(item.get("clickable", False)),
                editable=bool(item.get("editable", False)),
                is_password=bool(item.get("is_password", False)),
                bounds=tuple(bounds) if isinstance(bounds, list) and len(bounds) == 4 else None,
            ))
    return ScreenSnapshot(
        available=bool(payload.get("available", False)),
        package_name=str(payload.get("package_name", "")),
        elements=elements,
        screenshot_path=payload.get("screenshot_path"),
        unavailable_reason=str(payload.get("unavailable_reason", "")),
    )


class PairedChannelBridge(PhoneBridge):
    """A phone reached over an authenticated paired channel.

    ``channel`` must be an open :class:`peter.pairing.channel.SecureChannel`
    whose session authenticated. Every request is one channel message;
    the phone answers with the snapshot / action result. A closed
    channel, a rejected message, or a malformed reply all fail
    closed — the caller gets "not available", never a guessed state.
    """

    def __init__(self, channel, enabled_actions: set[str] | None = None) -> None:
        self._channel = channel
        self._enabled = set(enabled_actions or ())

    @property
    def connected(self) -> bool:
        return not getattr(self._channel, "closed", True)

    def enabled_actions(self) -> set[str]:
        return set(self._enabled)

    def _request(self, msg_type: str, payload: dict) -> dict:
        if self._channel.closed:
            raise ChannelError("paired channel is closed")
        self._channel.send_message(msg_type, payload)
        envelope = self._channel.recv_message()
        if envelope.get("type") != msg_type + ".reply":
            raise ChannelError(
                f"unexpected reply type {envelope.get('type')!r} for {msg_type!r}"
            )
        reply = envelope.get("payload")
        if not isinstance(reply, dict):
            raise ChannelError("phone reply was not an object")
        return reply

    def describe(self) -> ScreenSnapshot:
        try:
            reply = self._request(MSG_DESCRIBE, {})
        except (ChannelError, ChannelAuthError, OSError) as exc:
            return ScreenSnapshot(
                available=False, unavailable_reason=f"phone unreachable: {exc}"
            )
        snapshot = snapshot_from_payload(reply)
        if reply.get("enabled_actions") is not None:
            raw = reply["enabled_actions"]
            if isinstance(raw, list):
                self._enabled = {a for a in raw if a in policy.ACTIONS}
        return snapshot

    def perform(
        self,
        action: str,
        target: ActionTarget | None = None,
        target_id: str | None = None,
        text: str | None = None,
    ) -> ActionResult:
        # Laptop-side gate first: never send a request the policy
        # already refuses (the phone re-checks anyway).
        gate_target = target or ActionTarget(package_name="")
        decision = policy.decide(
            action, gate_target, self.enabled_actions(), self.connected
        )
        if not decision.allowed:
            return ActionResult(
                ok=False, allowed=False, reason=decision.reason,
                target=target_id,
            )
        try:
            reply = self._request(MSG_ACT, {
                "action": action,
                "target_id": target_id,
                "text": text,
            })
        except (ChannelError, ChannelAuthError, OSError) as exc:
            return ActionResult(
                ok=False, allowed=False,
                reason=f"phone unreachable: {exc}", target=target_id,
            )
        return ActionResult(
            ok=bool(reply.get("ok", False)),
            allowed=bool(reply.get("allowed", False)),
            reason=str(reply.get("reason", "")),
            changed=bool(reply.get("changed", False)),
            target=target_id,
        )

    def screenshot(self) -> dict:
        try:
            return self._request(MSG_SCREENSHOT, {})
        except (ChannelError, ChannelAuthError, OSError) as exc:
            return {"ok": False, "allowed": False,
                    "reason": f"phone unreachable: {exc}"}


class LoopbackPhoneResponder:
    """Phone side of the paired-channel protocol (tests ONLY).

    Wraps a :class:`LoopbackPhoneBridge` and answers channel
    messages exactly as the real phone responder must: describe /
    act / screenshot, with the policy applied by the bridge. The
    real responder (Kotlin/Termux on the phone) is specified by
    this class's message handling — see docs/android/phase5.md.
    """

    def __init__(self, bridge: LoopbackPhoneBridge) -> None:
        self.bridge = bridge

    def handle(self, envelope: dict) -> dict:
        """Answer one request envelope; returns the reply payload."""
        msg_type = envelope.get("type")
        payload = envelope.get("payload") or {}
        if msg_type == MSG_DESCRIBE:
            snapshot = self.bridge.describe()
            data = snapshot_to_payload(snapshot)
            data["enabled_actions"] = sorted(self.bridge.enabled_actions())
            return data
        if msg_type == MSG_ACT:
            result = self.bridge.perform(
                str(payload.get("action", "")),
                target_id=payload.get("target_id"),
                text=payload.get("text"),
            )
            return {
                "ok": result.ok,
                "allowed": result.allowed,
                "reason": result.reason,
                "changed": result.changed,
            }
        if msg_type == MSG_SCREENSHOT:
            return self.bridge.screenshot()
        return {"ok": False, "allowed": False,
                "reason": f"unknown phone message type {msg_type!r}"}


def run_responder_loop(channel, responder: LoopbackPhoneResponder,
                       max_messages: int = 100) -> int:
    """Serve channel messages until the channel closes (tests only).

    Returns how many messages were answered. A handler error never
    kills the loop silently: it is returned to the caller as a
    failed reply and counted.
    """
    answered = 0
    while answered < max_messages and not channel.closed:
        try:
            envelope = channel.recv_message()
        except (ChannelError, ChannelAuthError, OSError):
            break
        try:
            reply = responder.handle(envelope)
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the responder is pluggable; it must not die on ANY failure
            reply = {"ok": False, "allowed": False,
                     "reason": f"responder error: {exc}"}
        try:
            channel.send_message(envelope.get("type", "") + ".reply", reply)
        except (ChannelError, ChannelAuthError, OSError):
            break
        answered += 1
    return answered
