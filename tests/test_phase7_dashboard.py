"""Phase 7 dashboard tests (3H.56 / 3H.57 / 3H.63 / G14 / AD.7).

Token-gated analytics, activity and diagnostics endpoints; memory
edit/delete over the dashboard; the workflow editor page and run
endpoint; the bind-host option.
"""

import json
import threading
import urllib.request
import urllib.error

import pytest

from peter.dashboard import (
    activity_payload,
    diagnostics_payload,
    start_dashboard,
)

AUTH_VALUE = "dashboard-test-token-123"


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
        ],
        "month_total": 120.0,
        "plugins": ["hello-world"],
    }
    return data.get(key)


def _get(url, auth=True):
    request = urllib.request.Request(url)
    if auth:
        request.add_header("X-Peter-Token", AUTH_VALUE)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def _post(url, body, auth=True):
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), method="POST")
    request.add_header("Content-Type", "application/json")
    if auth:
        request.add_header("X-Peter-Token", AUTH_VALUE)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


@pytest.fixture()
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("PETER_TRACE_FILE", str(tmp_path / "traces.jsonl"))
    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path / "workflows"))
    monkeypatch.setenv("PETER_WORKFLOW_RUNS_FILE", str(tmp_path / "runs.json"))
    from peter.store import PeterStore

    store = PeterStore(str(tmp_path / "peter.db"))
    store.add_memory("Alex likes tea", category="preferences")
    from peter.workflows import WorkflowRunner

    handler_server, url = start_dashboard(
        _getter, port=0, token=AUTH_VALUE, allow_unauthenticated=False,
        memory_actions={
            "delete": lambda mid: store.delete_memory(mid),
            "edit": lambda mid, text: store.update_memory(mid, text),
        },
        workflow_runner=WorkflowRunner(store=store),
    )
    thread = threading.Thread(target=handler_server.serve_forever, daemon=True)
    thread.start()
    yield url, store
    handler_server.shutdown()


def test_analytics_requires_token(server) -> None:
    url, _ = server
    status, _ = _get(url + "analytics", auth=False)
    assert status == 401
    status, payload = _get(url + "analytics")
    assert status == 200
    assert payload["turns"] == 0
    assert payload["tokens"]["turns_recorded"] == 0


def test_activity_payload_from_trace_log(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_TRACE_FILE", str(tmp_path / "traces.jsonl"))
    trace = tmp_path / "traces.jsonl"
    trace.write_text(json.dumps({
        "trace_id": "abc123", "ts": "2026-12-01T10:00:00",
        "query": "what is the time",
        "route": {"tool": "time", "confidence": 0.95, "ambiguous": False},
        "grounding": "local",
        "latency_ms": {"total": 42.0, "route": 5.0, "llm": 0},
    }) + "\n", encoding="utf-8")
    payload = activity_payload()
    assert payload["count"] == 1
    assert payload["turns"][0]["tool"] == "time"
    assert payload["turns"][0]["query"] == "what is the time"


def test_activity_endpoint_requires_token(server) -> None:
    url, _ = server
    assert _get(url + "activity", auth=False)[0] == 401
    status, payload = _get(url + "activity")
    assert status == 200
    assert payload["count"] == 0


def test_diagnostics_payload_and_endpoint(server) -> None:
    payload = diagnostics_payload(_getter)
    assert payload["version"]
    assert payload["python"]
    assert payload["status"]["memories"] == 1
    assert payload["plugins"] == ["hello-world"]
    url, _ = server
    assert _get(url + "diagnostics", auth=False)[0] == 401
    status, body = _get(url + "diagnostics")
    assert status == 200
    assert body["trace_turns"] == 0


def test_memory_delete_and_edit_over_dashboard(server) -> None:
    url, store = server
    assert _post(url + "memories/delete", {"id": 1}, auth=False)[0] == 401
    status, body = _post(url + "memories/delete", {"id": 999})
    assert status == 200
    assert body["deleted"] is False
    status, body = _post(url + "memories/edit", {"id": 1, "text": "Alex likes coffee"})
    assert status == 200
    assert body["updated"] is True
    assert store.list_memories()[0]["text"] == "Alex likes coffee"
    status, body = _post(url + "memories/delete", {"id": 1})
    assert body["deleted"] is True
    assert store.list_memories() == []


def test_workflows_page_and_run_endpoint(server) -> None:
    from peter.workflows import save_workflow

    save_workflow({"name": "say-hello", "description": "Hi.",
                   "steps": [{"tool": "hello", "args": {}}]})
    url, _ = server
    # The editor page itself is public (like GET /); running needs the token.
    with urllib.request.urlopen(url + "workflows", timeout=5) as response:
        assert response.status == 200
        assert b"workflow builder" in response.read().lower()
    assert _post(url + "workflows/run", {"name": "say-hello"}, auth=False)[0] == 401
    status, body = _post(url + "workflows/run", {"name": "say-hello"})
    assert status == 200
    assert body["status"] == "done"
    status, body = _get(url + "workflows/list")
    assert status == 200
    assert [w["name"] for w in body["workflows"]] == ["say-hello"]


def test_dashboard_bind_host_option(tmp_path) -> None:
    # 0.0.0.0 binds (Docker case); an invalid host is refused outright.
    # Note: these servers never serve_forever, so close them with
    # server_close() — shutdown() would wait forever for a loop that
    # never started.
    server, url = start_dashboard(_getter, port=0, host="0.0.0.0")
    assert "0.0.0.0" in url
    server.server_close()
    with pytest.raises(ValueError):
        start_dashboard(_getter, port=0, host="evil.example.com")
    server2, url2 = start_dashboard(_getter, port=0, host="127.0.0.1")
    assert "127.0.0.1" in url2
    server2.server_close()
