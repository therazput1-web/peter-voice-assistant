"""Accessibility app control (Phase 6, item 6.1): bounded, honest control.

Wraps a :class:`peter.android.bridge.PhoneBridge` with the
stability guards the raw bridge does not provide:

* per-app allow-list — only WhatsApp, Google Maps and YouTube
  (``peter.android.policy.PERMITTED_APPS``) may be driven; every
  other app is refused, with the permitted list named. Leaving an
  app (GLOBAL_BACK / GLOBAL_HOME) is always allowed.
* service-off and screen-unavailable are reported as such, never
  as "no element" or a silent no-op.
* stale UI trees — an element id is re-resolved from a fresh
  snapshot on every attempt; a moved or gone element fails with
  "the screen changed, describe again" instead of acting on the
  wrong node.
* bounded retries — an action that is accepted but changes nothing
  on screen is retried at most ``max_attempts`` times (default 3),
  then gives up with the attempt count in the reason. Policy
  refusals are never retried.
* ``open_app`` — verifies the app actually came to the foreground;
  "tapped Open X but nothing changed" is reported as "the app may
  not be installed", never as success.

The controller adds no permission of its own: the bridge still
applies the policy gate (service connected + per-action opt-in,
everything OFF by default) on every attempt, and the phone
re-checks again on its side.

No real device is involved here: against the loopback bridge this
is fully testable; against a real phone the same code runs over
the paired channel. Real-device behaviour (WhatsApp / Maps /
YouTube on actual phones and Android versions) is still BLOCKED
on device testing — see docs/android/accessibility-design.md §10.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import policy
from .bridge import ActionResult, PhoneBridge
from .policy import ScreenSnapshot

#: Actions that only leave the current app — always allowed, even
#: for an app Peter would not drive.
LEAVING_ACTIONS = ("GLOBAL_BACK", "GLOBAL_HOME")


@dataclass
class AppControlResult:
    """One controlled action: never claims success it did not see."""

    ok: bool
    allowed: bool
    reason: str
    changed: bool = False
    attempts: int = 0
    package_name: str = ""


def _open_destination_package(label: str | None) -> str | None:
    """Package an "Open <App>" element opens, or None.

    Only a permitted app's display name resolves; an unknown name
    returns None so the caller refuses it instead of guessing.
    """
    if not label:
        return None
    text = label.strip().lower()
    if not text.startswith("open "):
        return None
    name = text[5:].strip()
    for package, display in policy.PERMITTED_APPS.items():
        if name == display.lower():
            return package
    return None


class AccessibilityController:
    """Bounded app control over any :class:`PhoneBridge`.

    Bridge-compatible: ``describe`` / ``perform`` / ``screenshot``
    / ``connected`` / ``enabled_actions`` delegate, so it can be
    dropped in wherever a bridge is used (e.g. the
    ``screen_control`` tool and ``FormFillSession``). ``act`` is
    the guarded path; ``open_app`` is the verified app launch.
    """

    def __init__(
        self,
        bridge: PhoneBridge,
        allowed_packages: set[str] | frozenset[str] | None = None,
        max_attempts: int = 3,
    ) -> None:
        self.bridge = bridge
        self._allowed = (
            frozenset(allowed_packages)
            if allowed_packages is not None
            else policy.PERMITTED_PACKAGES
        )
        self.max_attempts = max(1, int(max_attempts))

    # -- bridge-compatible surface --------------------------------------

    @property
    def connected(self) -> bool:
        return self.bridge.connected

    def enabled_actions(self) -> set[str]:
        return self.bridge.enabled_actions()

    def describe(self) -> ScreenSnapshot:
        return self.bridge.describe()

    def screenshot(self) -> dict:
        return self.bridge.screenshot()

    def perform(
        self,
        action: str,
        target=None,
        target_id: str | None = None,
        text: str | None = None,
    ) -> ActionResult:
        """Bridge-shaped ``perform``: the guarded :meth:`act`, converted."""
        result = self.act(
            action, target=target, target_id=target_id, text=text)
        return ActionResult(
            ok=result.ok, allowed=result.allowed, reason=result.reason,
            changed=result.changed, target=target_id,
        )

    # -- guarded actions -------------------------------------------------

    def act(
        self,
        action: str,
        target=None,
        target_id: str | None = None,
        text: str | None = None,
        max_attempts: int | None = None,
    ) -> AppControlResult:
        """Perform one action with allow-list, staleness and retry guards.

        Returns an :class:`AppControlResult` that is ``ok`` only when
        the bridge reported the action done AND the screen changed
        (for actions that change the screen). A refusal, an
        unavailable screen, a gone element, or an action that never
        changed the screen within ``max_attempts`` tries all return
        ``ok=False`` with the reason saying exactly what happened.
        """
        attempts = (
            max(1, int(max_attempts))
            if max_attempts is not None
            else self.max_attempts
        )
        if action == "TYPE_TEXT" and (text is None or text == ""):
            return AppControlResult(
                ok=False, allowed=True,
                reason="nothing to type — TYPE_TEXT needs non-empty text",
                attempts=0,
            )
        last_reason = ""
        for attempt in range(1, attempts + 1):
            snapshot = self._safe_describe()
            if not snapshot.available:
                return AppControlResult(
                    ok=False, allowed=False,
                    reason=(
                        "phone screen is not available: "
                        f"{snapshot.unavailable_reason or 'service not connected'}"
                    ),
                    attempts=attempt, package_name=snapshot.package_name,
                )
            element = None
            if target_id is not None:
                element = next(
                    (el for el in snapshot.elements if el.id == target_id),
                    None,
                )
                if element is None:
                    if attempt < attempts:
                        # The tree may still be settling after a UI
                        # change — re-describe and retry once more.
                        continue
                    return AppControlResult(
                        ok=False, allowed=True,
                        reason=(
                            f"element {target_id!r} is no longer on the "
                            "screen — the phone UI changed; describe the "
                            "screen again and use the new id"
                        ),
                        attempts=attempt,
                        package_name=snapshot.package_name,
                    )
            refusal = self._app_refusal(action, snapshot, element)
            if refusal is not None:
                return AppControlResult(
                    ok=False, allowed=False, reason=refusal,
                    attempts=attempt, package_name=snapshot.package_name,
                )
            try:
                result = self.bridge.perform(
                    action, target=target, target_id=target_id, text=text)
            except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: a bridge failure must become a failed result, never a crash in the agent loop
                return AppControlResult(
                    ok=False, allowed=False,
                    reason=f"phone bridge error: {exc}",
                    attempts=attempt, package_name=snapshot.package_name,
                )
            if not result.ok:
                # Policy refusal or phone failure: never retry a refusal.
                return AppControlResult(
                    ok=False, allowed=result.allowed, reason=result.reason,
                    attempts=attempt, package_name=snapshot.package_name,
                )
            if result.changed:
                # The screen changed — report the app the user ended
                # up in, not the one they started from.
                after = self._safe_describe()
                package = (
                    after.package_name
                    if after.available
                    else snapshot.package_name
                )
                return AppControlResult(
                    ok=True, allowed=True, reason=result.reason,
                    changed=True, attempts=attempt,
                    package_name=package,
                )
            last_reason = result.reason
            # Accepted but the screen did not change: retry while
            # attempts remain, then give up honestly.
        return AppControlResult(
            ok=False, allowed=True,
            reason=(
                f"tried {attempts} times and the screen did not change "
                f"({last_reason}) — the app may not have responded; "
                "nothing was assumed done"
            ),
            attempts=attempts,
        )

    def open_app(
        self, package_name: str, max_attempts: int | None = None
    ) -> AppControlResult:
        """Open a permitted app and verify it reached the foreground.

        Refuses unlisted apps outright. A tap that lands but never
        brings the app forward is reported as "may not be installed",
        never as success.
        """
        label = policy.PERMITTED_APPS.get(package_name, package_name)
        if package_name not in self._allowed:
            return AppControlResult(
                ok=False, allowed=False,
                reason=(
                    f"Refused: {label} is not a permitted app for "
                    "Accessibility control — Peter only drives "
                    f"{policy.describe_permitted_apps(self._allowed)}"
                ),
                attempts=0, package_name=package_name,
            )
        snapshot = self._safe_describe()
        if not snapshot.available:
            return AppControlResult(
                ok=False, allowed=False,
                reason=(
                    "phone screen is not available: "
                    f"{snapshot.unavailable_reason or 'service not connected'}"
                ),
                attempts=0, package_name=snapshot.package_name,
            )
        if snapshot.package_name == package_name:
            return AppControlResult(
                ok=True, allowed=True,
                reason=f"{label} is already in the foreground",
                changed=False, attempts=0, package_name=package_name,
            )
        element = next(
            (
                el for el in snapshot.elements
                if el.clickable
                and _open_destination_package(el.label) == package_name
            ),
            None,
        )
        if element is None:
            return AppControlResult(
                ok=False, allowed=True,
                reason=(
                    f"no way to open {label} from this screen — open it "
                    "on the phone first (if it is not installed, install "
                    "it first)"
                ),
                attempts=0, package_name=snapshot.package_name,
            )
        tapped = self.act(
            "CLICK", target_id=element.id, max_attempts=max_attempts)
        if not tapped.ok:
            return AppControlResult(
                ok=False, allowed=tapped.allowed,
                reason=(
                    f"could not open {label}: {tapped.reason} — the app "
                    "may not be installed on this phone"
                ),
                attempts=tapped.attempts,
                package_name=snapshot.package_name,
            )
        after = self._safe_describe()
        if after.available and after.package_name == package_name:
            return AppControlResult(
                ok=True, allowed=True,
                reason=f"{label} is now in the foreground",
                changed=True, attempts=tapped.attempts,
                package_name=package_name,
            )
        return AppControlResult(
            ok=False, allowed=True,
            reason=(
                f"tapped 'Open {label}' but {label} did not come to the "
                "foreground — it may not be installed on this phone"
            ),
            attempts=tapped.attempts, package_name=after.package_name,
        )

    # -- internals ---------------------------------------------------------

    def _safe_describe(self) -> ScreenSnapshot:
        """Describe, converting a bridge failure into an unavailable snapshot."""
        try:
            return self.bridge.describe()
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: same boundary rule as act()
            return ScreenSnapshot(
                available=False,
                unavailable_reason=f"phone bridge error: {exc}",
            )

    def _app_refusal(self, action: str, snapshot: ScreenSnapshot,
                     element) -> str | None:
        """Allow-list refusal reason, or None when the app may be driven."""
        if action in LEAVING_ACTIONS:
            return None
        package = snapshot.package_name
        label = element.label if element is not None else None
        if element is not None:
            package = element.package_name
        if label is not None and label.strip().lower().startswith("open "):
            destination = _open_destination_package(label)
            if destination is not None:
                # Tapping "Open X" drives X, not the launcher it sits on.
                package = destination
            else:
                return (
                    "Refused: Peter only opens permitted apps "
                    f"({policy.describe_permitted_apps(self._allowed)}) — "
                    f"{label.strip()[5:].strip()!r} is not one of them"
                )
        if package in self._allowed:
            return None
        return (
            "Refused: "
            f"{package or 'unknown app'} is not a permitted app for "
            "Accessibility control — Peter only drives "
            f"{policy.describe_permitted_apps(self._allowed)}"
        )


__all__ = [
    "AccessibilityController",
    "AppControlResult",
    "LEAVING_ACTIONS",
]
