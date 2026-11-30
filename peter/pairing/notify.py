"""Cross-device notifications over a paired channel.

Message type: ``notify`` with a payload of::

    {"msg_id": ..., "seq": ..., "level": ..., "title": ..., "body": ...}

Levels are ``info``, ``warning``, ``alert`` and ``reminder`` -- a
reminder fired on the laptop can surface on the phone, and vice
versa. Same application-level rules as the clipboard sync
(:mod:`peter.pairing.clipboard`): dedup by message id, ordering by
per-sender sequence number, stale retransmits ignored, and the
channel's HMAC/replay checks run first.

What this module does *not* do: it does not post to the OS
notification centre (no stdlib API for that; the Windows toast /
Android notification wiring belongs to Phase 5 device work).
:class:`NotificationHub` keeps a bounded inbox in memory and exposes
it; the device layer reads from there. The protocol itself is fully
implemented and loopback-tested.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

NOTIFY = "notify"

LEVELS = ("info", "warning", "alert", "reminder")

MAX_TITLE_CHARS = 200
MAX_BODY_CHARS = 2000
MAX_INBOX = 200
MAX_SEEN_IDS = 1000


@dataclass
class Notification:
    """One cross-device notification."""

    level: str
    title: str
    body: str = ""
    msg_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    seq: int = 0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def __post_init__(self) -> None:
        if self.level not in LEVELS:
            raise ValueError(f"unknown notification level: {self.level!r}")
        if not self.title.strip():
            raise ValueError("notification title must not be empty")
        if len(self.title) > MAX_TITLE_CHARS:
            raise ValueError(f"notification title exceeds {MAX_TITLE_CHARS} chars")
        if len(self.body) > MAX_BODY_CHARS:
            raise ValueError(f"notification body exceeds {MAX_BODY_CHARS} chars")

    def to_payload(self) -> dict:
        return {
            "msg_id": self.msg_id,
            "seq": self.seq,
            "level": self.level,
            "title": self.title,
            "body": self.body,
            "created_at": self.created_at,
        }

    @classmethod
    def from_payload(cls, payload: dict) -> "Notification":
        return cls(
            level=str(payload.get("level") or "info"),
            title=str(payload.get("title") or ""),
            body=str(payload.get("body") or ""),
            msg_id=str(payload.get("msg_id") or uuid.uuid4().hex),
            seq=int(payload.get("seq") or 0),
            created_at=str(payload.get("created_at") or ""),
        )


class NotificationHub:
    """One end of notification sync. Wraps a :class:`SecureChannel`.

    :meth:`send` pushes a notification to the peer; :meth:`handle_envelope`
    files an incoming one into :attr:`inbox` and returns ``"applied"``,
    ``"duplicate"``, ``"stale"`` or ``"rejected"``.
    """

    def __init__(self, channel, device_name: str) -> None:
        self.channel = channel
        self.device_name = device_name
        self.inbox: list[Notification] = []
        self._send_seq = 0
        self._recv_seq = 0
        self._seen_ids: set[str] = set()

    def send(
        self, level: str, title: str, body: str = ""
    ) -> Notification:
        """Send a notification to the peer. Returns it."""
        self._send_seq += 1
        note = Notification(level=level, title=title, body=body, seq=self._send_seq)
        self.channel.send_message(NOTIFY, note.to_payload())
        return note

    def handle_envelope(self, envelope: dict) -> str:
        """File one incoming channel envelope. Returns the outcome."""
        if envelope.get("type") != NOTIFY:
            return "rejected"
        try:
            note = Notification.from_payload(envelope.get("payload") or {})
        except (ValueError, TypeError):
            return "rejected"
        if note.msg_id in self._seen_ids:
            return "duplicate"
        if note.seq <= self._recv_seq:
            return "stale"
        self._seen_ids.add(note.msg_id)
        if len(self._seen_ids) > MAX_SEEN_IDS:
            self._seen_ids = set(list(self._seen_ids)[-MAX_SEEN_IDS:])
        self._recv_seq = note.seq
        self.inbox.append(note)
        self.inbox = self.inbox[-MAX_INBOX:]
        return "applied"

    def unread(self) -> list[Notification]:
        """Everything received so far (no read-tracking yet -- Phase 5)."""
        return list(self.inbox)
