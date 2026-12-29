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
    — the caller prints the token once then, so the user can paste it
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


def rotate_token(token_path: str | None = None) -> tuple[str, bool]:
    """Replace the dashboard token with a fresh random one (S5.6).

    Returns (new_token, written). The old token stops working
    immediately. The caller prints the new token once — it is never
    logged.
    """
    path = (
        token_path
        or os.environ.get("PETER_DASHBOARD_TOKEN_FILE", "")
        or DEFAULT_TOKEN_PATH
    )
    token = secrets.token_hex(32)
    return token, write_private_file(path, token + "\n")


def create_ephemeral_token(ttl_seconds: int = 3600) -> tuple[str, float]:
    """A short-lived dashboard token (S5.6).

    Returns (token, expires_at_monotonic). The caller keeps the token
    in the ``ephemeral_tokens`` dict passed to :func:`make_handler`;
    expired entries are ignored (and pruned on each request).
    """
    return secrets.token_hex(16), time.monotonic() + ttl_seconds


def _ephemeral_valid(tokens: dict | None, provided: str | None) -> bool:
    if not tokens or not provided:
        return False
    now = time.monotonic()
    expired = [key for key, expiry in tokens.items() if expiry <= now]
    for key in expired:
        del tokens[key]
    expiry = tokens.get(provided.strip())
    return expiry is not None and expiry > now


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
    memories = data.get("memories") or []
    memory_rows = "".join(
        f"<tr><td>{_esc(m.get('id'))}</td><td>{_esc(m.get('category'))}</td>"
        f"<td>{_esc(m.get('text'))}</td></tr>"
        for m in memories
    )
    privacy = data.get("privacy") or {}
    privacy_files = privacy.get("files") or {}
    privacy_db = (privacy.get("database") or {}).get("tables") or {}
    privacy_rows = "".join(
        f"<tr><td>{_esc(name)}</td><td>{_esc(count)} records</td></tr>"
        for name, count in sorted(privacy_files.items())
    )
    privacy_db_rows = "".join(
        f"<tr><td>peter.db · {_esc(name)}</td><td>{_esc(count)} records</td></tr>"
        for name, count in sorted(privacy_db.items())
    )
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
    health = data.get("health") or {}
    live = health.get("live") or {}
    health_rows = ""
    if live:
        batt = (live.get("battery") or {}).get("percent")
        mem = (live.get("memory") or {}).get("available_bytes")
        stor = (live.get("storage") or {}).get("free_bytes")
        integ = health.get("store_integrity") or {}
        health_rows = (
            f"<tr><td>Battery</td><td>{_esc(batt if batt is not None else 'unavailable')}"
            f"{'%' if batt is not None else ''}</td></tr>"
            f"<tr><td>CPU</td><td>{_esc(live.get('cpu_percent'))}%</td></tr>"
            f"<tr><td>RAM available</td><td>{_esc(round(mem / 1024 ** 3, 2)) if mem else 'unavailable'} GB</td></tr>"
            f"<tr><td>Disk free</td><td>{_esc(round(stor / 1024 ** 3, 2)) if stor else 'unavailable'} GB</td></tr>"
            f"<tr><td>Store integrity</td><td>{_esc('ok' if integ.get('ok') else ('not checked' if not integ else 'FAILED'))}</td></tr>"
        )
    no_health_row = '<tr><td colspan="2">No live health data</td></tr>'
    health_section = (
        f"<h2>System health</h2><table><tr><th>Metric</th><th>Value</th></tr>"
        f"{health_rows or no_health_row}</table>"
        f"<p class=\"muted\">Live panel: <a href=\"/health\">/health</a> (token needed). "
        f"History samples: {_esc(len(health.get('history') or []))}; "
        f"alerts: {_esc(len(health.get('alerts') or []))}.</p>"
    ) if live else ""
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
<p class="muted">Read-only, served from this device only (127.0.0.1 by default;
<code>--dashboard-host 0.0.0.0</code> binds it to the LAN instead — see
<code>docs/docker.md</code>). Nothing is uploaded.</p>
<p><a href="/analytics">Analytics</a> · <a href="/activity">Activity</a> ·
<a href="/diagnostics">Diagnostics</a> · <a href="/workflows">Workflows</a> ·
<a href="/beta">Beta</a>
(token needed for the JSON pages)</p>
<h2>Reminders today</h2>
<table><tr><th>Time</th><th>Task</th></tr>{reminder_rows or '<tr><td colspan="2">No reminders</td></tr>'}</table>
<h2>Expenses this month (₹{_esc(data.get('month_total'))})</h2>
<table><tr><th>Date</th><th>Note</th><th>Amount</th></tr>{rows or '<tr><td colspan="3">No expenses yet</td></tr>'}</table>
<h2>Upcoming deadlines</h2>
<table><tr><th>Subject</th><th>Date</th><th>Due in</th></tr>{deadline_rows or '<tr><td colspan="3">No deadlines</td></tr>'}</table>
<h2>Memories (newest first)</h2>
<table><tr><th>#</th><th>Category</th><th>Memory</th></tr>{memory_rows or '<tr><td colspan="3">Nothing stored yet</td></tr>'}</table>
<p class="muted">Manage them with: <code>python main.py memory list | export | import | delete &lt;id&gt; | edit &lt;id&gt; &lt;new text&gt;</code></p>
<h2>Privacy — what Peter keeps (all on this device)</h2>
<table><tr><th>Store</th><th>Records</th></tr>{privacy_rows}{privacy_db_rows or '<tr><td colspan="2">Nothing stored yet</td></tr>'}</table>
<p class="muted">Say "delete everything you know about me" to wipe it (asks twice).</p>
{health_section}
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
        "privacy": getter("privacy") or {},
        "memories": getter("memories") or [],
        "month_total": getter("month_total"),
        "health": getter("health") or {},
    }


