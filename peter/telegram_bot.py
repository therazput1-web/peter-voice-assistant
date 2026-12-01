"""Peter on Telegram (v3.4.0).

An optional Telegram interface (``--telegram`` flag / "telegram on")
so the user can talk to Peter from anywhere, not just in Termux. It is a
small long-polling Bot API client — raw HTTPS with the standard
library, no heavy framework. Incoming text messages are routed to
Peter's command handler and Peter's answers are sent back as replies.

The bot token comes from the ``PETER_TELEGRAM_TOKEN`` environment
variable or a local-only ``telegram_token.txt`` (gitignored, never in
the repo, never logged). It must NOT be the token of his existing
another assistant's bot token — that bot is a different assistant;
Peter on Telegram needs its own bot from BotFather. The README says
so plainly.

Voice notes are NOT supported yet: they need ffmpeg to decode and a
separate recognition pass, and Peter says so when one arrives instead
of pretending to have heard it. Text first.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import threading
import urllib.request

log = logging.getLogger(__name__)

TELEGRAM_TOKEN_FILE = "telegram_token.txt"
API_BASE = "https://api.telegram.org/bot{token}/{method}"


def load_token(project_root: str) -> str | None:
    """Bot token from the environment or the local token file.

    The token value is never logged.
    """
    token = os.environ.get("PETER_TELEGRAM_TOKEN", "").strip()
    if token:
        return token
    path = os.path.join(project_root, TELEGRAM_TOKEN_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            token = f.read().strip()
    except OSError:
        return None
    return token or None


class TelegramBridge:
    """Long-polling Telegram bot that talks to Peter's command handler.

    ``handler`` is ``text -> reply | None`` (usually a wrapper around
    ``Assistant.handle`` that collects what Peter says). ``opener`` is
    an injectable ``urlopen`` (tests pass a fake). ``send`` is
    injectable too (tests capture outgoing messages without HTTP).
    """

    def __init__(self, token: str, handler, api_base: str = API_BASE,
                 opener=None, send=None):
        self.token = token
        self.handler = handler
        self.api_base = api_base
        self.opener = opener or urllib.request.urlopen
        self._send = send
        self.offset = 0
        self._stop = threading.Event()

    def _url(self, method: str) -> str:
        return self.api_base.format(token=self.token, method=method)

    def _post_json(self, method: str, payload: dict) -> dict | None:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._url(method),
            data=data,
            headers={"Content-Type": "application/json"},
        )
        try:
            with self.opener(req, timeout=35) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
            log.warning("Telegram request failed: %s", method)
            return None

    def send_message(self, chat_id: int, text: str) -> bool:
        """Send one text message. Returns False on failure."""
        if self._send is not None:
            return bool(self._send(chat_id, text))
        result = self._post_json(
            "sendMessage", {"chat_id": chat_id, "text": text}
        )
        return bool(result and result.get("ok"))

    def poll_once(self, timeout: int = 30) -> int:
        """Fetch updates once and answer them. Returns messages handled."""
        result = self._post_json(
            "getUpdates",
            {"offset": self.offset, "timeout": timeout,
             "allowed_updates": ["message"]},
        )
        if not isinstance(result, dict) or not result.get("ok"):
            return 0
        updates = result.get("result") or []
        if not isinstance(updates, list):
            return 0
        handled = 0
        for update in updates:
            # One malformed update must never kill the polling loop:
            # skip it and keep answering the rest.
            try:
                handled += self._handle_update(update)
            except (KeyError, IndexError, ValueError, TypeError, AttributeError, OSError, RuntimeError):
                log.exception("Telegram update failed; skipping it.")
        return handled

    def _handle_update(self, update) -> int:
        """Answer one update. Returns 1 when a message was handled."""
        if not isinstance(update, dict):
            return 0
        self.offset = int(update.get("update_id", 0)) + 1
        message = update.get("message") or {}
        if not isinstance(message, dict):
            return 0
        chat = message.get("chat") or {}
        chat_id = chat.get("id") if isinstance(chat, dict) else None
        if chat_id is None:
            return 0
        if "voice" in message or "audio" in message:
            self.send_message(
                chat_id,
                "Voice notes abhi supported nahi hain — text likh ke bhejo.",
            )
            return 1
        text = (message.get("text") or "").strip()
        if not text:
            return 0
        try:
            reply = self.handler(text)
        except Exception:  # noqa: BLE001 - DELIBERATE broad: the handler is an injected callable; ANY handler failure means "no reply", never a dropped update
            log.exception("Telegram handler failed.")
            reply = None
        if reply:
            self.send_message(chat_id, reply)
        return 1

    def run(self) -> None:
        """Poll until :meth:`stop` is called.

        A failed poll never kills the bridge: it waits briefly
        (interruptible by :meth:`stop`) and polls again, instead of
        spinning a tight loop that hammers Telegram while the
        network is down.
        """
        while not self._stop.is_set():
            try:
                handled = self.poll_once()
            except (OSError, RuntimeError, ValueError, AttributeError, TypeError, KeyError, IndexError):
                log.exception("Telegram poll failed; retrying.")
                handled = 0
            if handled == 0:
                self._stop.wait(2)

    def stop(self) -> None:
        """Stop the polling loop."""
        self._stop.set()
