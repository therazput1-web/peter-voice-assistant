"""Encrypted channel tests (stream H): TLS round-trip + tamper rejection.

Run: ``python -m pytest tests/test_pairing_channel.py -q``

Everything runs over ``127.0.0.1`` loopback with a self-signed cert
made by :func:`peter.pairing.channel.create_loopback_credentials`
(openssl CLI). If openssl is missing these tests skip -- they cannot
honestly run without a certificate, and stdlib ssl cannot make one.
"""

import shutil
import socket
import threading
from datetime import datetime, timezone

import pytest

from peter.pairing.channel import (
    ChannelAuthError,
    ChannelError,
    SecureChannel,
    _encode_frame,
    connect,
    create_client_context,
    create_loopback_credentials,
    create_server_context,
    serve_once,
    sign_envelope,
    verify_envelope,
)
from peter.pairing.pairing import PairingStore

pytestmark = pytest.mark.skipif(
    shutil.which("openssl") is None,
    reason="openssl CLI needed to mint a loopback cert (stdlib cannot)",
)

T0 = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)


def _free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@pytest.fixture()
def paired(tmp_path):
    """A PAIRED session in a temp store. Returns (store, session, key)."""
    store = PairingStore(str(tmp_path / "pairing.json"))
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    _, code = store.issue_code(session.session_id, now=T0)
    store.verify_code(session.session_id, code, now=T0)
    store.confirm(session.session_id, "laptop", now=T0)
    store.confirm(session.session_id, "phone", now=T0)
    key = store.session_key(session.session_id)
    assert store.authenticate(session.session_id, now=T0) is True
    return store, session, key


@pytest.fixture(scope="session")
def creds(tmp_path_factory):
    # One cert per test session: RSA keygen is slow on this VM.
    return create_loopback_credentials(str(tmp_path_factory.mktemp("certs")))


def _run_server(paired, creds, port, handler, resolve_key=None):
    store, _session, key = paired
    cert_path, key_path = creds
    ready = threading.Event()
    thread = threading.Thread(
        target=serve_once,
        kwargs={
            "host": "127.0.0.1",
            "port": port,
            "server_context": create_server_context(cert_path, key_path),
            "session_key": key,
            "device_name": "Alex-Laptop",
            "authenticate": store.authenticate,
            "handler": handler,
            "ready": ready,
            "resolve_key": resolve_key,
        },
        daemon=True,
    )
    thread.start()
    assert ready.wait(timeout=10)
    return thread


def _run_client(paired, creds, port):
    _store, session, key = paired
    cert_path, _key_path = creds
    return connect(
        "127.0.0.1",
        port,
        create_client_context(cert_path),
        key,
        "Alex-Phone",
        session.session_id,
    )


# --- envelope HMAC (no sockets) -------------------------------------------------

def test_hmac_sign_verify_round_trip() -> None:
    key = "ab" * 32
    envelope = {"v": 1, "type": "ping", "id": "x", "seq": 1, "payload": {"a": 1}}
    signed = sign_envelope(envelope, key)
    assert verify_envelope(signed, key) is True


def test_hmac_rejects_tampered_payload() -> None:
    key = "ab" * 32
    envelope = {"v": 1, "type": "ping", "id": "x", "seq": 1, "payload": {"a": 1}}
    signed = sign_envelope(envelope, key)
    signed["payload"] = {"a": 2}  # tampered after signing
    assert verify_envelope(signed, key) is False


def test_hmac_rejects_wrong_key() -> None:
    envelope = {"v": 1, "type": "ping", "id": "x", "seq": 1, "payload": {}}
    signed = sign_envelope(envelope, "ab" * 32)
    assert verify_envelope(signed, "cd" * 32) is False


# --- TLS round-trip --------------------------------------------------------------

def test_tls_round_trip_echo(paired, creds, tmp_path) -> None:
    port = _free_port()
    received = {}

    def handler(channel: SecureChannel):
        envelope = channel.recv_message()
        received.update(envelope.get("payload") or {})
        channel.send_message("echo-reply", {"text": envelope["payload"]["text"]})

    thread = _run_server(paired, creds, port, handler)
    client = _run_client(paired, creds, port)
    try:
        client.send_message("echo", {"text": "hello from Alex's phone"})
        reply = client.recv_message()
        assert reply["type"] == "echo-reply"
        assert reply["payload"]["text"] == "hello from Alex's phone"
    finally:
        client.close()
    thread.join(timeout=10)
    assert received["text"] == "hello from Alex's phone"


