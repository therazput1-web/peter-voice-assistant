"""Peter on Telegram (v3.4.0).

An optional Telegram interface (``--telegram`` flag / "telegram on")
so Alex can talk to Peter from anywhere, not just in Termux. It is a
small long-polling Bot API client — raw HTTPS with the standard
library, no heavy framework. Incoming text messages are routed to
Peter's command handler and Peter's answers are sent back as replies.

The bot token comes from the ``PETER_TELEGRAM_TOKEN`` environment
variable or a local-only ``telegram_token.txt`` (gitignored, never in
the repo, never logged). It must NOT be the token of his existing
@alex_bot — that bot is a different assistant (n8n + Gemini);
Peter on Telegram needs its own bot from BotFather. The README says
so plainly.

Voice notes are NOT supported yet: they need ffmpeg to decode and a
separate recognition pass, and Peter says so when one arrives instead
of pretending to have heard it. Text first.
"""

from __future__ import annotations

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
        except Exception:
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
        if not result or not result.get("ok"):
            return 0
        handled = 0
        for update in result.get("result") or []:
            self.offset = int(update.get("update_id", 0)) + 1
            message = update.get("message") or {}
            chat = message.get("chat") or {}
            chat_id = chat.get("id")
            if chat_id is None:
                continue
            if "voice" in message or "audio" in message:
                self.send_message(
                    chat_id,
                    "Voice notes abhi supported nahi hain — text likh ke bhejo.",
                )
                handled += 1
                continue
            text = (message.get("text") or "").strip()
            if not text:
                continue
            try:
                reply = self.handler(text)
            except Exception:
                log.exception("Telegram handler failed.")
                reply = None
            if reply:
                self.send_message(chat_id, reply)
            handled += 1
        return handled

    def run(self) -> None:
        """Poll until :meth:`stop` is called."""
        while not self._stop.is_set():
            self.poll_once()

    def stop(self) -> None:
        """Stop the polling loop."""
        self._stop.set()
