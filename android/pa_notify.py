"""Moved verbatim from android/peter_android.py (Phase 7.1).

Extracted with extract.py (AST source segments); behaviour
unchanged. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations

import datetime
import html
import socketserver
from pa_utils import classes_today
from pa_core.local_stores import load_json_file, save_json_file



def battery_announcement_text(percent: int | None, time_str: str, lang: str = "en") -> str:
    """Hourly announcement line: time + battery level."""
    if lang == "hi":
        if percent is None:
            return f"अभी {time_str} बजे हैं।"
        return f"अभी {time_str} बजे हैं। आपकी बैटरी {percent} प्रतिशत है।"
    if percent is None:
        return f"It is {time_str}."
    return f"It is {time_str}. Your battery is at {percent} percent."


def seconds_until_alarm(hour: int, minute: int, now: datetime.datetime | None = None) -> int:
    """Seconds from ``now`` until the next occurrence of hour:minute."""
    now = now or datetime.datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=1)
    return int((target - now).total_seconds())


def _load_alarms(path: str) -> list:
    data = load_json_file(path)
    return data if isinstance(data, list) else []


def _save_alarms(path: str, alarms: list) -> bool:
    return save_json_file(path, alarms)


def add_daily_alarm(path: str, hour: int, minute: int, label: str = "") -> dict | None:
    """Add (or replace) a daily alarm at HH:MM. Returns the entry."""
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    alarms = _load_alarms(path)
    time_label = f"{hour:02d}:{minute:02d}"
    alarms = [a for a in alarms if a.get("time") != time_label]
    entry = {"time": time_label, "label": (label or "").strip(), "last_fired": ""}
    alarms.append(entry)
    alarms.sort(key=lambda a: a.get("time", ""))
    return entry if _save_alarms(path, alarms) else None


def cancel_alarm(path: str, hour: int, minute: int) -> bool:
    """Cancel the daily alarm at HH:MM. False when there was none."""
    time_label = f"{hour:02d}:{minute:02d}"
    alarms = _load_alarms(path)
    kept = [a for a in alarms if a.get("time") != time_label]
    if len(kept) == len(alarms):
        return False
    return _save_alarms(path, kept)


def list_alarms(path: str) -> list[dict]:
    """All daily alarms, sorted by time."""
    alarms = _load_alarms(path)
    return sorted(alarms, key=lambda a: a.get("time", ""))


def due_alarms(alarms: list, now: datetime.datetime | None = None) -> list[dict]:
    """Alarms whose HH:MM is now and that have not fired today."""
    now = now or datetime.datetime.now()
    today = now.strftime("%Y-%m-%d")
    current = now.strftime("%H:%M")
    due = []
    for alarm in alarms:
        if not isinstance(alarm, dict):
            continue
        if alarm.get("time") != current:
            continue
        if alarm.get("last_fired") == today:
            continue
        due.append(alarm)
    return due


def next_alarm_time(hour: int, minute: int,
                    now: datetime.datetime | None = None) -> datetime.datetime:
    """Next occurrence of HH:MM (today, or tomorrow when it passed)."""
    now = now or datetime.datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=1)
    return target


def due_nudges(now: datetime.datetime, timetable: dict, deadlines: list,
               exam: dict | None = None) -> list[dict]:
    """Nudges due at ``now``.

    ``deadlines`` is a list of {"subject", "date"} (ISO strings).
    ``exam`` is {"subject", "date", "days_left"} or None.
    """
    nudges = []
    today = now.date()
    if exam and exam.get("days_left") == 1:
        nudges.append(
            {
                "id": f"exam-tomorrow-{exam.get('date')}",
                "key": "nudge_exam_tomorrow",
                "subject": exam.get("subject", "exam"),
            }
        )
    if exam and exam.get("days_left") == 0:
        nudges.append(
            {
                "id": f"exam-today-{exam.get('date')}",
                "key": "nudge_exam_today",
                "subject": exam.get("subject", "exam"),
            }
        )
    for entry in classes_today(timetable):
        try:
            hour, minute = (int(p) for p in str(entry.get("time", "")).split(":"))
            start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        except (ValueError, TypeError):
            continue
        delta = (start - now).total_seconds()
        if 0 < delta <= 30 * 60:
            nudges.append(
                {
                    "id": f"class-{today.isoformat()}-{entry.get('time')}",
                    "key": "nudge_class_soon",
                    "subject": entry.get("subject", ""),
                    "minutes": int(delta // 60) or 1,
                }
            )
            break
    for item in deadlines:
        try:
            due = datetime.date.fromisoformat(str(item.get("date", "")))
        except ValueError:
            continue
        days = (due - today).days
        subject = str(item.get("subject", ""))
        if days == 0:
            nudges.append(
                {
                    "id": f"deadline-today-{due.isoformat()}-{subject}",
                    "key": "nudge_deadline_today",
                    "subject": subject,
                }
            )
        elif days == 2:
            nudges.append(
                {
                    "id": f"deadline-2d-{due.isoformat()}-{subject}",
                    "key": "nudge_deadline_soon",
                    "subject": subject,
                    "days": 2,
                }
            )
    return nudges


def _dashboard_esc(value) -> str:
    return html.escape(str(value if value is not None else "—"))


def render_dashboard(data: dict) -> str:
    """The dashboard page for ``data`` (see :func:`collect_dashboard`)."""
    reminders = data.get("reminders") or []
    expenses = data.get("expenses") or []
    deadlines = data.get("deadlines") or []
    history = data.get("history") or []
    rows = "".join(
        f"<tr><td>{_dashboard_esc(e.get('date'))}</td><td>{_dashboard_esc(e.get('note') or '—')}</td>"
        f"<td>₹{_dashboard_esc(e.get('amount'))}</td></tr>"
        for e in expenses
    )
    deadline_rows = "".join(
        f"<tr><td>{_dashboard_esc(d.get('subject'))}</td><td>{_dashboard_esc(d.get('date'))}</td>"
        f"<td>{_dashboard_esc(d.get('days_left'))} days</td></tr>"
        for d in deadlines
    )
    history_rows = "".join(
        f"<tr><td>{_dashboard_esc(h.get('time'))}</td><td>{_dashboard_esc(h.get('command'))}</td></tr>"
        for h in history
    )
    reminder_rows = "".join(
        f"<tr><td>{_dashboard_esc(r.get('time'))}</td><td>{_dashboard_esc(r.get('task'))}</td></tr>"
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
<p>Version {_dashboard_esc(data.get('version'))} · Language {_dashboard_esc(data.get('language'))} ·
Battery {_dashboard_esc(data.get('battery'))} · {datetime.datetime.now().strftime('%d %b %Y, %I:%M %p')}</p>
<p class="muted">Read-only, served from this device only (127.0.0.1). Nothing is uploaded.</p>
<h2>Reminders today</h2>
<table><tr><th>Time</th><th>Task</th></tr>{reminder_rows or '<tr><td colspan="2">No reminders</td></tr>'}</table>
<h2>Expenses this month (₹{_dashboard_esc(data.get('month_total'))})</h2>
<table><tr><th>Date</th><th>Note</th><th>Amount</th></tr>{rows or '<tr><td colspan="3">No expenses yet</td></tr>'}</table>
<h2>Upcoming deadlines</h2>
<table><tr><th>Subject</th><th>Date</th><th>Due in</th></tr>{deadline_rows or '<tr><td colspan="3">No deadlines</td></tr>'}</table>
<h2>Recent commands</h2>
<table><tr><th>Time</th><th>Command</th></tr>{history_rows or '<tr><td colspan="2">No history yet</td></tr>'}</table>
</body></html>"""


