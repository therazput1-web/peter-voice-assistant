"""Calendar / contacts / email / Drive integrations (Phase 5, 1D.3).

Each integration sits behind its own explicit opt-in (see
:mod:`peter.android.optins`) AND its own credentials — never
silently, never with shared or hardcoded credentials:

- **Calendar** — a local calendar (profile-local JSON, add/list/
  upcoming) works now; Google Calendar is an interface whose
  ``available()`` is False until the user opts in AND supplies
  credentials. Calendar awareness (G8) reads the local calendar.
- **Contacts** — the existing local contacts store, behind the
  ``contacts`` opt-in. No contact is ever read or spoken without it.
- **Email** — the existing Gmail IMAP client, behind the ``email``
  opt-in and the user's own app password (``gmail_creds.json`` or
  env, as before). No credentials are stored or created here.
- **Drive** — the local ``~/peter-files/`` folder (sandbox-guarded)
  works now; Google Drive is an interface whose ``available()``
  is False until the user opts in AND supplies credentials.

Anything not configured says exactly what is missing and how to
fix it. Nothing here pretends a cloud integration works.
"""

from __future__ import annotations

import datetime
import os

from .. import contacts as _contacts
from .. import gmail as _gmail
from ..features import load_json_file, save_json_file
from ..profiles import profile_dir
from ..sandbox import guard_read, peter_files_dir
from .optins import OptInStore

CALENDAR_FILE = "calendar.json"


class IntegrationNotEnabled(ValueError):
    """The user has not opted in to this integration."""


class IntegrationNotConfigured(ValueError):
    """Opted in, but credentials / setup are still missing."""


def _require_optin(optins: OptInStore | None, name: str) -> None:
    store = optins or OptInStore()
    if not store.integration_enabled(name):
        raise IntegrationNotEnabled(
            f"{name} is not enabled — opt in first "
            f"(`python main.py phone optin {name} on`), then try again."
        )


# -- calendar -----------------------------------------------------------------

def default_calendar_path() -> str:
    return os.path.join(profile_dir(), CALENDAR_FILE)


class LocalCalendar:
    """Profile-local calendar: events in one JSON file, no cloud."""

    def __init__(self, path: str | None = None) -> None:
        self.path = path or default_calendar_path()

    def _load(self) -> list[dict]:
        data = load_json_file(self.path)
        if not isinstance(data, dict):
            return []
        events = data.get("events")
        return [e for e in events] if isinstance(events, list) else []

    def _save(self, events: list[dict]) -> bool:
        return save_json_file(self.path, {"app": "peter-calendar",
                                          "events": events})

    def list_events(self, date: str | None = None) -> list[dict]:
        """All events, or only those on ``date`` (``YYYY-MM-DD``)."""
        events = self._load()
        if date:
            events = [e for e in events if e.get("date") == date]
        return sorted(events, key=lambda e: (e.get("date", ""), e.get("time", "")))

    def add_event(
        self, title: str, date: str, time: str = "", notes: str = ""
    ) -> dict:
        """Add one event. ``date`` must be ``YYYY-MM-DD``; time ``HH:MM`` or empty."""
        title = (title or "").strip()
        if not title:
            raise ValueError("an event needs a title")
        try:
            datetime.date.fromisoformat(date)
        except ValueError as exc:
            raise ValueError(f"date must be YYYY-MM-DD, got {date!r}") from exc
        if time:
            try:
                datetime.datetime.strptime(time, "%H:%M")
            except ValueError as exc:
                raise ValueError(f"time must be HH:MM, got {time!r}") from exc
        events = self._load()
        event = {"title": title, "date": date, "time": time, "notes": notes}
        events.append(event)
        if not self._save(events):
            raise OSError(f"could not save the calendar to {self.path}")
        return event

    def upcoming(
        self, days: int = 7, today: datetime.date | None = None
    ) -> list[dict]:
        """Events from today through ``days`` days ahead (calendar awareness)."""
        today = today or datetime.date.today()
        end = today + datetime.timedelta(days=days)
        out = []
        for event in self._load():
            try:
                when = datetime.date.fromisoformat(str(event.get("date", "")))
            except ValueError:
                continue
            if today <= when <= end:
                out.append(event)
        return sorted(out, key=lambda e: (e.get("date", ""), e.get("time", "")))


class GoogleCalendarProvider:
    """Google Calendar — interface only, NOT configured.

    No API calls, no credentials, no silent fallback: ``available()``
    is False until the user opts in to ``google_calendar`` AND
    supplies OAuth credentials. This class exists so the opt-in
    gate and the unblock steps are testable, not so the feature can
    be mistaken for working.
    """

    def available(self, optins: OptInStore | None = None) -> tuple[bool, str]:
        store = optins or OptInStore()
        if not store.integration_enabled("google_calendar"):
            return False, (
                "Google Calendar is not enabled — opt in first "
                "(`python main.py phone optin google_calendar on`)."
            )
        return False, (
            "Google Calendar credentials are not set up yet — supply "
            "your own OAuth credentials first; Peter never uses a "
            "shared key."
        )


