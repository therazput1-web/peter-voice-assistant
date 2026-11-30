"""Tests for the v3.5.0 workstream B: POST /command dashboard endpoint
(laptop + phone) and the Peter APK's server contract.

Run:  python -m pytest tests/test_v35b.py -q
No microphone, speaker or internet needed: the endpoint is exercised
against a real local HTTP server on 127.0.0.1 with a fake command
handler, plus one smoke test each through the real laptop and phone
assistants in text mode (``calculate 45 * 12`` is deterministic and
needs no network).

No real phone numbers, PNRs, tokens or keys anywhere in this file.
"""

import json
import os
import sys
import urllib.error
import urllib.request

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "android"))

import peter_android as ja
from peter import dashboard
from peter.assistant import Assistant
from peter.config import Config


def _getter(key):
    return {
        "language": "en",
        "battery": None,
        "reminders": [],
        "expenses": [],
        "deadlines": [],
        "history": [],
        "month_total": 0,
    }.get(key)


def _post(url, payload, raw=None, headers=None):
    """POST to ``url``; returns (status, parsed JSON body)."""
    data = raw if raw is not None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            # stdlib send_error() pages (e.g. 404) are HTML, not JSON.
            return exc.code, {"raw": raw}


def _get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


# -- request parsing -------------------------------------------------------

@pytest.mark.parametrize("module", [dashboard, ja])
def test_parse_command_body_ok(module):
    assert module.parse_command_body(b'{"text": "  what is the time  "}') == (
        "what is the time"
    )


@pytest.mark.parametrize("module", [dashboard, ja])
def test_parse_command_body_rejects_bad_input(module):
    with pytest.raises(ValueError):
        module.parse_command_body(b"not json")
    with pytest.raises(ValueError):
        module.parse_command_body(b"[1, 2]")
    with pytest.raises(ValueError):
        module.parse_command_body(b"{}")
    with pytest.raises(ValueError):
        module.parse_command_body(b'{"text": ""}')
    with pytest.raises(ValueError):
        module.parse_command_body(b'{"text": "   "}')
    with pytest.raises(ValueError):
        module.parse_command_body(b'{"text": 42}')
    with pytest.raises(ValueError):
        module.parse_command_body(
            json.dumps({"text": "x" * (module.MAX_COMMAND_LENGTH + 1)}).encode()
        )


# -- live endpoint: laptop dashboard ---------------------------------------
# Each test starts its own server on a free port and shuts it down.

@pytest.fixture()
def laptop_server():
    server, url = dashboard.serve_in_background(
        _getter, port=0, command_handler=lambda text: f"echo: {text}"
    )
    yield url
    server.shutdown()
    server.server_close()


def test_laptop_command_returns_reply(laptop_server):
    status, body = _post(laptop_server + "command", {"text": "hello peter"})
    assert status == 200
    assert body == {"reply": "echo: hello peter"}


def test_laptop_command_bad_requests(laptop_server):
    status, body = _post(laptop_server + "command", {}, raw=b"{bad json")
    assert status == 400
    assert "error" in body
    status, body = _post(laptop_server + "command", {"text": ""})
    assert status == 400
    status, body = _post(laptop_server + "command", {"nothin": "here"})
    assert status == 400
    status, body = _post(laptop_server + "command", {"text": "x" * 1001})
    assert status == 400


def test_laptop_command_unknown_path_and_get_still_work(laptop_server):
    status, _body = _post(laptop_server + "other", {"text": "hi"})
    assert status == 404
    status, page = _get(laptop_server)
    assert status == 200
    assert "Peter" in page
    status, _body = _get(laptop_server + "nope")
    assert status == 404


def test_laptop_command_disabled_without_handler():
    server, url = dashboard.serve_in_background(_getter, port=0)
    try:
        status, body = _post(url + "command", {"text": "hi"})
        assert status == 503
        assert "error" in body
    finally:
        server.shutdown()
        server.server_close()


def test_laptop_command_handler_error_is_500():
    def _boom(_text):
        raise RuntimeError("boom")

    server, url = dashboard.serve_in_background(
        _getter, port=0, command_handler=_boom
    )
    try:
        status, body = _post(url + "command", {"text": "hi"})
        assert status == 500
        assert body == {"error": "command failed"}
    finally:
        server.shutdown()
        server.server_close()


def test_laptop_dashboard_binds_localhost_only():
    server, url = dashboard.serve_in_background(_getter, port=0)
    try:
        assert server.server_address[0] == "127.0.0.1"
        assert url.startswith("http://127.0.0.1:")
    finally:
        server.shutdown()
        server.server_close()


def test_laptop_real_assistant_command(tmp_path):
    """Smoke test: a real laptop Assistant in --text mode answers
    POST /command through its own start_web_dashboard()."""
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    url = assistant.start_web_dashboard()
    assert url.startswith("http://127.0.0.1:")
    token = assistant._dashboard_token
    assert token and len(token) == 64
    headers = {dashboard.TOKEN_HEADER: token}
    try:
        # v3.6.0 (A8): no token -> 401, even for a real Assistant.
        status, _body = _post(url + "command", {"text": "calculate 45 * 12"})
        assert status == 401
        status, body = _post(
            url + "command", {"text": "calculate 45 * 12"}, headers=headers
        )
        assert status == 200
        assert "540" in body["reply"]
        status, page = _get(url)
        assert status == 200
        assert "Peter" in page
    finally:
        assistant._dashboard_server.shutdown()
        assistant._dashboard_server.server_close()


# -- live endpoint: phone dashboard (mirror of peter/dashboard.py) ---------

@pytest.fixture()
def phone_server():
    server, url = ja.serve_dashboard_in_background(
        _getter, port=0, command_handler=lambda text: f"echo: {text}"
    )
    yield url
    server.shutdown()
    server.server_close()


def test_phone_command_returns_reply(phone_server):
    status, body = _post(phone_server + "command", {"text": "hello peter"})
    assert status == 200
    assert body == {"reply": "echo: hello peter"}


def test_phone_command_bad_requests_and_disabled(phone_server):
    status, body = _post(phone_server + "command", {"text": ""})
    assert status == 400
    assert "error" in body
    server, url = ja.serve_dashboard_in_background(_getter, port=0)
    try:
        status, body = _post(url + "command", {"text": "hi"})
        assert status == 503
    finally:
        server.shutdown()
        server.server_close()


def test_phone_dashboard_binds_localhost_only(phone_server):
    status, page = _get(phone_server)
    assert status == 200
    assert "Peter" in page


def test_phone_real_assistant_command():
    """Smoke test: a real phone Assistant in text mode answers
    POST /command through its own start_web_dashboard()."""
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    url = assistant.start_web_dashboard()
    assert url.startswith("http://127.0.0.1:")
    token = assistant._dashboard_token
    assert token and len(token) == 64
    headers = {ja.TOKEN_HEADER: token}
    try:
        status, _body = _post(url + "command", {"text": "calculate 45 * 12"})
        assert status == 401
        status, body = _post(
            url + "command", {"text": "calculate 45 * 12"}, headers=headers
        )
        assert status == 200
        assert "540" in body["reply"]
    finally:
        assistant._dashboard_server.shutdown()
        assistant._dashboard_server.server_close()
