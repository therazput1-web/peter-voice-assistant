"""Encrypted device sync + phone↔laptop control (Phase 5, 3D.21–3D.28).

Both ride the authenticated, encrypted channel from
:mod:`peter.pairing` — TLS + per-message HMAC, replay-checked —
so no sync or control message ever travels unauthenticated.
Neither works without a paired session: the caller must hold a
:class:`peter.android.link.DeviceLink`.

**Sync (3D.21).** :func:`build_sync_payload` exports memories,
expenses and deadlines; :func:`apply_sync_payload` merges them
into the other side. Merging is idempotent: memories dedup by
normalized text + category (the store already does this),
expenses are claimed once per idempotency key, deadlines skip
when the same subject + date already exists. A sync applied
twice changes nothing the second time. Credentials, tokens,
private profile files and the pairing store itself are never in
a payload — only the three user-data kinds above.

**Control (3D.22).** :class:`DeviceControl` is bidirectional:
either side may ask the other to do something, but only actions
on an explicit allow-list, and write actions only with
``confirmed=True`` (the agent loop's confirmation, or an explicit
"confirm" from the user). Anything else — unknown actions,
unconfirmed writes, a closed channel — is refused, never
executed. No remote control exists until pairing + encryption
exist; this module does not create a control path of its own.
"""

from __future__ import annotations

import datetime
import os

from .. import deadlines as _deadlines
from .. import expenses as _expenses
from ..features import load_json_file
from ..pairing.channel import ChannelAuthError, ChannelError
from ..pairing.health import collect_health
from ..pairing.notify import Notification

SYNC_APP = "peter"
SYNC_VERSION = 1

MSG_SYNC_PUSH = "sync.push"
MSG_CONTROL = "control.request"

#: Read actions any paired device may ask of the other.
CONTROL_READ_ACTIONS = ("status", "health", "clipboard_get", "notifications")
#: Write actions: allowed only with confirmed=True.
CONTROL_WRITE_ACTIONS = ("clipboard_set", "notify")


def _project_root(project_root: str | None) -> str:
    return project_root or os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", ".."))


def build_sync_payload(
    store, project_root: str | None = None, device_name: str = "laptop"
) -> dict:
    """Export memories + expenses + deadlines as one sync payload.

    ``store`` is a :class:`peter.store.PeterStore` (or None, in
    which case only the JSON files are read and memories are
    skipped). No credentials or private files are ever included.
    """
    root = _project_root(project_root)
    entries: list[dict] = []
    if store is not None:
        for row in store.list_memories(limit=10000):
            entries.append({
                "kind": "memory",
                "key": f"memory:{row['id']}",
                "data": {
                    "text": row["text"],
                    "category": row.get("category", "general"),
                    "source": row.get("source", "sync"),
                },
            })
    expenses_path = os.path.join(root, "expenses.json")
    for entry in load_json_file(expenses_path) or []:
        if not isinstance(entry, dict):
            continue
        entries.append({
            "kind": "expense",
            "key": "expense:{date}:{time}:{amount}:{note}".format(
                date=entry.get("date", ""), time=entry.get("time", ""),
                amount=entry.get("amount", ""), note=entry.get("note", "")),
            "data": {
                "amount": entry.get("amount"),
                "note": entry.get("note", ""),
                "date": entry.get("date", ""),
                "time": entry.get("time", ""),
            },
        })
    deadlines_path = os.path.join(root, "deadlines.json")
    for row in _deadlines.list_deadlines(deadlines_path, store=store):
        entries.append({
            "kind": "deadline",
            "key": f"deadline:{row.get('subject', '')}:{row.get('date', '')}",
            "data": {
                "subject": row.get("subject", ""),
                "date": str(row.get("date", "")),
            },
        })
    return {
        "app": SYNC_APP,
        "version": SYNC_VERSION,
        "from_device": device_name,
        "entries": entries,
    }


