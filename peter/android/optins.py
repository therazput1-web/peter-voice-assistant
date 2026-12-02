"""Opt-ins for the Android ecosystem (Phase 5, 1D.1 / 1D.3 / 3D.21–3D.28).

Every phone capability is OFF until the user explicitly opts in —
twice, where a phone grant is also involved: the laptop-side opt-in
here AND the on-device grant (Accessibility service switch,
per-action toggles in the app, Android runtime permissions). The
agent loop checks the laptop-side opt-in before it ever asks the
phone; the phone re-checks its own grants before it acts.

Stored in a local-only JSON file under the user's profile
directory (``android_optins.json``, mode 0600, never in the repo).
A missing file, a broken file, or anything other than an explicit
``true`` all mean DISABLED.
"""

from __future__ import annotations

import os

from ..features import load_json_file, save_json_file
from ..profiles import profile_dir

#: Per-action Accessibility opt-ins (same names as policy.ACTIONS).
ACCESSIBILITY_ACTIONS = (
    "CLICK",
    "SCROLL_FORWARD",
    "SCROLL_BACKWARD",
    "TYPE_TEXT",
    "GLOBAL_BACK",
    "GLOBAL_HOME",
    "SCREENSHOT",
)

#: Per-integration opt-ins. "google_calendar" / "google_drive" /
#: "google_gmail" need the user's own credentials on top of the
#: opt-in; they are never silently enabled and no credentials are
#: stored here.
INTEGRATIONS = (
    "calendar",
    "contacts",
    "email",
    "drive",
    "google_calendar",
    "google_drive",
    "google_gmail",
)

OPTINS_FILE = "android_optins.json"


def default_optins_path() -> str:
    """Profile-local path for the opt-ins file."""
    return os.path.join(profile_dir(), OPTINS_FILE)


def _read(path: str) -> dict:
    data = load_json_file(path)
    return data if isinstance(data, dict) else {}


def _write(path: str, data: dict) -> bool:
    return save_json_file(path, data)


class OptInStore:
    """Laptop-side opt-in record for phone capabilities."""

    def __init__(self, path: str | None = None) -> None:
        self.path = path or default_optins_path()

    # -- accessibility actions -------------------------------------------

    def enabled_actions(self) -> set[str]:
        """Accessibility actions the user has opted in to (empty by default)."""
        raw = _read(self.path).get("accessibility_actions") or []
        if not isinstance(raw, list):
            return set()
        return {a for a in raw if a in ACCESSIBILITY_ACTIONS}

    def set_action(self, action: str, enabled: bool) -> bool:
        """Opt in to / out of one accessibility action. Unknown names refused."""
        if action not in ACCESSIBILITY_ACTIONS:
            return False
        data = _read(self.path)
        current = self.enabled_actions()
        if enabled:
            current.add(action)
        else:
            current.discard(action)
        data["accessibility_actions"] = sorted(current)
        return _write(self.path, data)

    def action_enabled(self, action: str) -> bool:
        return action in self.enabled_actions()

    # -- integrations ------------------------------------------------------

    def integration_enabled(self, name: str) -> bool:
        """True only when the integration was explicitly opted in to."""
        if name not in INTEGRATIONS:
            return False
        raw = _read(self.path).get("integrations") or {}
        return isinstance(raw, dict) and raw.get(name) is True

    def set_integration(self, name: str, enabled: bool) -> bool:
        """Opt in to / out of one integration. Unknown names refused."""
        if name not in INTEGRATIONS:
            return False
        data = _read(self.path)
        raw = data.get("integrations")
        if not isinstance(raw, dict):
            raw = {}
        raw[name] = bool(enabled)
        data["integrations"] = raw
        return _write(self.path, data)

    def status(self) -> dict:
        """Full opt-in status (for `main.py phone status` and the dashboard)."""
        return {
            "accessibility_actions": sorted(self.enabled_actions()),
            "integrations": {
                name: self.integration_enabled(name) for name in INTEGRATIONS
            },
        }
