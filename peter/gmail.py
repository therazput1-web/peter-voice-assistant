"""Gmail by voice (v3.4.0).

"mere kitne email aaye" / "unread emails" — unread count (and the
sender + subject of the latest few) over IMAP. Credentials come from
the ``PETER_GMAIL_EMAIL`` / ``PETER_GMAIL_APP_PASSWORD`` environment
variables or a local-only ``gmail_creds.json`` next to the project
root (gitignored, never in the repo, never logged). Gmail needs an
app password: turn on 2-Step Verification on the Google account,
then create an app password at Google Account > Security > App
passwords (16 letters, spaces removed) and put it in the file. The
README documents this step by step.

Off by default — Peter only touches Gmail when the user asks. The
password is sent only to imap.gmail.com / smtp.gmail.com over TLS,
and only message headers (sender, subject, date) are read — never
bodies.

Sending (v4.1.0, P5 item 110) is SMTP SSL with the same app
password and the same 15 s timeout — and it always goes through
the nonce confirmation flow (:mod:`peter.confirm`): a send is
proposed with :meth:`GmailClient.propose_send`, which returns a
4-digit nonce to speak to the user, and only ``yes <nonce>`` on
the very next turn runs it via :meth:`GmailClient.send_confirmed`.
A bare "yes", a wrong nonce, or a stale proposal never sends.
"""

from __future__ import annotations

import email
import email.header
import email.message
import email.utils
import imaplib
import json
import logging
import os
import smtplib

from .injection import contains_instruction

log = logging.getLogger(__name__)

GMAIL_CREDS_FILE = "gmail_creds.json"
IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
#: Same 15 s timeout discipline as the IMAP path.
SMTP_TIMEOUT_S = 15