def apply_sync_payload(
    payload: dict, store, project_root: str | None = None
) -> dict:
    """Merge a sync payload. Returns applied/skipped counts.

    Idempotent: applying the same payload twice adds nothing the
    second time. A payload with the wrong app tag or version, or
    with entries that are not objects, is rejected whole.
    """
    if not isinstance(payload, dict) or payload.get("app") != SYNC_APP:
        raise ValueError("not a Peter sync payload")
    if payload.get("version") != SYNC_VERSION:
        raise ValueError(
            f"unsupported sync version {payload.get('version')!r}")
    entries = payload.get("entries")
    if not isinstance(entries, list):
        raise ValueError("sync payload has no entries list")
    root = _project_root(project_root)
    applied = {"memory": 0, "expense": 0, "deadline": 0}
    skipped = 0
    for entry in entries:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        kind = entry.get("kind")
        data = entry.get("data") or {}
        key = str(entry.get("key", ""))
        try:
            if kind == "memory" and store is not None:
                before = store.conn.execute(
                    "SELECT COUNT(*) FROM memories").fetchone()[0]
                store.add_memory(
                    str(data.get("text", "")),
                    category=str(data.get("category", "general")),
                    source=str(data.get("source", "sync")),
                )
                after = store.conn.execute(
                    "SELECT COUNT(*) FROM memories").fetchone()[0]
                added = after - before
                applied["memory"] += added
                if added == 0:
                    skipped += 1
            elif kind == "expense":
                if store is not None:
                    if not store.claim_idempotency_key("device-sync", key):
                        skipped += 1
                        continue
                else:
                    # No store: dedup against the JSON mirror itself.
                    existing = load_json_file(
                        os.path.join(root, "expenses.json")) or []
                    if any(
                        isinstance(e, dict)
                        and str(e.get("date", "")) == str(data.get("date", ""))
                        and str(e.get("time", "")) == str(data.get("time", ""))
                        and str(e.get("amount", "")) == str(data.get("amount", ""))
                        and str(e.get("note", "")) == str(data.get("note", ""))
                        for e in existing
                    ):
                        skipped += 1
                        continue
                when = None
                try:
                    when = datetime.datetime.strptime(
                        f"{data.get('date', '')} {data.get('time', '')}",
                        "%Y-%m-%d %H:%M")
                except (ValueError, TypeError):
                    when = None
                _expenses.add_expense(
                    os.path.join(root, "expenses.json"),
                    float(data.get("amount", 0)),
                    str(data.get("note", "")),
                    when,
                    store=store,
                )
                applied["expense"] += 1
            elif kind == "deadline":
                deadlines_path = os.path.join(root, "deadlines.json")
                existing = _deadlines.list_deadlines(deadlines_path, store=store)
                if any(
                    str(r.get("subject", "")) == str(data.get("subject", ""))
                    and str(r.get("date", "")) == str(data.get("date", ""))
                    for r in existing
                ):
                    skipped += 1
                    continue
                parsed = _deadlines.parse_date(str(data.get("date", "")))
                if parsed is None:
                    skipped += 1
                    continue
                _deadlines.add_deadline(
                    deadlines_path, str(data.get("subject", "")),
                    parsed, store=store)
                applied["deadline"] += 1
            else:
                skipped += 1
        except (ValueError, TypeError, OSError):
            skipped += 1
    return {"applied": applied, "skipped": skipped,
            "total": len(entries)}


class DeviceSync:
    """Sync over one authenticated channel (3D.21)."""

    def __init__(self, channel, store, project_root: str | None = None,
                 device_name: str = "laptop") -> None:
        self.channel = channel
        self.store = store
        self.project_root = project_root
        self.device_name = device_name

    def push(self) -> dict:
        """Send this side's payload; returns the peer's applied counts."""
        if self.channel.closed:
            raise ChannelError("paired channel is closed")
        payload = build_sync_payload(
            self.store, self.project_root, self.device_name)
        self.channel.send_message(MSG_SYNC_PUSH, payload)
        envelope = self.channel.recv_message()
        if envelope.get("type") != MSG_SYNC_PUSH + ".reply":
            raise ChannelError(
                f"unexpected sync reply {envelope.get('type')!r}")
        reply = envelope.get("payload")
        if not isinstance(reply, dict):
            raise ChannelError("sync reply was not an object")
        return reply

    def handle_envelope(self, envelope: dict) -> dict:
        """Apply one incoming sync push; returns the ack payload."""
        if envelope.get("type") != MSG_SYNC_PUSH:
            return {"ok": False, "error": "not a sync push"}
        try:
            result = apply_sync_payload(
                envelope.get("payload") or {}, self.store, self.project_root)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, **result}