class _DashboardServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def _nudges_toggle(ctx, query):
    """Switch proactive nudges on/off (v3.4.0)."""
    if "off" in query or "stop" in query:
        ctx.nudges_enabled = False
        ctx.say(ctx._msg("nudges_off"))
    else:
        ctx.nudges_enabled = True
        ctx.say(ctx._msg("nudges_on"))


def _battery_saver_command(ctx, query):
    """Battery saver on/off/status (v3.4.0). Called from battery()."""
    setter = getattr(ctx, "set_battery_saver", None)
    if "off" in query:
        if callable(setter):
            setter(False)
        else:
            ctx.battery_saver = False
        ctx.say(ctx._msg("battery_saver_off"))
    elif "on" in query:
        if callable(setter):
            setter(True)
        else:
            ctx.battery_saver = True
        ctx.say(ctx._msg("battery_saver_on"))
    else:
        state = getattr(ctx, "battery_saver", False)
        ctx.say(ctx._msg("battery_saver_status", state="on" if state else "off"))
import http.server
import json
import logging
import threading
import time
from pa_config import __version__, MAX_COMMAND_BODY, RATE_LIMIT_PER_SECOND, RATE_LIMIT_WINDOW_S, TOKEN_HEADER
from pa_parsers import parse_command_body
from pa_utils import _token_matches
log = logging.getLogger("peter_android")



def collect_dashboard(getter) -> dict:
    """Collect dashboard data through ``getter(key)`` (injectable).

    ``getter`` is called with "reminders", "expenses", "deadlines",
    "history", "battery", "language" and "month_total".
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


def make_dashboard_handler(getter, command_handler=None, token=None,
                           rate_limit_per_second: int = RATE_LIMIT_PER_SECOND):
    """An http.server handler class serving the dashboard page.

    ``command_handler`` (v3.5.0) is an optional ``text -> reply``
    callable — on the phone this is ``AndroidAssistant.telegram_reply``,
    which runs the normal command handler with ``say()`` captured
    and follow-up questions short-circuited (no microphone over
    HTTP). When it is None, POST /command answers 503: the page
    stays read-only and the endpoint is simply not enabled.

    ``token`` (v3.6.0, A8): when given, POST /command requires the
    ``X-Peter-Token`` header to match it, else 401 — and never
    accepts an unauthenticated request once a token exists. GET /
    stays public (it is only a status page). Requests over
    ``rate_limit_per_second`` per second from one client get 429.
    Mirrors ``peter/dashboard.py`` on the laptop.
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
            except Exception:  # noqa: BLE001 - command handler is injected; any failure is a 500 without leaking it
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


def start_dashboard(getter, port: int = 0, command_handler=None, token=None):
    """Start the dashboard server on 127.0.0.1. Returns (server, url).

    ``port=0`` picks a free port. The caller must keep the server
    alive (e.g. ``server.serve_forever()`` in a thread) for as long as
    the page should be up. ``command_handler`` enables POST /command
    (see :func:`make_dashboard_handler`); without it the endpoint
    answers 503. ``token`` (v3.6.0) enables the X-Peter-Token check.
    """
    server = _DashboardServer(
        ("127.0.0.1", port),
        make_dashboard_handler(getter, command_handler, token=token),
    )
    actual_port = server.server_address[1]
    return server, f"http://127.0.0.1:{actual_port}/"


def serve_dashboard_in_background(getter, port: int = 0, command_handler=None,
                                  token=None):
    """Start the dashboard in a daemon thread. Returns (server, url)."""
    server, url = start_dashboard(getter, port, command_handler, token=token)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, url