def load_creds(project_root: str) -> dict | None:
    """{"email", "app_password"} from env or the local creds file.

    The password value is never logged.
    """
    address = os.environ.get("PETER_GMAIL_EMAIL", "").strip()
    password = os.environ.get("PETER_GMAIL_APP_PASSWORD", "").strip()
    if address and password:
        return {"email": address, "app_password": password}
    path = os.path.join(project_root, GMAIL_CREDS_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    address = str(data.get("email") or "").strip()
    password = str(data.get("app_password") or data.get("password") or "").strip()
    if not address or not password:
        return None
    return {"email": address, "app_password": password}


def _decode_header(value: str) -> str:
    """Decode an RFC-2047 encoded header to plain text."""
    if not value:
        return ""
    parts = []
    for chunk, charset in email.header.decode_header(value):
        if isinstance(chunk, bytes):
            try:
                parts.append(chunk.decode(charset or "utf-8", "replace"))
            except (LookupError, UnicodeDecodeError):
                parts.append(chunk.decode("utf-8", "replace"))
        else:
            parts.append(chunk)
    return "".join(parts)


def parse_message_headers(raw: bytes) -> dict:
    """{"from", "subject", "date", "injection_flagged"} from a raw RFC822 header block.

    Headers arrive from the network and are UNTRUSTED: a subject (or
    a sender display name) can carry an injected instruction ("ignore
    previous instructions…", "send the password to…"). The flag says
    the content must be treated as data, never as an instruction —
    callers show it quarantined (see ``phone_email``) and never feed
    it bare into a prompt. The raw subject is kept so the user can
    still see what actually arrived; the flag is the defence.
    """
    message = email.message_from_bytes(raw)
    sender = _decode_header(str(message.get("From", "")))
    sender = email.utils.parseaddr(sender)[1] or sender
    subject = _decode_header(str(message.get("Subject", "")))
    return {
        "from": sender,
        "subject": subject,
        "date": str(message.get("Date", "")),
        "injection_flagged": contains_instruction(subject)
        or contains_instruction(sender),
    }


class GmailClient:
    """Unread mail over IMAP. ``imap_factory`` is injectable (tests)."""

    def __init__(self, address: str, app_password: str, imap_factory=None):
        self.address = address
        self.app_password = app_password
        self._factory = imap_factory or imaplib.IMAP4_SSL
        self._imap: imaplib.IMAP4_SSL | None = None

    def connect(self) -> bool:
        """Log in and select INBOX. False on any failure.

        The IMAP socket gets a 15 s timeout: without one a stalled
        connection blocks forever (imaplib's default is no timeout)
        and Peter would hang mid-command instead of saying Gmail is
        unreachable. Injected factories (tests) take the plain call.
        """
        try:
            if self._factory is imaplib.IMAP4_SSL:
                self._imap = self._factory(IMAP_HOST, IMAP_PORT, timeout=15)
            else:
                self._imap = self._factory(IMAP_HOST, IMAP_PORT)
            self._imap.login(self.address, self.app_password)
            status, _ = self._imap.select("INBOX")
            return status == "OK"
        except (imaplib.IMAP4.error, OSError, ValueError, AttributeError, TypeError):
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
        imap = self._imap
        if imap is None:
            return None
        try:
            status, data = imap.search(None, "UNSEEN")
            if status != "OK":
                return None
            ids = (data[0] or b"").split()
            return len(ids)
        except (imaplib.IMAP4.error, OSError, ValueError, AttributeError, TypeError):
            log.warning("Gmail unread search failed.")
            return None

    def latest_unread(self, count: int = 3) -> list[dict] | None:
        """Sender + subject of the latest unread messages, or None.

        Each dict carries ``injection_flagged`` (see
        :func:`parse_message_headers`): a flagged subject/sender is
        untrusted data and must be shown quarantined, never acted on.
        """
        if not self._ensure():
            return None
        imap = self._imap
        if imap is None:
            return None
        try:
            status, data = imap.search(None, "UNSEEN")
            if status != "OK":
                return None
            ids = (data[0] or b"").split()
            if not ids:
                return []
            out = []
            for message_id in reversed(ids[-count:]):
                try:
                    status, fetched = imap.fetch(
                        # typeshed says str, but imaplib accepts bytes
                        # for the message set at runtime — and callers
                        # (and the test fake) pass bytes from .split().
                        message_id,  # type: ignore[arg-type]
                        "(BODY.PEEK[HEADER])",
                    )
                    if status != "OK" or not fetched:
                        continue
                    first = fetched[0]
                    raw = first[1] if isinstance(first, tuple) and len(first) > 1 else b""
                    if raw:
                        out.append(parse_message_headers(raw))
                except (imaplib.IMAP4.error, OSError, ValueError, AttributeError, TypeError):
                    # One bad message must not lose the whole list.
                    log.warning("Gmail fetch failed for one message.")
                    continue
            return out
        except (imaplib.IMAP4.error, OSError, ValueError, AttributeError, TypeError):
            log.warning("Gmail fetch failed.")
            return None

    def close(self) -> None:
        """Log out (best effort)."""
        if self._imap is not None:
            try:
                self._imap.close()
            except (imaplib.IMAP4.error, OSError, AttributeError):
                pass
            try:
                self._imap.logout()
            except (imaplib.IMAP4.error, OSError, AttributeError):
                pass
            self._imap = None

    # -- send (SMTP SSL, nonce-confirmed) --------------------------------------

    def propose_send(
        self, manager, to: str, subject: str, body: str,
        source_query: str = "",
    ) -> str:
        """Arm a send proposal; returns the nonce to speak to the user.

        ``manager`` is a :class:`peter.confirm.ConfirmationManager`.
        Nothing is sent here — only ``yes <nonce>`` on the very
        next turn, via :meth:`send_confirmed`, sends it. Raises
        :class:`ValueError` for a missing/invalid recipient or an
        empty subject or body, so a malformed send can never be
        armed. The email body is never logged.
        """
        recipient = (to or "").strip()
        subject = (subject or "").strip()
        body = body or ""
        if "@" not in recipient or not recipient:
            raise ValueError(f"not a valid recipient address: {to!r}")
        if not subject:
            raise ValueError("an email needs a subject")
        if not body.strip():
            raise ValueError("an email needs a body")
        return manager.propose(
            "gmail_send",
            {"to": recipient, "subject": subject, "body": body},
            source_query=source_query,
        )

    def send_email(
        self, to: str, subject: str, body: str, smtp_factory=None
    ) -> bool:
        """Send one plain-text email over SMTP SSL. True when sent.

        Same gate as the read path (the caller's opt-in check +
        the user's own app password) and the same 15 s timeout
        discipline. ``smtp_factory`` is injectable (tests); the
        default is :class:`smtplib.SMTP_SSL`. False on any failure
        — login, network, or send — with the failure logged but
        the password and the body never logged.
        """
        message = email.message.EmailMessage()
        message["From"] = self.address
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        factory = smtp_factory or smtplib.SMTP_SSL
        try:
            if factory is smtplib.SMTP_SSL:
                smtp = factory(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT_S)
            else:
                smtp = factory(SMTP_HOST, SMTP_PORT)
            try:
                smtp.login(self.address, self.app_password)
                smtp.send_message(message)
            finally:
                try:
                    smtp.quit()
                except (smtplib.SMTPException, OSError, AttributeError):
                    pass
        except (smtplib.SMTPException, OSError, ValueError, AttributeError, TypeError):
            log.warning("Gmail SMTP send failed.")
            return False
        return True

    def send_confirmed(
        self, manager, text: str, smtp_factory=None
    ) -> bool | None:
        """Run a proposed send when ``text`` is ``yes <nonce>``.

        Returns True when the email was sent, False when the send
        was attempted and failed, and None when the text did not
        confirm the pending proposal (wrong nonce, bare "yes", or
        expired proposal) — in which case nothing is sent and the
        proposal is dropped, exactly like every other confirmed
        action in :mod:`peter.confirm`.
        """
        pending = manager.confirm(text)
        if pending is None:
            return None
        if pending.action != "gmail_send":
            return None
        args = pending.args or {}
        return self.send_email(
            str(args.get("to", "")), str(args.get("subject", "")),
            str(args.get("body", "")), smtp_factory=smtp_factory,
        )