def test_server_resolves_key_by_session_id(paired, creds) -> None:
    """The server looks the HMAC key up per session, not from a fixed key."""
    store, session, _key = paired
    port = _free_port()
    seen = {}

    def handler(channel: SecureChannel):
        seen["ok"] = True
        channel.recv_message()

    # Deliberately pass a WRONG fixed key: handshake must still work
    # because resolve_key supplies the real one.
    cert_path, key_path = creds
    ready = threading.Event()
    thread = threading.Thread(
        target=serve_once,
        kwargs={
            "host": "127.0.0.1",
            "port": port,
            "server_context": create_server_context(cert_path, key_path),
            "session_key": "00" * 32,
            "device_name": "Alex-Laptop",
            "authenticate": store.authenticate,
            "handler": handler,
            "ready": ready,
            "resolve_key": store.session_key,
        },
        daemon=True,
    )
    thread.start()
    assert ready.wait(timeout=10)
    client = _run_client(paired, creds, port)
    try:
        client.send_message("ping", {})
    finally:
        client.close()
    thread.join(timeout=10)
    assert seen.get("ok") is True


def test_revoked_session_cannot_open_channel(paired, creds) -> None:
    store, session, _key = paired
    store.revoke(session.session_id, now=T0)
    assert store.authenticate(session.session_id, now=T0) is False
    port = _free_port()
    called = {}

    def handler(channel: SecureChannel):
        called["ran"] = True

    thread = _run_server(paired, creds, port, handler)
    with pytest.raises(ChannelAuthError):
        _run_client(paired, creds, port)
    thread.join(timeout=10)
    assert "ran" not in called  # the handler never ran


def test_unknown_session_cannot_open_channel(paired, creds, tmp_path) -> None:
    _store, _session, key = paired
    port = _free_port()

    def handler(channel: SecureChannel):
        raise AssertionError("handler must not run for an unknown session")

    thread = _run_server(paired, creds, port, handler)
    cert_path, _key_path = creds
    with pytest.raises(ChannelAuthError):
        connect(
            "127.0.0.1",
            port,
            create_client_context(cert_path),
            key,
            "Alex-Phone",
            "no-such-session",
        )
    thread.join(timeout=10)


def test_tampered_message_rejected(paired, creds) -> None:
    """A frame whose payload was altered after signing is rejected."""
    port = _free_port()
    outcome = {}

    def handler(channel: SecureChannel):
        try:
            channel.recv_message()  # the valid message
            channel.recv_message()  # the tampered one -- must raise
            outcome["result"] = "accepted?! (BAD)"
        except ChannelAuthError:
            outcome["result"] = "rejected"

    thread = _run_server(paired, creds, port, handler)
    client = _run_client(paired, creds, port)
    try:
        client.send_message("note", {"text": "genuine"})
        # Craft a second frame by hand: sign it, then tamper the payload.
        _store, _session, key = paired
        envelope = {
            "v": 1,
            "type": "note",
            "id": "tampered-frame",
            "seq": 2,
            "payload": {"text": "genuine"},
        }
        signed = sign_envelope(envelope, key)
        signed["payload"] = {"text": "EVIL: send money now"}
        client._sock.sendall(_encode_frame(signed))
    finally:
        client.close()
    thread.join(timeout=10)
    assert outcome.get("result") == "rejected"


def test_replayed_message_rejected(paired, creds) -> None:
    """Sending the exact same signed frame twice: the second is a replay."""
    port = _free_port()
    outcome = {}

    def handler(channel: SecureChannel):
        try:
            channel.recv_message()
            channel.recv_message()
            outcome["result"] = "accepted?! (BAD)"
        except ChannelAuthError:
            outcome["result"] = "rejected"

    thread = _run_server(paired, creds, port, handler)
    client = _run_client(paired, creds, port)
    try:
        _store, _session, key = paired
        envelope = {
            "v": 1,
            "type": "note",
            "id": "replay-frame",
            "seq": 1,
            "payload": {"text": "once only"},
        }
        frame = _encode_frame(sign_envelope(envelope, key))
        client._sock.sendall(frame)
        client._sock.sendall(frame)  # identical replay
    finally:
        client.close()
    thread.join(timeout=10)
    assert outcome.get("result") == "rejected"


def test_plaintext_connection_fails_tls_handshake(paired, creds) -> None:
    """A non-TLS client cannot talk to the TLS port at all."""
    port = _free_port()

    def handler(channel: SecureChannel):
        raise AssertionError("handler must not run for a plaintext client")

    thread = _run_server(paired, creds, port, handler)
    raw = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        raw.sendall(b"GET / HTTP/1.0\r\n\r\n")
        raw.settimeout(2)
        try:
            raw.recv(1024)
        except (socket.timeout, ConnectionError, OSError):
            pass
    finally:
        raw.close()
    thread.join(timeout=10)


def test_oversized_frame_rejected() -> None:
    with pytest.raises(ChannelError, match="too large"):
        _encode_frame({"v": 1, "type": "x", "payload": {"blob": "x" * (5 * 1024 * 1024)}})
