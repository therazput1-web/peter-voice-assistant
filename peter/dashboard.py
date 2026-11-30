"""Local web dashboard (v3.3.0) — Peter's status in a browser tab.

``python main.py --dashboard`` (or "web dashboard" by voice) starts a
tiny read-only web page on ``127.0.0.1`` only — nothing leaves the
device and there are no control buttons, just status: version,
language, today's reminders, expenses, upcoming deadlines, battery
and recent commands. It is plain Python ``http.server`` (stdlib only),
so it works on the laptop and on the phone (``--dashboard`` there
too). The server runs in a daemon thread; the caller keeps the
returned server object alive for as long as the page should be up.

Since v3.5.0 the same server also answers ``POST /command`` with a
``{"text": "..."}`` JSON body: the text is routed through Peter's
normal command handler (the same ``telegram_reply`` entry point the
Telegram bridge uses — ``say()`` captured, follow-up questions
short-circuited because there is no microphone over HTTP) and
Peter's reply comes back as ``{"reply": "..."}``. This is what the
Peter APK talks to. It stays localhost-only (127.0.0.1): only an app
on the same device can reach it.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import html
import http.server
import json
import logging
import os
import secrets
import socketserver
import threading
import time

from . import __version__
from .privacy import write_private_file

log = logging.getLogger(__name__)

DASHBOARD_PORT = 8765

# POST /command caps: a spoken command is short; anything bigger is a
# mistake (or abuse) and is rejected rather than routed to the handler.
MAX_COMMAND_LENGTH = 1000
MAX_COMMAND_BODY = 64 * 1024

#: Per-install dashboard token (v3.6.0, A8): a random secret the APK
#: must send as an ``X-Peter-Token`` header on POST /command. Without
#: it, any app on the device could drive Peter over localhost.
#: Local-only file, mode 0600, never in the repo.
DEFAULT_TOKEN_PATH = os.path.join(
    os.path.expanduser("~"), ".peter", "dashboard_token"
)
TOKEN_HEADER = "X-Peter-Token"
#: Rate limit: voice use is ~1 request per few seconds; anything
#: over 10 requests/second from one client is abuse, not a user.
RATE_LIMIT_PER_SECOND = 10
RATE_LIMIT_WINDOW_S = 1.0


def load_or_create_token(token_path: str | None = None) -> tuple[str, bool]:
    """The per-install dashboard token, creating it on first run.

    Returns (token, created). ``created`` is True only the first time
    — the caller prints the token once then, so Alex can paste it
    into the Peter app. The file is mode 0600. ``token_path`` is
    injectable for tests (and honours ``PETER_DASHBOARD_TOKEN_FILE``).
    """
    path = (
        token_path
        or os.environ.get("PETER_DASHBOARD_TOKEN_FILE", "")
        or DEFAULT_TOKEN_PATH
    )
    try:
        with open(path, encoding="utf-8") as f:
            token = f.read().strip()
        if token:
            return token, False
    except OSError:
        pass
    token = secrets.token_hex(32)
    if write_private_file(path, token + "\n"):
        return token, True
    # Could not persist (read-only home?) — still return the token so
    # this session works; the next start will make a new one.
    return token, True


def _token_matches(provided: str | None, expected: str | None) -> bool:
    """Constant-time token check; False when either side is missing."""
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.strip(), expected.strip())


def parse_command_body(body: bytes) -> str:
    """Parse a POST /command body. Returns the command text.

    Raises ValueError with a short message for a body that is not
    JSON, is not an object, has a missing/empty ``"text"`` field, or
    a ``"text"`` over :data:`MAX_COMMAND_LENGTH`.
    """
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("body is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("body must be a JSON object")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError('missing or empty "text"')
    text = text.strip()
    if len(text) > MAX_COMMAND_LENGTH:
        raise ValueError("text is too long")
    return text


def _esc(value) -> str:
    return html.escape(str(value if value is not None else "—"))


def render_dashboard(data: dict) -> str:
    """The dashboard page for ``data`` (see :func:`collect_dashboard`)."""
    reminders = data.get("reminders") or []
    expenses = data.get("expenses") or []
    deadlines = data.get("deadlines") or []
    history = data.get("history") or []
    rows = "".join(
        f"<tr><td>{_esc(e.get('date'))}</td><td>{_esc(e.get('note') or '—')}</td>"
        f"<td>₹{_esc(e.get('amount'))}</td></tr>"
        for e in expenses
    )
    deadline_rows = "".join(
        f"<tr><td>{_esc(d.get('subject'))}</td><td>{_esc(d.get('date'))}</td>"
        f"<td>{_esc(d.get('days_left'))} days</td></tr>"
        for d in deadlines
    )
    history_rows = "".join(
        f"<tr><td>{_esc(h.get('time'))}</td><td>{_esc(h.get('command'))}</td></tr>"
        for h in history
    )
    reminder_rows = "".join(
        f"<tr><td>{_esc(r.get('time'))}</td><td>{_esc(r.get('task'))}</td></tr>"
        for r in reminders
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Peter — dashboard</title>
<style>body{{font-family:sans-serif;max-width:720px;margin:2em auto;padding:0 1em}}
h1{{font-size:1.4em}} table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ccc;padding:4px 8px;text-align:left}}
p.muted{{color:#666}}</style></head>
<body>
<h1>Peter — personal dashboard</h1>
<p>Version {_esc(data.get('version'))} · Language {_esc(data.get('language'))} ·
Battery {_esc(data.get('battery'))} · {datetime.datetime.now().strftime('%d %b %Y, %I:%M %p')}</p>
<p class="muted">Read-only, served from this device only (127.0.0.1). Nothing is uploaded.</p>
<h2>Reminders today</h2>
<table><tr><th>Time</th><th>Task</th></tr>{reminder_rows or '<tr><td colspan="2">No reminders</td></tr>'}</table>
<h2>Expenses this month (₹{_esc(data.get('month_total'))})</h2>
<table><tr><th>Date</th><th>Note</th><th>Amount</th></tr>{rows or '<tr><td colspan="3">No expenses yet</td></tr>'}</table>
<h2>Upcoming deadlines</h2>
<table><tr><th>Subject</th><th>Date</th><th>Due in</th></tr>{deadline_rows or '<tr><td colspan="3">No deadlines</td></tr>'}</table>
<h2>Recent commands</h2>
<table><tr><th>Time</th><th>Command</th></tr>{history_rows or '<tr><td colspan="2">No history yet</td></tr>'}</table>
</body></html>"""