def status_payload(getter) -> dict:
    """Counts only, for ``GET /status`` (Phase 5, 3H.64).

    This is what the redesigned Android dashboard parses: no
    record contents, only how many records each store holds, so
    the endpoint stays public like ``GET /`` (the HTML page
    already shows the same counts). A count that cannot be read
    is None ("not available yet"), never a guessed number.
    """
    def _count(key: str) -> int | None:
        try:
            value = getter(key)
        except Exception:  # noqa: BLE001 - DELIBERATE broad: the getter is an injected callable; ANY failed read is unknown
            return None
        if isinstance(value, list):
            return len(value)
        if isinstance(value, dict):
            return len(value)
        return None

    try:
        month_total = getter("month_total")
    except Exception:  # noqa: BLE001 - DELIBERATE broad: the getter is an injected callable; ANY failed read is unknown
        month_total = None

    return {
        "version": __version__,
        "memories": _count("memories"),
        "history": _count("history"),
        "expenses": _count("expenses"),
        "reminders": _count("reminders"),
        "deadlines": _count("deadlines"),
        "month_total": month_total,
    }


def memories_payload(getter) -> dict:
    """Memory records for ``GET /memories`` (Phase 5, 3H.62).

    Same records the HTML dashboard already renders — id,
    category, text — as JSON for the Android memory screen.
    Token-gated (unlike /status): contents, not counts.
    """
    memories = getter("memories") or []
    return {
        "memories": [
            {"id": m.get("id"), "category": m.get("category"),
             "text": m.get("text")}
            for m in memories
            if isinstance(m, dict)
        ],
    }


def activity_payload(limit: int = 20) -> dict:
    """Recent agent activity from the per-turn trace log (Phase 7, 3H.57).

    The newest ``limit`` turns: query, routed tool, confidence,
    grounding and latency. Token-gated — the queries are the user's
    own words. An empty log is an empty list, never an error.
    """
    from .analytics import load_trace_entries

    entries = load_trace_entries()[-limit:]
    turns = []
    for entry in reversed(entries):
        route = entry.get("route") or {}
        turns.append({
            "trace_id": entry.get("trace_id"),
            "ts": entry.get("ts"),
            "query": entry.get("query"),
            "tool": route.get("tool"),
            "confidence": route.get("confidence"),
            "grounding": entry.get("grounding"),
            "latency_ms": (entry.get("latency_ms") or {}).get("total"),
        })
    return {"turns": turns, "count": len(turns)}


