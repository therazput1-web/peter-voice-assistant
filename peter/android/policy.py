"""Accessibility policy — Python port of the Kotlin gate (Phase 5, 1D.1).

This mirrors ``android-app/.../accessibility/AccessibilityPolicy.kt``
rule for rule, so the agent loop can apply the same gate on the
laptop before it ever asks the phone to act. The Kotlin file is
the authority on a real device: the phone re-checks every action
there, so a laptop-side "allowed" is never the final word.

Rules (fail closed, in order):
1. The service must be connected.
2. The action type must be explicitly opted in by the user (every
   action starts OFF).
3. Password fields are never acted on.
4. Payment screens are never acted on — except GLOBAL_BACK, which
   only leaves the screen. Detection is a keyword heuristic over
   visible labels, NOT a guarantee; that is why password/PIN fields
   are refused separately and why pay / confirm / purchase steps
   must never be driven through accessibility at all.
5. TYPE_TEXT only into editable fields.

Screen snapshots carry labels only, never field content: password
fields contribute no label, editable fields only their hint text,
everything else visible text truncated to 200 chars. A snapshot is
the phone half of Phase 3's screen understanding (3B.7 / P4.2).
"""

from __future__ import annotations

from dataclasses import dataclass, field

#: Action types, same names as AccessibilityActionType in Kotlin.
ACTIONS = (
    "CLICK",
    "SCROLL_FORWARD",
    "SCROLL_BACKWARD",
    "TYPE_TEXT",
    "GLOBAL_BACK",
    "GLOBAL_HOME",
    "SCREENSHOT",
)

#: Words that mark a screen (or a button on it) as payment-related.
#: Heuristic, not a guarantee — see the module docstring.
PAYMENT_KEYWORDS = (
    "pay",
    "payment",
    "upi",
    "pin",
    "otp",
    "cvv",
    "confirm payment",
    "proceed to pay",
    "card number",
    "net banking",
    "netbanking",
    "wallet",
    "expiry",
    "enter pin",
    "verify payment",
)

#: Limits disclosed in every describe / propose result.
LIMITS = (
    "Labels only — passwords, PINs, OTPs and field contents are never read.",
    "Secure windows (banking apps, DRM video, some login screens) are "
    "never readable; the service reports them as unavailable.",
    "Payment screens are never acted on; pay / confirm / purchase steps "
    "are never driven through accessibility.",
    "A click that changes nothing on screen counts as failed, even if "
    "the framework reported success.",
)

MAX_LABEL_LENGTH = 200
MAX_SNAPSHOT_NODES = 300

#: Apps Peter may drive through Accessibility, once the user has
#: enabled the service AND opted in to the action. Anything else is
#: refused — the agent loop must never drive an arbitrary app.
#: Phase 6, item 6.1: this is the allow-list the app-control path
#: enforces; add an app here only after it has been device-tested.
PERMITTED_APPS: dict[str, str] = {
    "com.whatsapp": "WhatsApp",
    "com.google.android.apps.maps": "Google Maps",
    "com.google.android.youtube": "YouTube",
}

#: Package names of :data:`PERMITTED_APPS`, for gate checks.
PERMITTED_PACKAGES = frozenset(PERMITTED_APPS)


def is_permitted_package(package_name: str | None) -> bool:
    """True when ``package_name`` is an app Peter may drive."""
    return bool(package_name) and package_name in PERMITTED_APPS


def describe_permitted_apps(
    allowed_packages: set[str] | frozenset[str] | None = None,
) -> str:
    """Human-readable permitted-app list for refusal messages."""
    allowed = PERMITTED_PACKAGES if allowed_packages is None else allowed_packages
    named = [f"{PERMITTED_APPS[p]} ({p})" for p in sorted(allowed)
             if p in PERMITTED_APPS]
    named.extend(p for p in sorted(allowed) if p not in PERMITTED_APPS)
    return ", ".join(named) if named else "no apps"


def looks_like_payment(label: str | None) -> bool:
    """Case-insensitive substring match on a UI label. Null/blank never matches."""
    if not label or not label.strip():
        return False
    low = label.lower()
    return any(keyword in low for keyword in PAYMENT_KEYWORDS)


@dataclass(frozen=True)
class ActionTarget:
    """What the policy knows about an action's target (labels only)."""

    package_name: str
    class_name: str | None = None
    is_password_field: bool = False
    is_editable: bool = False
    label: str | None = None
    is_payment_screen: bool = False


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str


