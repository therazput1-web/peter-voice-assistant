"""Dashboard JSON backend tests (Phase 5, 3H.62 / 3H.64).

GET /status returns counts only and stays public (like GET /);
GET /memories returns record contents and needs the dashboard
token. The HTML page keeps working exactly as before.
"""

import json
import urllib.request

import pytest

from peter.dashboard import (
    memories_payload,
    start_dashboard,
    status_payload,
)

TOKEN = "test-token-123"


def _getter(key):
    data = {
        "language": "en",
        "battery": None,
        "reminders": [{"time": "07:00", "task": "wake up"}],
        "expenses": [{"date": "2026-12-01", "note": "chai", "amount": 120.0}],
        "deadlines": [],
        "history": [{"time": "10:00", "command": "what is the time"}],
        "privacy": {},
        "memories": [
            {"id": 1, "category": "preferences", "text": "Alex likes tea"},
            {"id": 2, "category": "general", "text": "Alex lives in Delhi"},
        ],
        "month_total": 120.0,
    }
    return data.get(key)


def test_status_payload_counts_only() -> None:
    payload = status_payload(_getter)
    assert payload == {
        "version": payload["version"],
        "memories": 2,
        "history": 1,
        "expenses": 1,
        "reminders": 1,
        "deadlines": 0,
        "month_total": 120.0,
    }
    assert "text" not in str(payload)


def test_status_payload_unknown_when_getter_fails() -> None:
    def _failing(key):
        raise RuntimeError("no store")

    payload = status_payload(_failing)
    assert payload["memories"] is None
    assert payload["history"] is None


def test_memories_payload_lists_records() -> None:
    payload = memories_payload(_getter)
    assert len(payload["memories"]) == 2
    assert payload["memories"][0] == {
        "id": 1, "category": "preferences", "text": "Alex likes tea"}


@pytest.fixture()
def server():
    handler_server, url = start_dashboard(
        _getter, port=0, token=TOKEN, allow_unauthenticated=False)
    import threading

    thread = threading.Thread(
        target=handler_server.serve_forever, daemon=True)
    thread.start()
    yield url
    handler_server.shutdown()
    handler_server.server_close()


def _get(url, path, token=None):
    request = urllib.request.Request(url.rstrip("/") + path)
    if token:
        request.add_header("X-Peter-Token", token)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_status_endpoint_is_public_and_json(server) -> None:
    status, body = _get(server, "/status")
    assert status == 200
    payload = json.loads(body)
    assert payload["memories"] == 2
    assert payload["history"] == 1


def test_memories_endpoint_needs_token(server) -> None:
    status, _ = _get(server, "/memories")
    assert status == 401
    status, body = _get(server, "/memories", token="wrong-token")
    assert status == 401
    status, body = _get(server, "/memories", token=TOKEN)
    assert status == 200
    assert len(json.loads(body)["memories"]) == 2


def test_html_dashboard_still_works(server) -> None:
    status, body = _get(server, "/")
    assert status == 200
    assert b"Alex likes tea" in body
    status, _ = _get(server, "/nope")
    assert status == 404