def collect_dashboard(getter) -> dict:
    """Collect dashboard data through ``getter(key)`` (injectable).

    ``getter`` is called with "reminders", "expenses", "deadlines",
    "history" and "battery" and returns a list / string for each.
    Keeps the HTTP handler testable without a real assistant.
    """
    return {
        "version": __version__,
        "language": getter("language"),
        "battery": getter("battery"),
        "reminders": getter("reminders") or [],
        "expenses": getter("expenses") or [],
        "deadlines": getter("deadlines") or [],
        "history": getter("history") or [],
        "month_total": getter("month_total"),
    }


def make_handler(getter, command_handler=None, token=None,
                   rate_limit_per_second: int = RATE_LIMIT_PER_SECOND):
    """An http.server handler class serving the dashboard page.

    ``command_handler`` (v3.5.0) is an optional ``text -> reply``
    callable — on the laptop this is ``Assistant.telegram_reply``,
    which runs the normal command handler with ``say()`` captured
    and follow-up questions short-circuited (no microphone over
    HTTP). When it is None, POST /command answers 503: the page
    stays read-only and the endpoint is simply not enabled.

    ``token`` (v3.6.0, A8): when given, POST /command requires the
    ``X-Peter-Token`` header to match it, else 401 — and never
    accepts an unauthenticated request once a token exists. GET /
    stays public (it is only a status page). Requests over
    ``rate_limit_per_second`` per second from one client get 429.
    When ``token`` is None (tests that build a bare server), POST
    /command stays open — the real Assistant always passes a token.
    """

    class DashboardHandler(http.server.BaseHTTPRequestHandler):
        _request_times: list[float] = []
        _rate_lock = threading.Lock()

        def do_GET(self):  # noqa: N802 - stdlib name
            if self.path not in ("/", "/index.html"):
                self.send_error(404, "Not found")
                return
            page = render_dashboard(collect_dashboard(getter)).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def _rate_limited(self) -> bool:
            # State lives on the CLASS (one per server): assigning to
            # self._request_times would create a fresh per-connection
            # list and the limiter would never fire (v3.6.0 A8 fix).
            now = time.monotonic()
            cls = type(self)
            with cls._rate_lock:
                cls._request_times = [
                    t for t in cls._request_times
                    if now - t < RATE_LIMIT_WINDOW_S
                ]
                if len(cls._request_times) >= rate_limit_per_second:
                    return True
                cls._request_times.append(now)
                return False

        def do_POST(self):  # noqa: N802 - stdlib name
            if self.path != "/command":
                self.send_error(404, "Not found")
                return
            if command_handler is None:
                self._send_json(503, {"error": "command endpoint is not enabled"})
                return
            if self._rate_limited():
                self._send_json(429, {"error": "too many requests"})
                return
            if token is not None:
                provided = self.headers.get(TOKEN_HEADER)
                if not _token_matches(provided, token):
                    # Log the attempt, never the token value.
                    log.warning(
                        "dashboard: rejected unauthenticated /command from %s",
                        self.client_address[0],
                    )
                    self._send_json(
                        401,
                        {"error": "unauthorised — X-Peter-Token header missing or wrong"},
                    )
                    return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length > MAX_COMMAND_BODY:
                self._send_json(413, {"error": "body is too large"})
                return
            try:
                text = parse_command_body(self.rfile.read(length))
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            try:
                reply = command_handler(text)
            except Exception:  # the handler already logs; do not leak it
                self._send_json(500, {"error": "command failed"})
                return
            self._send_json(200, {"reply": reply if reply is not None else ""})

        def _send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # keep the console quiet
            pass

    return DashboardHandler


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_dashboard(getter, port: int = 0, command_handler=None, token=None):
    """Start the dashboard server on 127.0.0.1. Returns (server, url).

    ``port=0`` picks a free port. The caller must keep the server
    alive (e.g. ``server.serve_forever()`` in a thread) for as long as
    the page should be up. ``command_handler`` enables POST /command
    (see :func:`make_handler`); without it the endpoint answers 503.
    ``token`` (v3.6.0) enables the X-Peter-Token check on /command.
    """
    server = _Server(
        ("127.0.0.1", port),
        make_handler(getter, command_handler, token=token),
    )
    actual_port = server.server_address[1]
    return server, f"http://127.0.0.1:{actual_port}/"


def serve_in_background(getter, port: int = 0, command_handler=None, token=None):
    """Start the dashboard in a daemon thread. Returns (server, url)."""
    server, url = start_dashboard(getter, port, command_handler, token=token)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, url
