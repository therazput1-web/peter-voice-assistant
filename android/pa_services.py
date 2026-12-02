"""Moved verbatim from android/peter_android.py (Phase 7.1).

Extracted with extract.py (AST source segments); behaviour
unchanged. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations

import datetime
import difflib
import http.client
import imaplib
import json
import logging
import os
import random
import urllib.request
from pa_config import CONTACT_MIN_RATIO, GMAIL_IMAP_HOST, GMAIL_IMAP_PORT, IMAGE_EXTS, SYNC_APP, SYNC_VERSION, TRAIN_LIVE_URL, TRAIN_PNR_URL
from pa_parsers import parse_channel_stats, parse_live_status, parse_message_headers, parse_pnr_status
log = logging.getLogger("peter_android")



def find_phone_file(name: str, search_roots: list[str] | None = None) -> str | None:
    """Find the first file whose name contains ``name`` (case-insensitive).

    Searches Downloads, Documents and DCIM under Termux storage, at most
    two levels deep. Returns the full path or None.
    """
    needle = name.strip().lower()
    if not needle:
        return None
    if search_roots is None:
        home = os.path.expanduser("~")
        candidates = [
            os.path.join(home, "storage", "downloads"),
            os.path.join(home, "storage", "shared", "Download"),
            os.path.join(home, "storage", "documents"),
            os.path.join(home, "storage", "dcim"),
        ]
        search_roots = [path for path in candidates if os.path.isdir(path)]
    for root in search_roots:
        for dirpath, dirnames, filenames in os.walk(root):
            depth = dirpath[len(root):].count(os.sep)
            if depth >= 2:
                dirnames[:] = []
            for filename in filenames:
                if needle in filename.lower():
                    return os.path.join(dirpath, filename)
    return None


def pick_wallpaper(folder: str) -> str | None:
    """A random image from the wallpapers folder, or None when empty."""
    if not os.path.isdir(folder):
        return None
    images = [
        os.path.join(folder, name)
        for name in sorted(os.listdir(folder))
        if name.lower().endswith((".jpg", ".jpeg", ".png"))
    ]
    if not images:
        return None
    return random.choice(images)


def wallpaper_folders() -> list[str]:
    """Where Peter looks for wallpaper images on the phone."""
    home = os.path.expanduser("~")
    return [
        os.path.join(home, "storage", "dcim", "Wallpapers"),
        os.path.join(home, "storage", "pictures", "Wallpapers"),
    ]


def build_sync_data(memory: dict, schedules: list, reminders: list | None = None,
                    habits: dict | None = None, alarms: list | None = None) -> dict:
    """Assemble a sync payload from local data (timestamps = export time).

    v3.4.0: ``habits`` and ``alarms`` ride along too (merged by
    content on import, same as the laptop side). Old sync files
    without those keys still import fine.
    """
    now = datetime.datetime.now().isoformat(timespec="seconds")
    stamped = {
        key: {"value": value, "updated_at": now}
        for key, value in (memory or {}).items()
    }
    return {
        "app": SYNC_APP,
        "version": SYNC_VERSION,
        "exported_at": now,
        "memory": stamped,
        "schedules": list(schedules or []),
        "reminders": list(reminders or []),
        "habits": dict(habits or {}),
        "alarms": list(alarms or []),
    }


def merge_sync_data(local_memory: dict, local_schedules: list, incoming: dict):
    """Merge an imported payload into local data.

    Returns ``(memory, schedules, reminders, counts)``. Newest
    ``updated_at`` wins per memory key; schedules merge by (time, task).
    """
    counts = {"memory": 0, "schedules": 0, "reminders": 0}
    if not isinstance(incoming, dict) or incoming.get("app") != SYNC_APP:
        return local_memory, local_schedules, [], counts
    memory = dict(local_memory or {})
    for key, entry in (incoming.get("memory") or {}).items():
        if not isinstance(entry, dict) or "value" not in entry:
            continue
        if key not in memory or memory.get(key) != entry["value"]:
            counts["memory"] += 1
        memory[key] = entry["value"]
    schedules = list(local_schedules or [])
    seen = {(entry.get("time"), entry.get("task")) for entry in schedules if isinstance(entry, dict)}
    for entry in incoming.get("schedules") or []:
        if not isinstance(entry, dict):
            continue
        key = (entry.get("time"), entry.get("task"))
        if key not in seen:
            seen.add(key)
            schedules.append(entry)
            counts["schedules"] += 1
    reminders = []
    for line in incoming.get("reminders") or []:
        if isinstance(line, str) and line not in reminders:
            reminders.append(line)
            counts["reminders"] += 1
    return memory, schedules, reminders, counts


def merge_habit_data(local: dict, incoming: dict) -> tuple[dict, int]:
    """Merge habit dicts: union of done dates per habit. Returns (merged, added)."""
    merged = dict(local or {})
    added = 0
    for name, habit in (incoming or {}).items():
        if not isinstance(habit, dict):
            continue
        existing = merged.get(name)
        if existing is None:
            merged[name] = {"done": list(habit.get("done") or [])}
            added += 1
            continue
        done = set(existing.get("done") or [])
        for day in habit.get("done") or []:
            if day not in done:
                done.add(day)
                added += 1
        existing["done"] = sorted(done)
    return merged, added


def merge_alarm_lists(local: list, incoming: list) -> tuple[list, int]:
    """Merge daily alarms, deduping by time. Returns (merged, added)."""
    merged = list(local or [])
    seen = {str(e.get("time")) for e in merged if isinstance(e, dict)}
    added = 0
    for entry in incoming or []:
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("time"))
        if key not in seen:
            seen.add(key)
            merged.append(entry)
            added += 1
    return merged, added


def _fetch_train_json(url: str, opener=None) -> dict | None:
    open_url = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.4"})
        with open_url(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
        log.warning("Train API request failed.")
        return None


def fetch_pnr_status(pnr: str, api_key: str, opener=None) -> dict | None:
    """PNR status from the provider. None on any failure."""
    if not pnr or not api_key:
        return None
    url = TRAIN_PNR_URL.format(pnr=pnr, key=api_key)
    return parse_pnr_status(_fetch_train_json(url, opener) or {})


def fetch_live_status(train_no: str, date_str: str, api_key: str,
                      opener=None) -> dict | None:
    """Live running status for a train number on a date (DD-MM-YYYY)."""
    if not train_no or not api_key:
        return None
    url = TRAIN_LIVE_URL.format(train=train_no, date=date_str, key=api_key)
    return parse_live_status(_fetch_train_json(url, opener) or {})


def latest_photo(folders: list[str]) -> str | None:
    """Newest image file in any of ``folders`` (camera roll first)."""
    newest: str | None = None
    newest_mtime = -1.0
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not name.lower().endswith(IMAGE_EXTS):
                continue
            path = os.path.join(folder, name)
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            if mtime > newest_mtime:
                newest_mtime = mtime
                newest = path
    return newest


def find_image_file(name: str, search_roots: list[str]) -> str | None:
    """Find an image by (partial) file name under the search roots."""
    needle = (name or "").strip().lower()
    if not needle:
        return None
    for root in search_roots:
        for dirpath, _dirs, files in os.walk(root):
            for filename in files:
                if not filename.lower().endswith(IMAGE_EXTS):
                    continue
                if needle in filename.lower():
                    return os.path.join(dirpath, filename)
    return None


def fetch_channel_stats(channel_id: str, api_key: str, opener=None) -> dict | None:
    """Channel statistics from the YouTube Data API. None on failure."""
    if not channel_id or not api_key:
        return None
    url = (
        "https://www.googleapis.com/youtube/v3/channels"
        f"?part=snippet,statistics&id={channel_id}&key={api_key}"
    )
    open_url = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.4"})
        with open_url(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
        log.warning("YouTube API request failed.")
        return None
    return parse_channel_stats(data)


class GmailClient:
    """Unread mail over IMAP. ``imap_factory`` is injectable (tests)."""

    def __init__(self, address: str, app_password: str, imap_factory=None):
        self.address = address
        self.app_password = app_password
        self._factory = imap_factory or imaplib.IMAP4_SSL
        self._imap = None

    def connect(self) -> bool:
        """Log in and select INBOX. False on any failure."""
        try:
            self._imap = self._factory(GMAIL_IMAP_HOST, GMAIL_IMAP_PORT)
            self._imap.login(self.address, self.app_password)
            status, _ = self._imap.select("INBOX")
            return status == "OK"
        except Exception:  # noqa: BLE001 - injectable IMAP factory; imaplib.IMAP4.error has no stdlib base, any failure is "login failed"
            log.warning("Gmail IMAP login failed.")
            self._imap = None
            return False

    def _ensure(self) -> bool:
        if self._imap is None:
            return self.connect()
        return True

    def unread_count(self) -> int | None:
        """Number of unread messages, or None on failure."""
        if not self._ensure():
            return None
        try:
            status, data = self._imap.search(None, "UNSEEN")
            if status != "OK":
                return None
            ids = (data[0] or b"").split()
            return len(ids)
        except Exception:  # noqa: BLE001 - IMAP errors plus the injectable fake can raise anything; any failure is "no count"
            log.warning("Gmail unread search failed.")
            return None

    def latest_unread(self, count: int = 3) -> list[dict] | None:
        """Sender + subject of the latest unread messages, or None."""
        if not self._ensure():
            return None
        try:
            status, data = self._imap.search(None, "UNSEEN")
            if status != "OK":
                return None
            ids = (data[0] or b"").split()
            if not ids:
                return []
            out = []
            for message_id in reversed(ids[-count:]):
                status, fetched = self._imap.fetch(
                    message_id, "(BODY.PEEK[HEADER])"
                )
                if status != "OK" or not fetched:
                    continue
                raw = fetched[0][1] if isinstance(fetched[0], tuple) else b""
                if raw:
                    out.append(parse_message_headers(raw))
            return out
        except Exception:  # noqa: BLE001 - IMAP errors plus the injectable fake can raise anything; any failure is "no mail"
            log.warning("Gmail fetch failed.")
            return None

    def close(self) -> None:
        """Log out (best effort)."""
        if self._imap is not None:
            try:
                self._imap.close()
            except Exception:  # noqa: BLE001 - best-effort cleanup must never raise
                pass
            try:
                self._imap.logout()
            except Exception:  # noqa: BLE001 - best-effort cleanup must never raise
                pass
            self._imap = None


def load_contacts(path: str) -> list[dict]:
    """Contacts from a JSON file: [{"name": ..., "number": ...}].

    Returns [] when the file is missing or broken. Entries without a
    name or a number are dropped.
    """
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    contacts = []
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        entries = [
            {"name": name, "number": number}
            for name, number in data.items()
        ]
    else:
        return []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name", "")).strip()
        number = str(entry.get("number", "")).strip()
        if name and number:
            contacts.append({"name": name, "number": number})
    return contacts


def _contact_score(name: str, needle: str) -> float:
    """How well ``needle`` matches a contact ``name`` (0..1)."""
    name = name.strip().lower()
    needle = needle.strip().lower()
    if not name or not needle:
        return 0.0
    if needle == name:
        return 1.0
    if needle in name or name in needle:
        return 0.9
    best = difflib.SequenceMatcher(None, needle, name).ratio()
    for token in name.split():
        best = max(best, difflib.SequenceMatcher(None, needle, token).ratio())
    return best


def find_contact(name: str, contacts: list[dict]) -> dict | None:
    """Best matching contact for ``name``, or None when nothing is close."""
    needle = (name or "").strip().lower()
    if not needle or not contacts:
        return None
    scored = sorted(
        ((entry, _contact_score(entry.get("name", ""), needle)) for entry in contacts),
        key=lambda item: item[1],
        reverse=True,
    )
    best, score = scored[0]
    return best if score >= CONTACT_MIN_RATIO else None


def find_contacts(name: str, contacts: list[dict]) -> list[dict]:
    """All contacts close to ``name``, best first (for "which one?" asks)."""
    needle = (name or "").strip().lower()
    if not needle or not contacts:
        return []
    scored = sorted(
        ((entry, _contact_score(entry.get("name", ""), needle)) for entry in contacts),
        key=lambda item: item[1],
        reverse=True,
    )
    return [entry for entry, score in scored if score >= CONTACT_MIN_RATIO]


def _sms_is_unread(entry: dict) -> bool:
    """True when a termux-sms-inbox entry is unread (read == 0 / false)."""
    read = entry.get("read", 1)
    if isinstance(read, bool):
        return not read
    if isinstance(read, str):
        return read.strip().lower() in ("0", "false", "no")
    try:
        return int(read) == 0
    except (TypeError, ValueError):
        return False


def latest_unread_sms(messages: list[dict]) -> dict | None:
    """The newest unread message, or None when there is none."""
    for entry in messages:
        if _sms_is_unread(entry):
            return entry
    return None