def decide(
    action: str,
    target: ActionTarget,
    enabled_actions: set[str] | frozenset[str],
    service_connected: bool,
    allowed_packages: set[str] | frozenset[str] | None = None,
) -> PolicyDecision:
    """The single gate for every accessibility action (fail closed).

    ``allowed_packages`` is the per-app allow-list (Phase 6, item
    6.1). When it is None no app check is done (the historical
    behaviour — the bridge/controller that owns the allow-list
    passes it); when given, only those packages may be driven.
    GLOBAL_BACK / GLOBAL_HOME are exempt: leaving an app is always
    safe, including leaving one Peter would not drive.
    """
    if action not in ACTIONS:
        return PolicyDecision(False, f"Unknown action {action!r} — refused")
    if not service_connected:
        return PolicyDecision(False, "Accessibility service is not connected")
    if (
        allowed_packages is not None
        and action not in ("GLOBAL_BACK", "GLOBAL_HOME")
        and target.package_name not in allowed_packages
    ):
        return PolicyDecision(
            False,
            "Refused: "
            f"{target.package_name or 'unknown app'} is not a permitted "
            "app for Accessibility control — Peter only drives "
            f"{describe_permitted_apps(allowed_packages)}",
        )
    if action not in enabled_actions:
        return PolicyDecision(
            False,
            f"Action {action} is not enabled — user has not opted in to it",
        )
    if target.is_password_field:
        return PolicyDecision(
            False,
            "Refused: target is a password field — Peter never acts on password fields",
        )
    if target.is_payment_screen:
        if action == "GLOBAL_BACK":
            return PolicyDecision(True, "GLOBAL_BACK off a payment screen is safe")
        return PolicyDecision(
            False,
            "Refused: active window looks like a payment screen — "
            "Peter never acts on payment screens",
        )
    if action == "TYPE_TEXT" and not target.is_editable:
        return PolicyDecision(
            False, "Refused: TYPE_TEXT needs an editable text field"
        )
    return PolicyDecision(True, f"Allowed: {action} on {target.package_name}")


@dataclass
class ScreenElement:
    """One visible, actionable element of a phone screen snapshot."""

    id: str  # path id from the root, e.g. "0/2/1"
    package_name: str
    class_name: str | None = None
    label: str | None = None
    clickable: bool = False
    editable: bool = False
    is_password: bool = False
    bounds: tuple[int, int, int, int] | None = None

    def describe(self) -> str:
        kind = self.class_name.split(".")[-1] if self.class_name else "element"
        label = f" {self.label!r}" if self.label else ""
        flags = []
        if self.clickable:
            flags.append("clickable")
        if self.editable:
            flags.append("editable")
        if self.is_password:
            flags.append("password")
        suffix = f" ({', '.join(flags)})" if flags else ""
        return f"[{self.id}] {kind}{label}{suffix}"


@dataclass
class ScreenSnapshot:
    """A described phone screen: element labels + layout, no contents."""

    available: bool
    package_name: str = ""
    elements: list[ScreenElement] = field(default_factory=list)
    screenshot_path: str | None = None
    unavailable_reason: str = ""

    def describe(self) -> str:
        """Plain-text description of the visible state (labels only)."""
        if not self.available:
            return (
                "Phone screen is not available: "
                f"{self.unavailable_reason or 'service not connected'}."
            )
        lines = [f"Phone screen — app: {self.package_name or 'unknown'}."]
        if not self.elements:
            lines.append("No actionable elements found on this screen.")
        else:
            lines.append(f"{len(self.elements)} actionable elements:")
            lines.extend(f"  {el.describe()}" for el in self.elements)
        if self.screenshot_path:
            lines.append(f"Screenshot saved to {self.screenshot_path}.")
        return " ".join(lines)


#: Goals this module will never propose an action for, whatever the screen says.
NEVER_PROPOSE = (
    "close",
    "kill",
    "password",
    "pay",
    "purchase",
    "confirm payment",
    "click at",
)


def propose_phone_actions(
    goal: str, snapshot: ScreenSnapshot | None = None
) -> dict:
    """Propose safe phone-screen actions for ``goal`` from a snapshot.

    Each proposal is ``{"tool", "args", "why"}`` naming the real
    ``screen_control`` tool. A goal naming a visible element proposes
    tapping it; a goal naming scroll/back/home proposes that global
    action; anything else proposes describing the phone screen first.
    Goals asking to close, kill, pay, or type a password get no
    proposal and an explanation instead.
    """
    goal = (goal or "").strip()
    if not goal:
        return {"ok": False, "error": "a goal is required",
                "proposals": [], "limits": list(LIMITS)}
    low = goal.lower()
    for forbidden in NEVER_PROPOSE:
        if forbidden in low:
            return {
                "ok": False,
                "error": (
                    f"I will not propose '{forbidden}' actions from a "
                    "phone screen description — say exactly what to do "
                    "and confirm it yourself."
                ),
                "proposals": [],
                "limits": list(LIMITS),
            }
    elements = snapshot.elements if snapshot is not None else []
    proposals: list[dict] = []
    if "scroll" in low:
        direction = "SCROLL_BACKWARD" if "up" in low else "SCROLL_FORWARD"
        proposals.append({
            "tool": "screen_control",
            "args": {"action": direction},
            "why": "you asked to scroll the phone screen",
        })
    elif "back" in low:
        proposals.append({
            "tool": "screen_control",
            "args": {"action": "GLOBAL_BACK"},
            "why": "you asked to go back on the phone",
        })
    elif "home" in low:
        proposals.append({
            "tool": "screen_control",
            "args": {"action": "GLOBAL_HOME"},
            "why": "you asked to go to the phone home screen",
        })
    else:
        words = [w for w in low.split() if len(w) > 2]
        for element in elements:
            if not element.clickable or element.is_password:
                continue
            label = (element.label or "").lower()
            if label and any(word in label for word in words):
                proposals.append({
                    "tool": "screen_control",
                    "args": {"action": "CLICK", "target": element.id},
                    "why": f"element {element.label!r} matches your goal",
                })
                break
    if not proposals:
        proposals.append({
            "tool": "phone_screen",
            "args": {"action": "describe"},
            "why": "no element matched, so describe the phone screen first",
        })
    return {"ok": True, "goal": goal, "proposals": proposals,
            "limits": list(LIMITS)}