def health_payload(getter=None, *, monitor=None,
                   device_name: str = "laptop") -> dict:
    """Live system-health panel (PETER 4.1, item 183).

    Live :func:`peter.pairing.health.collect_health` data + CPU
    (psutil when installed, else None — never invented) + the
    item-181 monitor history/alerts when a ``monitor`` is passed
    (or ``getter("health_history")`` / ``getter("health_alerts")``)
    + peter.db integrity, but ONLY when the caller supplies a
    database path via ``getter("db_path")`` — this function never
    creates a default store just to check it. Token-gated at
    ``GET /health`` like the other JSON endpoints.
    """
    from .pairing.health import collect_health

    live = collect_health(device_name).to_dict()
    cpu = None
    try:
        import psutil
    except ImportError:
        pass  # no psutil = no CPU reading
    else:
        try:
            cpu = float(psutil.cpu_percent(interval=None))
        except (OSError, RuntimeError, ValueError, TypeError, psutil.Error):
            cpu = None
    live["cpu_percent"] = cpu
    if monitor is not None:
        history = monitor.history()
        alerts = monitor.breaches()
    elif getter is not None:
        try:
            history = getter("health_history") or []
        except Exception:  # noqa: BLE001 - injected getter; a failed read is "no history"
            history = []
        try:
            alerts = getter("health_alerts") or []
        except Exception:  # noqa: BLE001 - see above
            alerts = []
    else:
        history, alerts = [], []
    integrity = None
    db_path = None
    if getter is not None:
        try:
            db_path = getter("db_path")
        except Exception:  # noqa: BLE001 - injected getter; a failed read is "no path"
            db_path = None
    if db_path:
        from .store import check_db_integrity

        integrity = check_db_integrity(str(db_path))
    return {"live": live, "cpu_percent": cpu, "history": history,
            "alerts": alerts, "store_integrity": integrity,
            "db_path": db_path}


def diagnostics_payload(getter) -> dict:
    """Settings + diagnostics panel (Phase 7, G14 / 3H.56).

    Version, platform, store counts (via ``GET /status``'s payload),
    trace turns, plugin state and dashboard bind address. Nothing
    here leaves the device; the endpoint is token-gated.
    """
    import platform
    import sys

    from .analytics import load_trace_entries

    plugins = getter("plugins")
    return {
        "version": __version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "status": status_payload(getter),
        "trace_turns": len(load_trace_entries()),
        "plugins": plugins if isinstance(plugins, list) else None,
    }


def beta_payload() -> dict:
    """Beta feedback summary + failure tracker (Phase 8, 1F.3 / 1F.4).

    Token-gated like ``GET /analytics``. Feedback rows are real
    submissions only — an empty store reports zero feedback, never
    invented rows. Failures are the recorded failures seeded by
    ``peter.beta.seed_failures``.
    """
    from .beta import failure_summary, feedback_summary, list_failures
    from .store import PeterStore

    store = PeterStore()
    try:
        return {
            "feedback": feedback_summary(store),
            "failures": failure_summary(store),
            "open_failures": list_failures(store, status="open"),
        }
    finally:
        store.close()


