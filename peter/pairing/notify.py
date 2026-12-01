"""Cross-device notifications over a paired channel.

Message type: ``notify`` with a payload of::

    {"msg_id": ..., "seq": ..., "level": ..., "title": ..., "body": ...}

Levels are ``info``, ``warning``, ``alert`` and ``reminder`` -- a
reminder fired on the laptop can surface on the phone, and vice
versa. Same application-level rules as the clipboard sync
(:mod:`peter.pairing.clipboard`): dedup by message id, ordering by
per-sender sequence number, stale retransmits ignored, and the
channel's HMAC/replay checks run first.

Management (P4.1 P5 item 123) — beyond send + list, a notification
can now be *dismissed* (removed locally and the peer told to
dismiss it too, ``notify.dismiss``), *acted on* (``notify.action``
asks the peer to tap one of the notification's actions), or
*replied to* (``notify.reply`` carries the reply text; the reply
itself is only ever sent through the user-approval flow in
:meth:`NotificationHub.propose_reply` /
:meth:`NotificationHub.confirm_reply`, built on
:mod:`peter.confirm` — a wrong nonce sends nothing).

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
NOTIFY_DISMISS = "notify.dismiss"
NOTIFY_ACTION = "notify.action"
NOTIFY_REPLY = "notify.reply"

LEVELS = ("info", "warning", "alert", "reminder")

MAX_TITLE_CHARS = 200
MAX_BODY_CHARS = 2000
MAX_INBOX = 200
MAX_SEEN_IDS = 1000


@dataclass
class Notification:
    """One cross-device notification.

    ``actions`` (P5 item 123) are the notification's own action
    labels as posted on the phone (e.g. ``["Reply", "Mark read"]``)
    — the laptop can ask the peer to tap one of them with
    :meth:`NotificationHub.act_on`. Empty when the phone posted
    none.
    """

    level: str
    title: str
    body: str = ""
    msg_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    seq: int = 0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    actions: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.level not in LEVELS:
            raise ValueError(f"unknown notification level: {self.level!r}")
        if not self.title.strip():
            raise ValueError("notification title must not be empty")
        if len(self.title) > MAX_TITLE_CHARS:
            raise ValueError(f"notification title exceeds {MAX_TITLE_CHARS} chars")
        if len(self.body) > MAX_BODY_CHARS:
            raise ValueError(f"notification body exceeds {MAX_BODY_CHARS} chars")
        if not isinstance(self.actions, list) or any(
            not isinstance(a, str) for a in self.actions
        ):
            raise ValueError("notification actions must be a list of strings")

    def to_payload(self) -> dict:
        return {
            "msg_id": self.msg_id,
            "seq": self.seq,
            "level": self.level,
            "title": self.title,
            "body": self.body,
            "created_at": self.created_at,
            "actions": list(self.actions),
        }

    @classmethod
    def from_payload(cls, payload: dict) -> "Notification":
        actions = payload.get("actions") or []
        if not isinstance(actions, list):
            actions = []
        return cls(
            level=str(payload.get("level") or "info"),
            title=str(payload.get("title") or ""),
            body=str(payload.get("body") or ""),
            msg_id=str(payload.get("msg_id") or uuid.uuid4().hex),
            seq=int(payload.get("seq") or 0),
            created_at=str(payload.get("created_at") or ""),
            actions=[str(a) for a in actions],
        )


class NotificationHub:
    """One end of notification sync. Wraps a :class:`SecureChannel`.

    :meth:`send` pushes a notification to the peer; :meth:`handle_envelope`
    files an incoming one into :attr:`inbox` and returns ``"applied"``,
    ``"duplicate"``, ``"stale"`` or ``"rejected"``. Management (P5
    item 123): :meth:`dismiss` removes a notification locally and
    tells the peer to dismiss it; :meth:`act_on` asks the peer to
    tap one of the notification's own actions; :meth:`propose_reply`
    / :meth:`confirm_reply` send a reply only after the user's
    ``yes <nonce>`` confirmation.
    """

    def __init__(self, channel, device_name: str) -> None:
        self.channel = channel
        self.device_name = device_name
        self.inbox: list[Notification] = []
        #: Replies/actions the peer reports having performed, in
        #: arrival order (see :meth:`handle_envelope`).
        self._replies: list[dict] = []
        self._actions_taken: list[dict] = []
        self._send_seq = 0
        self._recv_seq = 0
        self._seen_ids: set[str] = set()

    @property
    def peer_replies(self) -> list[dict]:
        """Replies the peer reports having sent (``notify.reply`` acks)."""
        return list(self._replies)

    @property
    def peer_actions(self) -> list[dict]:
        """Actions the peer reports having tapped (``notify.action`` acks)."""
        return list(self._actions_taken)

    def send(
        self, level: str, title: str, body: str = ""
    ) -> Notification:
        """Send a notification to the peer. Returns it."""
        self._send_seq += 1
        note = Notification(level=level, title=title, body=body, seq=self._send_seq)
        self.channel.send_message(NOTIFY, note.to_payload())
        return note

    def handle_envelope(self, envelope: dict) -> str:
        """File one incoming channel envelope. Returns the outcome.

        ``notify`` files a notification (``"applied"``,
        ``"duplicate"``, ``"stale"`` or ``"rejected"``).
        ``notify.dismiss`` removes a notification the peer
        dismissed (``"applied"`` or ``"unknown"`` when the id is
        not in the inbox). ``notify.action`` / ``notify.reply``
        arriving here are acknowledgements of an action/reply the
        peer performed — recorded as ``"applied"`` when they name
        a known notification, ``"unknown"`` otherwise.
        """
        msg_type = envelope.get("type")
        payload = envelope.get("payload") or {}
        if msg_type == NOTIFY_DISMISS:
            msg_id = str(payload.get("msg_id") or "")
            before = len(self.inbox)
            self.inbox = [n for n in self.inbox if n.msg_id != msg_id]
            return "applied" if len(self.inbox) < before else "unknown"
        if msg_type in (NOTIFY_ACTION, NOTIFY_REPLY):
            msg_id = str(payload.get("msg_id") or "")
            if any(n.msg_id == msg_id for n in self.inbox):
                if msg_type == NOTIFY_REPLY:
                    self._replies.append({
                        "msg_id": msg_id,
                        "text": str(payload.get("text") or ""),
                    })
                else:
                    self._actions_taken.append({
                        "msg_id": msg_id,
                        "action": str(payload.get("action") or ""),
                    })
                return "applied"
            return "unknown"
        if msg_type != NOTIFY:
            return "rejected"
        try:
            note = Notification.from_payload(payload)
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

    def find(self, msg_id: str) -> Notification | None:
        """The inbox notification with this id, or None."""
        return next((n for n in self.inbox if n.msg_id == msg_id), None)

    # -- management (P5 item 123): dismiss / act-on / reply ----------

    def dismiss(self, msg_id: str) -> dict:
        """Dismiss a notification: remove it locally and tell the
        peer to dismiss it on its side too.

        Returns ``{"ok", "dismissed": bool, "reason"}`` — unknown
        ids are reported, not silently "dismissed".
        """
        note = self.find(msg_id)
        if note is None:
            return {"ok": False, "dismissed": False,
                    "reason": f"no notification {msg_id!r} in the inbox"}
        self.inbox = [n for n in self.inbox if n.msg_id != msg_id]
        self.channel.send_message(NOTIFY_DISMISS, {"msg_id": msg_id})
        return {"ok": True, "dismissed": True, "title": note.title}

    def act_on(self, msg_id: str, action: str) -> dict:
        """Ask the peer to tap one of the notification's actions
        (e.g. "Mark read"). The action must be one of the
        notification's own ``actions`` — an action the notification
        never offered is refused, never guessed. The peer performs
        the tap; this side only sends the request.
        """
        note = self.find(msg_id)
        if note is None:
            return {"ok": False, "reason": f"no notification {msg_id!r} in the inbox"}
        action = (action or "").strip()
        if not action:
            return {"ok": False, "reason": "an action label is required"}
        if note.actions:
            offered = next(
                (a for a in note.actions if a.lower() == action.lower()),
                None,
            )
            if offered is None:
                return {"ok": False,
                        "reason": f"notification offers no action {action!r} "
                                  f"(it offers: {', '.join(note.actions)})"}
            action = offered  # use the notification's own casing
        self.channel.send_message(
            NOTIFY_ACTION, {"msg_id": msg_id, "action": action})
        return {"ok": True, "action": action, "title": note.title}

    def send_reply(self, msg_id: str, text: str) -> dict:
        """Send a reply to a notification directly over the channel.

        Only call this AFTER the user has confirmed the reply
        through the caller's own confirmation flow — the tool's
        double-confirmation (agent-loop confirmation + "confirm"
        in the query), or the nonce flow in :meth:`propose_reply` /
        :meth:`confirm_reply`. Calling it without any confirmation
        would send a message the user never approved.
        """
        note = self.find(msg_id)
        if note is None:
            return {"ok": False, "sent": None,
                    "reason": f"no notification {msg_id!r} in the inbox"}
        text = (text or "").strip()
        if not text:
            return {"ok": False, "sent": None,
                    "reason": "a reply text is required"}
        if len(text) > MAX_BODY_CHARS:
            return {"ok": False, "sent": None,
                    "reason": f"reply exceeds {MAX_BODY_CHARS} chars"}
        self.channel.send_message(
            NOTIFY_REPLY, {"msg_id": msg_id, "text": text})
        return {"ok": True, "sent": {"msg_id": msg_id, "text": text,
                                     "title": note.title}}

    def propose_reply(self, msg_id: str, text: str,
                      manager, source_query: str = "") -> dict:
        """Propose a reply to a notification — but do NOT send it.

        Arms a nonce proposal (``yes <nonce>``) on the given
        :class:`peter.confirm.ConfirmationManager` and returns the
        nonce to speak to the user. The reply is only sent by
        :meth:`confirm_reply` after the user confirms with the
        right nonce; a wrong nonce, a bare "yes", or an expired
        proposal sends nothing. This is the item-112 approval
        flow applied to notification replies.
        """
        note = self.find(msg_id)
        if note is None:
            return {"ok": False, "nonce": None,
                    "reason": f"no notification {msg_id!r} in the inbox"}
        text = (text or "").strip()
        if not text:
            return {"ok": False, "nonce": None,
                    "reason": "a reply text is required"}
        if len(text) > MAX_BODY_CHARS:
            return {"ok": False, "nonce": None,
                    "reason": f"reply exceeds {MAX_BODY_CHARS} chars"}
        nonce = manager.propose(
            "notification_reply",
            {"msg_id": msg_id, "text": text},
            source_query=source_query or f"reply to {note.title}",
        )
        return {"ok": True, "nonce": nonce, "title": note.title,
                "text": text}

    def confirm_reply(self, user_text: str, manager) -> dict:
        """Confirm a proposed reply with ``yes <nonce>`` and send it.

        Returns ``{"ok": True, "sent": ...}`` only when the nonce
        matched and the ``notify.reply`` message went out; anything
        else returns ``{"ok": False, "sent": None, "reason": ...}``
        and nothing is sent.
        """
        pending = manager.confirm(user_text)
        if pending is None or pending.action != "notification_reply":
            return {"ok": False, "sent": None,
                    "reason": "no matching confirmation — nothing sent"}
        msg_id = pending.args.get("msg_id")
        text = pending.args.get("text")
        note = self.find(msg_id) if msg_id else None
        if note is None:
            return {"ok": False, "sent": None,
                    "reason": "that notification is no longer in the inbox"}
        self.channel.send_message(
            NOTIFY_REPLY, {"msg_id": msg_id, "text": text})
        return {"ok": True, "sent": {"msg_id": msg_id, "text": text,
                                     "title": note.title}}