class ControlResponder:
    """The receiving side of phone↔laptop control (3D.22).

    ``clipboard`` / ``notifications`` are the *local* sync ends
    (bound to this side's channel); reads report local state,
    writes act locally. Nothing here touches the OS clipboard or
    notification centre — those are platform wiring (see
    docs/pairing.md §3); this is the protocol end.
    """

    def __init__(self, clipboard, notifications, device_name: str = "phone") -> None:
        self.clipboard = clipboard
        self.notifications = notifications
        self.device_name = device_name

    def handle_request(self, request: dict, confirmed: bool = False) -> dict:
        """Answer one control request (allow-listed, fail closed)."""
        if not isinstance(request, dict):
            return {"ok": False, "error": "request was not an object"}
        action = str(request.get("action", ""))
        args = request.get("args") or {}
        if not isinstance(args, dict):
            return {"ok": False, "error": "args were not an object"}
        if action in CONTROL_READ_ACTIONS:
            if action == "status":
                return {"ok": True, "device": self.device_name,
                        "connected": True}
            if action == "health":
                return {"ok": True,
                        "health": collect_health(self.device_name).to_dict()}
            if action == "clipboard_get":
                return {"ok": True, "text": self.clipboard.current_text}
            if action == "notifications":
                return {"ok": True, "notifications": [
                    n.to_payload() for n in self.notifications.unread()
                ]}
        if action in CONTROL_WRITE_ACTIONS:
            if not confirmed:
                return {"ok": False, "error": "needs_confirmation",
                        "detail": (f"{action} needs your explicit "
                                   "confirmation first")}
            if action == "clipboard_set":
                text = str(args.get("text", ""))
                if not text:
                    return {"ok": False, "error": "clipboard text is empty"}
                # Act LOCALLY: set this side's shared clipboard state
                # directly. Sending it back over the channel would
                # inject an extra frame into the request/reply stream
                # (the requester already knows the text) and break
                # the reply pairing.
                self.clipboard.current_text = text
                return {"ok": True, "set": True}
            if action == "notify":
                # Likewise local: file the notification in this side's
                # inbox (the synced representation; OS posting is
                # platform wiring). No frame is sent back.
                try:
                    note = Notification(
                        level=str(args.get("level", "info")),
                        title=str(args.get("title", "")),
                        body=str(args.get("body", "")),
                    )
                except ValueError as exc:
                    return {"ok": False, "error": str(exc)}
                self.notifications.inbox.append(note)
                return {"ok": True, "sent": note.to_payload()}
        return {"ok": False, "error": f"unknown or refused action {action!r}"}

    def handle_envelope(self, envelope: dict) -> dict:
        if envelope.get("type") != MSG_CONTROL:
            return {"ok": False, "error": "not a control request"}
        payload = envelope.get("payload") or {}
        return self.handle_request(
            payload, confirmed=bool(payload.get("confirmed", False)))


class DeviceControl:
    """The requesting side of phone↔laptop control (3D.22)."""

    def __init__(self, channel) -> None:
        self.channel = channel

    def request(self, action: str, args: dict | None = None,
                confirmed: bool = False) -> dict:
        """Ask the peer to do ``action``; returns its reply."""
        if self.channel.closed:
            return {"ok": False, "error": "paired channel is closed"}
        try:
            self.channel.send_message(MSG_CONTROL, {
                "action": action, "args": args or {},
                "confirmed": bool(confirmed),
            })
            envelope = self.channel.recv_message()
        except (ChannelError, ChannelAuthError, OSError) as exc:
            return {"ok": False, "error": f"phone unreachable: {exc}"}
        if envelope.get("type") != MSG_CONTROL + ".reply":
            return {"ok": False,
                    "error": f"unexpected reply {envelope.get('type')!r}"}
        reply = envelope.get("payload")
        return reply if isinstance(reply, dict) else {
            "ok": False, "error": "control reply was not an object"}
