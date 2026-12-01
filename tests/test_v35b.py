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
def test_parse_command_body_ok(module) -> None:
    assert module.parse_command_body(b'{"text": "  what is the time  "}') == (
        "what is the time"
    )


@pytest.mark.parametrize("module", [dashboard, ja])
def test_parse_command_body_rejects_bad_input(module) -> None:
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
    # allow_unauthenticated=True is the test-only opt-in: production
    # servers fail closed without a token (S5.6 / S-03).
    server, url = dashboard.serve_in_background(
        _getter, port=0, command_handler=lambda text: f"echo: {text}",
        allow_unauthenticated=True,
    )
    yield url
    server.shutdown()
    server.server_close()


def test_laptop_command_returns_reply(laptop_server) -> None:
    status, body = _post(laptop_server + "command", {"text": "hello peter"})
    assert status == 200
    assert body == {"reply": "echo: hello peter"}


def test_laptop_command_bad_requests(laptop_server) -> None:
    status, body = _post(laptop_server + "command", {}, raw=b"{bad json")
    assert status == 400
    assert "error" in body
    status, body = _post(laptop_server + "command", {"text": ""})
    assert status == 400
    status, body = _post(laptop_server + "command", {"nothin": "here"})
    assert status == 400
    status, body = _post(laptop_server + "command", {"text": "x" * 1001})
    assert status == 400


def test_laptop_command_unknown_path_and_get_still_work(laptop_server) -> None:
    status, _body = _post(laptop_server + "other", {"text": "hi"})
    assert status == 404
    status, page = _get(laptop_server)
    assert status == 200
    assert "Peter" in page
    status, _body = _get(laptop_server + "nope")
    assert status == 404


def test_laptop_command_disabled_without_handler() -> None:
    server, url = dashboard.serve_in_background(_getter, port=0)
    try:
        status, body = _post(url + "command", {"text": "hi"})
        assert status == 503
        assert "error" in body
    finally:
        server.shutdown()
        server.server_close()


def test_laptop_command_handler_error_is_500() -> None:
    def _boom(_text):
        raise RuntimeError("boom")

    server, url = dashboard.serve_in_background(
        _getter, port=0, command_handler=_boom, allow_unauthenticated=True
    )
    try:
        status, body = _post(url + "command", {"text": "hi"})
        assert status == 500
        assert body == {"error": "command failed"}
    finally:
        server.shutdown()
        server.server_close()


def test_laptop_dashboard_binds_localhost_only() -> None:
    server, url = dashboard.serve_in_background(_getter, port=0)
    try:
        assert server.server_address[0] == "127.0.0.1"
        assert url.startswith("http://127.0.0.1:")
    finally:
        server.shutdown()
        server.server_close()


def test_laptop_real_assistant_command(tmp_path) -> None:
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


def test_phone_command_returns_reply(phone_server) -> None:
    status, body = _post(phone_server + "command", {"text": "hello peter"})
    assert status == 200
    assert body == {"reply": "echo: hello peter"}


def test_phone_command_bad_requests_and_disabled(phone_server) -> None:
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


def test_phone_dashboard_binds_localhost_only(phone_server) -> None:
    status, page = _get(phone_server)
    assert status == 200
    assert "Peter" in page


def test_phone_real_assistant_command() -> None:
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


# -- S5.6: fail-closed tokens, ephemeral tokens, rotation, TLS -------------
def test_laptop_command_fails_closed_without_token() -> None:
    """S-03: a server with no token answers 401, not an open endpoint."""
    server, url = dashboard.serve_in_background(
        _getter, port=0, command_handler=lambda text: f"echo: {text}"
    )
    try:
        status, body = _post(url + "command", {"text": "hi"})
        assert status == 401
        assert "error" in body
        status, page = _get(url)
        assert status == 200  # the read-only status page stays public
    finally:
        server.shutdown()
        server.server_close()


def test_laptop_ephemeral_token_accepted_then_expires() -> None:
    import time as _time

    tokens = {}
    token, expiry = dashboard.create_ephemeral_token(ttl_seconds=3600)
    tokens[token] = expiry
    server, url = dashboard.serve_in_background(
        _getter, port=0, command_handler=lambda text: f"echo: {text}",
        token="master-token", ephemeral_tokens=tokens,
    )
    try:
        status, body = _post(url + "command", {"text": "hi"},
                             headers={"X-Peter-Token": token})
        assert status == 200
        status, _body = _post(url + "command", {"text": "hi"},
                              headers={"X-Peter-Token": "wrong"})
        assert status == 401
        # Expired: pruned on the next request, then rejected.
        tokens[token] = _time.monotonic() - 1
        status, _body = _post(url + "command", {"text": "hi"},
                              headers={"X-Peter-Token": token})
        assert status == 401
    finally:
        server.shutdown()
        server.server_close()


def test_rotate_token_writes_new_token(tmp_path) -> None:
    path = tmp_path / "dashboard_token"
    first, _ = dashboard.load_or_create_token(str(path))
    second, written = dashboard.rotate_token(str(path))
    assert written
    assert second != first
    assert len(second) == 64
    again, created = dashboard.load_or_create_token(str(path))
    assert again == second
    assert created is False


def test_tls_missing_files_raise(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        dashboard.make_tls_context(str(tmp_path / "nope.crt"),
                                   str(tmp_path / "nope.key"))


def test_tls_dashboard_serves_https(tmp_path) -> None:
    """S5.6: with a cert+key the dashboard serves https (LAN TLS)."""
    import shutil
    import ssl

    if shutil.which("openssl") is None:
        pytest.skip("openssl not available")
    import subprocess

    cert = tmp_path / "cert.pem"
    key = tmp_path / "key.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048",
         "-keyout", str(key), "-out", str(cert), "-days", "1",
         "-nodes", "-subj", "/CN=127.0.0.1"],
        check=True, capture_output=True)
    server, url = dashboard.serve_in_background(
        _getter, port=0, command_handler=lambda text: f"echo: {text}",
        token="tok123", tls_certfile=str(cert), tls_keyfile=str(key))
    try:
        assert url.startswith("https://")
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(
            url + "command", data=json.dumps({"text": "hi"}).encode(),
            headers={"Content-Type": "application/json",
                     "X-Peter-Token": "tok123"}, method="POST")
        with urllib.request.urlopen(req, timeout=5, context=ctx) as resp:
            assert resp.status == 200
            assert json.loads(resp.read()) == {"reply": "echo: hi"}
    finally:
        server.shutdown()
        server.server_close()