#: The workflow editor page (Phase 7, 3H.60): a plain HTML form that
#: lists saved workflows and runs one. The dashboard token is typed
#: into the password field — it is sent as a header, never in the URL.
WORKFLOWS_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Peter — workflows</title>
<style>body{font-family:sans-serif;max-width:720px;margin:2em auto;padding:0 1em}
td,th{border:1px solid #ccc;padding:4px 8px;text-align:left}
table{border-collapse:collapse;width:100%}
input,button{padding:6px;margin:4px 0}</style></head>
<body>
<h1>Peter — workflow builder</h1>
<p>Workflows are JSON files in <code>~/.peter/workflows/</code>: a name and
an ordered list of steps, each a tool call with fixed arguments. A workflow
with write steps only runs when you tick <b>confirmed</b>. A repeated run id
never re-executes — it returns the first run's result.</p>
<p>Dashboard token: <input type="password" id="token" size="40"
placeholder="paste the dashboard token"></p>
<p><button onclick="listWorkflows()">List workflows</button></p>
<table id="list"><tr><th>Name</th><th>Description</th><th>Steps</th><th></th></tr></table>
<p id="result"></p>
<script>
async function listWorkflows() {
  const r = await fetch('/workflows/list', {headers: {'X-Peter-Token': token.value}});
  const data = await r.json();
  const table = document.getElementById('list');
  table.innerHTML = '<tr><th>Name</th><th>Description</th><th>Steps</th><th></th></tr>';
  (data.workflows || []).forEach(w => {
    const row = table.insertRow();
    row.insertCell().textContent = w.name;
    row.insertCell().textContent = w.description || '';
    row.insertCell().textContent = w.steps;
    const cell = row.insertCell();
    const btn = document.createElement('button');
    btn.textContent = 'Run';
    btn.onclick = () => runWorkflow(w.name);
    cell.appendChild(btn);
  });
  if (!(data.workflows || []).length) {
    document.getElementById('result').textContent = 'No workflows saved yet.';
  }
}
async function runWorkflow(name) {
  const confirmed = confirm('Run workflow ' + name + '? Tick OK only if you accept its write steps.');
  const r = await fetch('/workflows/run', {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Peter-Token': token.value},
    body: JSON.stringify({name, confirmed})});
  const data = await r.json();
  document.getElementById('result').textContent = JSON.stringify(data);
}
</script>
</body></html>"""


def make_handler(getter, command_handler=None, token=None,
                   rate_limit_per_second: int = RATE_LIMIT_PER_SECOND,
                   allow_unauthenticated: bool = False,
                   ephemeral_tokens: dict | None = None,
                   memory_actions: dict | None = None,
                   workflow_runner=None, health_monitor=None,
                   pin_session=None, pin_unlock=None, store=None,
                   bind_host: str = "127.0.0.1"):
    """An http.server handler class serving the dashboard page.

    ``memory_actions`` (Phase 7, AD.7) is an optional
    ``{"delete": id -> bool, "edit": (id, text) -> bool}`` pair that
    powers ``POST /memories/delete`` and ``POST /memories/edit``;
    without it those endpoints answer 503. ``workflow_runner``
    (Phase 7, 3H.60) is an optional :class:`peter.workflows.WorkflowRunner`
    for ``POST /workflows/run``; without it that endpoint answers 503.
    ``GET /analytics`` (E7.12), ``GET /activity`` (3H.57) and
    ``GET /diagnostics`` (G14) are token-gated and need no wiring.

    ``command_handler`` (v3.5.0) is an optional ``text -> reply``
    callable — on the laptop this is ``Assistant.telegram_reply``,
    which runs the normal command handler with ``say()`` captured
    and follow-up questions short-circuited (no microphone over
    HTTP). When it is None, POST /command answers 503: the page
    stays read-only and the endpoint is simply not enabled.

    ``token`` (v3.6.0, A8): POST /command requires the
    ``X-Peter-Token`` header to match it, else 401 — and never
    accepts an unauthenticated request once a token exists. GET /
    stays public (it is only a status page). Requests over
    ``rate_limit_per_second`` per second from one client get 429.

    Fail-closed (Phase 1, S5.6 / S-03): when ``token`` is None, POST
    /command answers 401 unless ``allow_unauthenticated`` is True —
    that opt-in exists only for tests that build a bare server; the
    real Assistant always passes a token. ``ephemeral_tokens`` is a
    dict of short-lived tokens (see :func:`create_ephemeral_token`);
    a live ephemeral token is accepted like the master token.
    """

    class DashboardHandler(http.server.BaseHTTPRequestHandler):
        _request_times: list[float] = []
        _rate_lock = threading.Lock()

        def do_GET(self):  # noqa: N802 - stdlib name
            if self.path in ("/", "/index.html"):
                data = collect_dashboard(getter)
                # PETER 6.0 security fix: when bound to LAN (0.0.0.0),
                # never leak personal records on unauthenticated GET /.
                if bind_host == "0.0.0.0" and not self._has_valid_token():
                    for private_key in (
                        "memories", "expenses", "deadlines",
                        "reminders", "history",
                    ):
                        data[private_key] = []
                page = render_dashboard(data).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
                return
            if self.path == "/control-center":
                from .control_center import CONTROL_CENTER_HTML

                page = CONTROL_CENTER_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
                return
            if self.path == "/status":
                # Phase 5 (3H.64): counts only, public like GET /.
                self._send_json(200, status_payload(getter))
                return
            if self.path == "/memories":
                # Phase 5 (3H.62): record contents — token-gated.
                # GET / already renders the same records as HTML, so
                # this is no new exposure; the gate keeps the JSON
                # endpoint at the same bar as POST /command.
                provided = self.headers.get(TOKEN_HEADER)
                authorised = _token_matches(provided, token) or _ephemeral_valid(
                    ephemeral_tokens, provided
                )
                if token is None and not allow_unauthenticated:
                    self._send_json(401, {"error": (
                        "unauthorised — dashboard token is not configured")})
                    return
                if token is not None and not authorised:
                    self._send_json(401, {"error": (
                        "unauthorised — X-Peter-Token header missing or wrong")})
                    return
                self._send_json(200, memories_payload(getter))
                return
            if self.path == "/analytics":
                # Phase 7 (E7.12): latency + token analytics, token-gated.
                if not self._authorised():
                    return
                from .analytics import analytics

                self._send_json(200, analytics())
                return
            if self.path == "/activity":
                # Phase 7 (3H.57): recent turns from the trace log.
                if not self._authorised():
                    return
                self._send_json(200, activity_payload())
                return
            if self.path == "/diagnostics":
                # Phase 7 (G14): settings + diagnostics panel.
                if not self._authorised():
                    return
                self._send_json(200, diagnostics_payload(getter))
                return
            if self.path == "/health":
                # PETER 4.1 (P9, item 183): live system-health panel.
                if not self._authorised():
                    return
                self._send_json(200, health_payload(getter, monitor=health_monitor))
                return
            if self.path == "/workflows":
                # Phase 7 (3H.60): the workflow editor page (public
                # like GET / — running anything still needs the token).
                page = WORKFLOWS_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
                return
            if self.path == "/workflows/list":
                if not self._authorised():
                    return
                from .workflows import list_workflows

                self._send_json(200, {"workflows": list_workflows()})
                return
            if self.path == "/beta":
                # Phase 8 (1F.3 / 1F.4): beta feedback summary + the
                # public failure tracker, token-gated.
                if not self._authorised():
                    return
                self._send_json(200, beta_payload())
                return
            if self.path == "/security":
                if not self._authorised():
                    return
                from .control_center import security_payload

                self._send_json(
                    200,
                    security_payload(pin_session=pin_session, store=store),
                )
                return
            if self.path == "/devices":
                if not self._authorised():
                    return
                from .control_center import devices_payload

                self._send_json(200, devices_payload())
                return
            if self.path == "/ai":
                if not self._authorised():
                    return
                from .control_center import ai_payload

                self._send_json(200, ai_payload(getter))
                return
            if self.path == "/tools":
                if not self._authorised():
                    return
                from .control_center import tools_payload

                self._send_json(200, tools_payload())
                return
            self.send_error(404, "Not found")

        def _has_valid_token(self) -> bool:
            provided = self.headers.get(TOKEN_HEADER)
            if token is None:
                return bool(allow_unauthenticated)
            return _token_matches(provided, token) or _ephemeral_valid(
                ephemeral_tokens, provided
            )

        def _authorised(self) -> bool:
            """Token check for the token-gated GET routes.

            Sends the 401 itself and returns False when the caller is
            not authorised; True otherwise.
            """
            provided = self.headers.get(TOKEN_HEADER)
            authorised = _token_matches(provided, token) or _ephemeral_valid(
                ephemeral_tokens, provided
            )
            if token is None and not allow_unauthenticated:
                self._send_json(401, {"error": (
                    "unauthorised — dashboard token is not configured")})
                return False
            if token is not None and not authorised:
                self._send_json(401, {"error": (
                    "unauthorised — X-Peter-Token header missing or wrong")})
                return False
            return True

        def _handle_management_post(self) -> None:
            """Token-gated management POSTs (Phase 7, AD.7 / 3H.60).

            ``POST /memories/delete`` ``{"id": N}`` and
            ``POST /memories/edit`` ``{"id": N, "text": "..."}`` —
            the memory management dashboard's edit/delete half, which
            the Android screen deliberately does not do (voice/CLI
            only, by design in Phase 5); here it is the same store
            call, token-gated, over the local dashboard.
            ``POST /workflows/run`` ``{"name": ..., "run_id": ...,
            "confirmed": true}`` — write steps run only with
            ``confirmed`` true, exactly like the agent loop.
            """
            if not self._authorised():
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length > MAX_COMMAND_BODY:
                self._send_json(413, {"error": "body is too large"})
                return
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send_json(400, {"error": "body is not valid JSON"})
                return
            if not isinstance(data, dict):
                self._send_json(400, {"error": "body must be a JSON object"})
                return
            if self.path in ("/memories/delete", "/memories/edit"):
                if memory_actions is None:
                    self._send_json(503, {"error":
                        "memory management is not enabled on this server"})
                    return
                memory_id = data.get("id")
                if not isinstance(memory_id, int):
                    self._send_json(400, {"error": '"id" must be an integer'})
                    return
                if self.path == "/memories/delete":
                    ok = memory_actions["delete"](memory_id)
                    self._send_json(200, {"deleted": bool(ok), "id": memory_id})
                    return
                text = data.get("text")
                if not isinstance(text, str) or not text.strip():
                    self._send_json(400, {"error": '"text" must be a non-empty string'})
                    return
                ok = memory_actions["edit"](memory_id, text.strip())
                self._send_json(200, {"updated": bool(ok), "id": memory_id})
                return
            if self.path == "/beta/feedback":
                # Phase 8 (1F.3): one real feedback submission, stored
                # in peter.db. Token-gated like the other management
                # POSTs; empty text or a bad category is a 400.
                from .beta import CATEGORIES, submit_feedback
                from .store import PeterStore

                category = data.get("category") or "other"
                text = data.get("text")
                if category not in CATEGORIES:
                    self._send_json(400, {"error":
                        f"\"category\" must be one of {', '.join(CATEGORIES)}"})
                    return
                if not isinstance(text, str) or not text.strip():
                    self._send_json(400, {"error":
                        '"text" must be a non-empty string'})
                    return
                contact = data.get("contact") or ""
                if not isinstance(contact, str):
                    self._send_json(400, {"error":
                        '"contact" must be a string'})
                    return
                store = PeterStore()
                try:
                    row = submit_feedback(store, text.strip(),
                                          category=category,
                                          contact=contact.strip())
                finally:
                    store.close()
                self._send_json(200, {"submitted": row["id"],
                                      "status": row["status"]})
                return
            # POST /workflows/run
            if workflow_runner is None:
                self._send_json(503, {"error":
                    "workflow runner is not enabled on this server"})
                return
            name = data.get("name")
            if not isinstance(name, str) or not name:
                self._send_json(400, {"error": '"name" must be a non-empty string'})
                return
            run_id = data.get("run_id")
            if run_id is not None and not isinstance(run_id, str):
                self._send_json(400, {"error": '"run_id" must be a string'})
                return
            try:
                record = workflow_runner.run_named(
                    name, run_id=run_id,
                    confirmed=bool(data.get("confirmed", False)))
            except (FileNotFoundError, ValueError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, record)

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

        def _drain_small_body(self, limit: int = 65536) -> None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if 0 < length <= limit:
                self.rfile.read(length)

        def _handle_phone_agent_plan(self) -> None:
            """Token-gated POST /phone-agent/plan for Android overlay agent."""
            if self._rate_limited():
                self._drain_small_body()
                self._send_json(429, {"error": "too many requests"})
                return
            provided = self.headers.get(TOKEN_HEADER)
            authorised = _token_matches(provided, token) or _ephemeral_valid(
                ephemeral_tokens, provided
            )
            if token is None and not allow_unauthenticated:
                self._drain_small_body()
                self._send_json(
                    401,
                    {"error": "unauthorised — dashboard token is not configured"},
                )
                return
            if token is not None and not authorised:
                self._drain_small_body()
                self._send_json(
                    401,
                    {"error": "unauthorised — X-Peter-Token header missing or wrong"},
                )
                return

            from . import emergency as _emergency
            from .android.phone_agent import MAX_PLAN_BODY, plan_phone_step
            from .gemini import load_api_key
            from .security_engine import check_cloud_privacy

            if _emergency.is_engaged():
                self._drain_small_body()
                self._send_json(
                    403,
                    {"error": "emergency stop is engaged"},
                )
                return

            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length > MAX_PLAN_BODY:
                self._send_json(413, {"error": "body is too large"})
                return
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send_json(400, {"error": "body is not valid JSON"})
                return
            if not isinstance(data, dict):
                self._send_json(400, {"error": "body must be a JSON object"})
                return

            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            privacy = check_cloud_privacy(str(data.get("goal") or ""))
            api_key = load_api_key(project_root) if privacy.allowed else None
            plan = plan_phone_step(data, api_key=api_key)
            self._send_json(200, {"plan": plan})

        def _handle_control_center_post(self) -> None:
            """Token-gated PETER 6.0 security & device management POSTs."""
            if not self._authorised():
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length > MAX_COMMAND_BODY:
                self._send_json(413, {"error": "body is too large"})
                return
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send_json(400, {"error": "body is not valid JSON"})
                return
            if not isinstance(data, dict):
                self._send_json(400, {"error": "body must be a JSON object"})
                return
            if self.path == "/security/emergency":
                from . import audit as _audit
                from . import emergency as _emergency

                engaged = bool(data.get("engaged", True))
                reason = str(data.get("reason") or "dashboard")
                if engaged:
                    _emergency.engage(reason=reason)
                    if store is not None:
                        _audit.audit_event(
                            store, "emergency.stop", "dashboard", reason
                        )
                else:
                    _emergency.disengage()
                    if store is not None:
                        _audit.audit_event(
                            store, "emergency.resume", "dashboard", reason
                        )
                self._send_json(200, {"emergency_stop": _emergency.is_engaged()})
                return
            if self.path == "/security/pin/unlock":
                if not callable(pin_unlock):
                    self._send_json(503, {"error": "no PIN unlock handler configured"})
                    return
                pin = data.get("pin")
                if not isinstance(pin, str) or not pin:
                    self._send_json(400, {"error": '"pin" must be a non-empty string'})
                    return
                unlocked = bool(pin_unlock(pin))
                locked_out = bool(
                    getattr(pin_session, "is_locked_out", lambda: False)()
                )
                rem = round(
                    float(
                        getattr(
                            pin_session, "lockout_remaining_s", lambda: 0.0
                        )()
                    ),
                    1,
                )
                status_code = 200 if unlocked else (423 if locked_out else 403)
                self._send_json(
                    status_code,
                    {
                        "unlocked": unlocked,
                        "locked_out": locked_out,
                        "lockout_remaining_s": rem,
                    },
                )
                return
            if self.path == "/devices/revoke":
                from .android.link import default_store

                sid = data.get("session_id")
                if not isinstance(sid, str) or not sid.strip():
                    self._send_json(
                        400, {"error": '"session_id" must be a non-empty string'}
                    )
                    return
                try:
                    default_store().revoke(sid.strip())
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                self._send_json(200, {"revoked": True, "session_id": sid.strip()})
                return

        def do_POST(self):  # noqa: N802 - stdlib name
            if self.path in ("/memories/delete", "/memories/edit",
                             "/workflows/run", "/beta/feedback"):
                self._handle_management_post()
                return
            if self.path in (
                "/security/emergency",
                "/security/pin/unlock",
                "/devices/revoke",
            ):
                self._handle_control_center_post()
                return
            if self.path == "/phone-agent/plan":
                self._handle_phone_agent_plan()
                return
            if self.path != "/command":
                self.send_error(404, "Not found")
                return
            if command_handler is None:
                self._send_json(503, {"error": "command endpoint is not enabled"})
                return
            if self._rate_limited():
                self._send_json(429, {"error": "too many requests"})
                return
            provided = self.headers.get(TOKEN_HEADER)
            authorised = _token_matches(provided, token) or _ephemeral_valid(
                ephemeral_tokens, provided
            )
            if token is None and not allow_unauthenticated:
                # Fail closed (S-03): no token configured, no access.
                self._send_json(
                    401,
                    {"error": "unauthorised — dashboard token is not configured"},
                )
                return
            if token is not None and not authorised:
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
            except Exception:  # noqa: BLE001 - DELIBERATE broad: the command handler is injected; ANY handler failure is a 500 without leaking it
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


def make_tls_context(certfile: str, keyfile: str):
    """An ``ssl.SSLContext`` for optional LAN TLS (S5.6).

    Raises FileNotFoundError with a clear message when either file is
    missing. A self-signed certificate is fine for a LAN dashboard —
    the point is encryption on a shared network, not public trust.
    """
    import ssl

    if not os.path.isfile(certfile):
        raise FileNotFoundError(f"TLS certificate not found: {certfile}")
    if not os.path.isfile(keyfile):
        raise FileNotFoundError(f"TLS key not found: {keyfile}")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile, keyfile)
    return context


def start_dashboard(getter, port: int = 0, command_handler=None, token=None,
                    allow_unauthenticated: bool = False,
                    ephemeral_tokens: dict | None = None,
                    tls_certfile: str | None = None,
                    tls_keyfile: str | None = None,
                    host: str = "127.0.0.1",
                    memory_actions: dict | None = None,
                    workflow_runner=None, health_monitor=None,
                    pin_session=None, pin_unlock=None, store=None):
    """Start the dashboard server. Returns (server, url).

    ``host`` (Phase 7, Tier 4 gap fix) defaults to ``"127.0.0.1"``
    (localhost only). Pass ``"0.0.0.0"`` only deliberately — e.g.
    inside Docker, where the published port needs it — and only with
    the dashboard token set: every state-changing endpoint is
    token-gated, but ``GET /`` and ``GET /status`` are public status
    pages, so a LAN bind exposes them to the local network. ``port=0``
    picks a free port. The caller must keep the server alive (e.g.
    ``server.serve_forever()`` in a thread) for as long as the page
    should be up. ``command_handler`` enables POST /command (see
    :func:`make_handler`); without it the endpoint answers 503.
    ``token`` (v3.6.0) enables the X-Peter-Token check on /command;
    without a token the endpoint is fail-closed unless
    ``allow_unauthenticated`` is set (tests only).
    ``tls_certfile``/``tls_keyfile`` wrap the server in TLS for LAN
    use (the URL becomes https); without them it is plain HTTP on
    localhost only.
    """
    if host not in ("127.0.0.1", "0.0.0.0", "localhost"):  # nosec B104 -- 0.0.0.0 is a deliberate opt-in (phone LAN dashboard); default is localhost
        raise ValueError(
            f"dashboard host must be 127.0.0.1, localhost or 0.0.0.0, got {host!r}")
    server = _Server(
        (host, port),
        make_handler(getter, command_handler, token=token,
                     allow_unauthenticated=allow_unauthenticated,
                     ephemeral_tokens=ephemeral_tokens,
                     memory_actions=memory_actions,
                     workflow_runner=workflow_runner,
                     health_monitor=health_monitor,
                     pin_session=pin_session,
                     pin_unlock=pin_unlock,
                     store=store,
                     bind_host=host),
    )
    scheme = "http"
    if tls_certfile or tls_keyfile:
        if not tls_certfile or not tls_keyfile:
            raise ValueError(
                "TLS needs both tls_certfile and tls_keyfile")
        context = make_tls_context(tls_certfile, tls_keyfile)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        scheme = "https"
    actual_port = server.server_address[1]
    bind_display = "127.0.0.1" if host in ("127.0.0.1", "localhost") else host
    return server, f"{scheme}://{bind_display}:{actual_port}/"


def serve_in_background(getter, port: int = 0, command_handler=None, token=None,
                        allow_unauthenticated: bool = False,
                        ephemeral_tokens: dict | None = None,
                        tls_certfile: str | None = None,
                        tls_keyfile: str | None = None,
                        host: str = "127.0.0.1",
                        memory_actions: dict | None = None,
                        workflow_runner=None, health_monitor=None,
                        pin_session=None, pin_unlock=None, store=None):
    """Start the dashboard in a daemon thread. Returns (server, url)."""
    server, url = start_dashboard(
        getter, port, command_handler, token=token,
        allow_unauthenticated=allow_unauthenticated,
        ephemeral_tokens=ephemeral_tokens,
        tls_certfile=tls_certfile, tls_keyfile=tls_keyfile,
        host=host, memory_actions=memory_actions,
        workflow_runner=workflow_runner, health_monitor=health_monitor,
        pin_session=pin_session, pin_unlock=pin_unlock, store=store,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, url
