"""Universal clipboard sync over a paired channel.

Message types (all carried as channel envelopes)::

    clipboard.set    -- {"text": ...}   replace the shared clipboard
    clipboard.clear  -- {}               empty the shared clipboard

Each message carries a unique id and a per-sender sequence number.
:mod:`peter.pairing.channel` already rejects replays and duplicate
ids at the transport layer; :class:`ClipboardSync` adds the
application-level rules:

- **Dedup**: a message id seen before is ignored.
- **Ordering**: only messages with a sequence number strictly greater
  than the last applied one are applied. A stale retransmit (lower
  seq) is ignored, never rewinding the clipboard.
- **Integrity**: the payload hash (SHA-256 of the text) travels with
  the message and is checked on receipt; a mismatch is rejected.

What this module does *not* do (honest scope): it does not touch the
operating system's clipboard. There is no clipboard API in the
standard library, and the platform-specific routes (Win32, Termux:API
on the phone, ``xclip``/``wl-copy`` on Linux) belong to the Phase 5
device wiring. Instead, :class:`ClipboardSync` keeps the current
shared text in memory (``current_text``) plus a bounded history, and
exposes it for that wiring to apply. The sync protocol itself -- the
part testable without a second device -- is fully implemented and
loopback-tested.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field

CLIPBOARD_SET = "clipboard.set"
CLIPBOARD_CLEAR = "clipboard.clear"

MAX_TEXT_CHARS = 1_000_000  # 1M chars: a clipboard is text, not a file
MAX_HISTORY = 50
MAX_SEEN_IDS = 1000


@dataclass
class ClipboardMessage:
    """One clipboard event. ``seq`` orders messages from one sender."""

    kind: str  # CLIPBOARD_SET or CLIPBOARD_CLEAR
    text: str = ""
    msg_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    seq: int = 0
    text_sha256: str = ""

    def __post_init__(self) -> None:
        if self.kind not in (CLIPBOARD_SET, CLIPBOARD_CLEAR):
            raise ValueError(f"unknown clipboard message kind: {self.kind!r}")
        if len(self.text) > MAX_TEXT_CHARS:
            raise ValueError(f"clipboard text exceeds {MAX_TEXT_CHARS} chars")
        if self.kind == CLIPBOARD_SET and not self.text_sha256:
            self.text_sha256 = hashlib.sha256(self.text.encode("utf-8")).hexdigest()
        if self.kind == CLIPBOARD_CLEAR:
            self.text = ""
            self.text_sha256 = ""

    def to_payload(self) -> dict:
        return {
            "msg_id": self.msg_id,
            "seq": self.seq,
            "text": self.text,
            "text_sha256": self.text_sha256,
        }

    @classmethod
    def from_payload(cls, kind: str, payload: dict) -> "ClipboardMessage":
        return cls(
            kind=kind,
            text=str(payload.get("text") or ""),
            msg_id=str(payload.get("msg_id") or uuid.uuid4().hex),
            seq=int(payload.get("seq") or 0),
            text_sha256=str(payload.get("text_sha256") or ""),
        )

    def verify(self) -> bool:
        """True if the payload hash matches the text (clear is always valid)."""
        if self.kind == CLIPBOARD_CLEAR:
            return True
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest() == self.text_sha256


class ClipboardSync:
    """One end of clipboard sync. Wraps a :class:`SecureChannel`.

    ``send_*`` builds a message and pushes it over the channel;
    :meth:`handle_envelope` applies an incoming channel envelope and
    reports what happened (``"applied"``, ``"duplicate"``,
    ``"stale"`` or ``"rejected"``). The channel's own HMAC/replay
    checks run before this -- a tampered frame never reaches here.
    """

    def __init__(self, channel, device_name: str) -> None:
        self.channel = channel
        self.device_name = device_name
        self.current_text: str = ""
        self.history: list[ClipboardMessage] = []
        self._send_seq = 0
        self._recv_seq = 0
        self._seen_ids: set[str] = set()

    # -- sending ---------------------------------------------------------------

    def send_text(self, text: str) -> ClipboardMessage:
        """Share new clipboard text with the peer. Returns the message."""
        if not isinstance(text, str) or not text:
            raise ValueError("clipboard text must be a non-empty string")
        self._send_seq += 1
        message = ClipboardMessage(kind=CLIPBOARD_SET, text=text, seq=self._send_seq)
        self.channel.send_message(CLIPBOARD_SET, message.to_payload())
        return message

    def send_clear(self) -> ClipboardMessage:
        """Tell the peer the clipboard was emptied."""
        self._send_seq += 1
        message = ClipboardMessage(kind=CLIPBOARD_CLEAR, seq=self._send_seq)
        self.channel.send_message(CLIPBOARD_CLEAR, message.to_payload())
        return message

    # -- receiving ---------------------------------------------------------------

    def handle_envelope(self, envelope: dict) -> str:
        """Apply one incoming channel envelope. Returns the outcome."""
        kind = envelope.get("type")
        if kind not in (CLIPBOARD_SET, CLIPBOARD_CLEAR):
            return "rejected"
        try:
            message = ClipboardMessage.from_payload(kind, envelope.get("payload") or {})
        except (ValueError, TypeError):
            return "rejected"
        if message.msg_id in self._seen_ids:
            return "duplicate"
        if not message.verify():
            return "rejected"
        if message.seq <= self._recv_seq:
            return "stale"
        self._seen_ids.add(message.msg_id)
        if len(self._seen_ids) > MAX_SEEN_IDS:
            self._seen_ids = set(list(self._seen_ids)[-MAX_SEEN_IDS:])
        self._recv_seq = message.seq
        self.current_text = message.text
        self.history.append(message)
        self.history = self.history[-MAX_HISTORY:]
        return "applied"