def calendar_events(
    date: str | None = None,
    optins: OptInStore | None = None,
    calendar: LocalCalendar | None = None,
) -> list[dict]:
    """Gated read of the local calendar (opt-in ``calendar`` required)."""
    _require_optin(optins, "calendar")
    return (calendar or LocalCalendar()).list_events(date)


def calendar_upcoming(
    days: int = 7,
    optins: OptInStore | None = None,
    calendar: LocalCalendar | None = None,
    today: datetime.date | None = None,
) -> list[dict]:
    """Gated calendar-awareness read (opt-in ``calendar`` required)."""
    _require_optin(optins, "calendar")
    return (calendar or LocalCalendar()).upcoming(days=days, today=today)


def calendar_add(
    title: str, date: str, time: str = "", notes: str = "",
    optins: OptInStore | None = None,
    calendar: LocalCalendar | None = None,
) -> dict:
    """Gated write to the local calendar (opt-in ``calendar`` required)."""
    _require_optin(optins, "calendar")
    return (calendar or LocalCalendar()).add_event(title, date, time, notes)


# -- contacts -----------------------------------------------------------------

def find_contact_gated(
    name: str,
    optins: OptInStore | None = None,
    contacts_path: str | None = None,
    store=None,
) -> dict | None:
    """Gated contact lookup (opt-in ``contacts`` required)."""
    _require_optin(optins, "contacts")
    path = contacts_path or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "..", "contacts.json")
    path = os.path.normpath(path)
    contacts = _contacts.load_contacts(path, store=store)
    return _contacts.find_contact(name, contacts)


# -- email --------------------------------------------------------------------

def gmail_status(
    optins: OptInStore | None = None,
    project_root: str | None = None,
    imap_factory=None,
) -> dict:
    """Gated Gmail read: unread count + latest subjects.

    Opt-in ``email`` required, plus the user's own credentials
    (``gmail_creds.json`` or env). Returns ``{"ok", ...}``; ``ok``
    is False with a reason when credentials or network are missing
    — never a guessed count.
    """
    _require_optin(optins, "email")
    root = project_root or os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", ".."))
    creds = _gmail.load_creds(root)
    if creds is None:
        return {
            "ok": False,
            "reason": ("Gmail credentials are not set up — add your app "
                       "password to gmail_creds.json first."),
        }
    client = _gmail.GmailClient(
        creds["email"], creds["app_password"], imap_factory=imap_factory
    )
    try:
        if not client.connect():
            return {"ok": False, "reason": "could not connect to Gmail"}
        unread = client.unread_count()
        latest = client.latest_unread(3) or []
    finally:
        client.close()
    return {
        "ok": True,
        "unread": unread,
        "latest": [
            {"from": m.get("from"), "subject": m.get("subject"),
             "date": m.get("date")}
            for m in latest
        ],
    }


# -- drive --------------------------------------------------------------------

class LocalDrive:
    """The local ``~/peter-files/`` folder as the Drive root.

    Sandbox-guarded (reads outside it are refused); lists and reads
    files the user already keeps there. This is the offline Drive:
    no upload, no cloud.
    """

    def __init__(self, root: str | None = None) -> None:
        self.root = root or peter_files_dir()

    def list_files(self, subpath: str = "") -> list[dict]:
        """Files under ``subpath`` (relative, sandboxed)."""
        target = guard_read(os.path.join(self.root, subpath))
        if not os.path.isdir(target):
            return []
        out = []
        for name in sorted(os.listdir(target)):
            full = os.path.join(target, name)
            out.append({
                "name": name,
                "path": os.path.relpath(full, self.root),
                "is_dir": os.path.isdir(full),
                "size": os.path.getsize(full) if os.path.isfile(full) else None,
            })
        return out

    def read_text(self, relpath: str, max_chars: int = 4000) -> str | None:
        """Text of one file (sandboxed); None when unreadable/binary."""
        target = guard_read(os.path.join(self.root, relpath))
        try:
            with open(target, encoding="utf-8") as f:
                return f.read(max_chars)
        except (OSError, UnicodeDecodeError):
            return None


class GoogleDriveProvider:
    """Google Drive — interface only, NOT configured.

    See :class:`GoogleCalendarProvider`: no API calls, no
    credentials, ``available()`` is False until the user opts in
    to ``google_drive`` AND supplies credentials.
    """

    def available(self, optins: OptInStore | None = None) -> tuple[bool, str]:
        store = optins or OptInStore()
        if not store.integration_enabled("google_drive"):
            return False, (
                "Google Drive is not enabled — opt in first "
                "(`python main.py phone optin google_drive on`)."
            )
        return False, (
            "Google Drive credentials are not set up yet — supply "
            "your own OAuth credentials first; Peter never uses a "
            "shared key."
        )


def drive_list(
    subpath: str = "",
    optins: OptInStore | None = None,
    drive: LocalDrive | None = None,
) -> list[dict]:
    """Gated Drive listing (opt-in ``drive`` required)."""
    _require_optin(optins, "drive")
    return (drive or LocalDrive()).list_files(subpath)


def drive_read(
    relpath: str,
    optins: OptInStore | None = None,
    drive: LocalDrive | None = None,
) -> str | None:
    """Gated Drive read (opt-in ``drive`` required)."""
    _require_optin(optins, "drive")
    return (drive or LocalDrive()).read_text(relpath)
