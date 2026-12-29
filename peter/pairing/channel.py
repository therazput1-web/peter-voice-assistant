"""Encrypted laptop <-> phone channel: TLS + per-message HMAC framing.

Two layers, each doing one job:

1. **TLS (stdlib :mod:`ssl`)** -- confidentiality and server
   authentication on the wire. Minimum TLS 1.2, strong ciphers only
   (the stdlib defaults). The server presents a certificate; the
   client verifies it against a CA file.
2. **Per-message HMAC-SHA256** -- every frame carries an HMAC keyed by
   the pairing session key (see :mod:`peter.pairing.pairing`). The
   receiver verifies the HMAC *before* acting on a message, so a
   tampered or replayed frame is rejected even if TLS were somehow
   bypassed. Replay within a session is also caught: each side tracks
   the highest sequence number seen from its peer and rejects frames
   with ``seq`` at or below it.

Framing: ``4-byte big-endian length`` + ``UTF-8 JSON envelope``.
Max frame 4 MiB -- a clipboard or notification must never be bigger.

Handshake (after the TLS handshake, in clear inside the TLS tunnel)::

    client -> server: {"type": "hello", "session_id": ..., "device": ...}
    server -> client: {"type": "hello-ack", "device": ...}
    (or the server closes the connection on any failure)

The server accepts the hello only if ``authenticate(session_id)`` --
a caller-supplied callback, normally
:meth:`peter.pairing.pairing.PairingStore.authenticate` -- returns
``True``. A revoked session therefore cannot open a channel even with
a previously valid key.

Honest gap -- certificates (read this before shipping):
stdlib :mod:`ssl` can *use* certificates but cannot *create* them.
There is no certificate generation in the standard library. So:

- :func:`create_loopback_credentials` shells out to the ``openssl``
  command-line tool to make a self-signed cert for loopback tests and
  local development. It raises :class:`RuntimeError` when ``openssl``
  is not installed. A self-signed cert is fine for a localhost test;
  it is **not** a production identity.
- For a real second device, Phase 5 still needs a provisioning story:
  either a per-install CA whose certificate is transferred during the
  (already authenticated) pairing step, or pinned self-signed certs
  exchanged out-of-band. Until that lands, the channel code below is
  loopback-tested only and the docs say so. The HMAC layer is the
  part that is fully implemented and tested here; TLS is implemented
  and loopback-tested with a self-signed cert, and its production
  trust story is an open item, not a solved one.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import ssl
import subprocess
import threading
import uuid
from typing import Any

from ..errors import PeterError

PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 4 * 1024 * 1024  # 4 MiB
DEFAULT_TIMEOUT_SECONDS = 30.0

HELLO = "hello"
HELLO_ACK = "hello-ack"
HELLO_REJECTED = "hello-rejected"


class ChannelError(PeterError):
    """Base error for channel failures (I/O, framing, handshake).

    Joins the typed error contract (:mod:`peter.errors`): a channel
    failure is a PeterError, so tool paths can catch it as one while
    every existing ``except ChannelError`` still works.
    """


class ChannelAuthError(ChannelError):
    """The peer failed authentication: bad hello, revoked session, bad HMAC."""


# --- certificates ------------------------------------------------------------

def create_loopback_credentials(directory: str) -> tuple[str, str]:
    """Create a self-signed cert + key for loopback tests/dev.

    Uses the ``openssl`` CLI (stdlib cannot generate certificates).
    Returns ``(cert_path, key_path)``. The cert is valid 1 day, for
    ``CN=localhost``, and is usable both as the server cert and as the
    client's trust anchor (``cafile``) in loopback tests.

    Development/loopback only: a self-signed cert carries no identity
    a real phone could trust. Raises :class:`RuntimeError` if
    ``openssl`` is not available.
    """
    os.makedirs(directory, exist_ok=True)
    cert_path = os.path.join(directory, "loopback-cert.pem")
    key_path = os.path.join(directory, "loopback-key.pem")
    if os.path.exists(cert_path) and os.path.exists(key_path):
        return cert_path, key_path
    result = subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048",
            "-keyout", key_path, "-out", cert_path,
            "-days", "1", "-nodes",
            "-subj", "/CN=localhost",
            "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "openssl failed to create loopback credentials: "
            f"{result.stderr.strip()}"
        )
    os.chmod(key_path, 0o600)
    return cert_path, key_path


def create_server_context(cert_path: str, key_path: str) -> ssl.SSLContext:
    """TLS server context: TLS >= 1.2, server cert, no client-cert demand.

    Client certificates are *not* required: the phone authenticates by
    pairing session (hello + HMAC), not by holding a client cert.
    Demanding a client cert would need a client-cert provisioning flow
    that does not exist yet; the docs record this as a hardening item.
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile=cert_path, keyfile=key_path)
    return context


def create_client_context(ca_path: str) -> ssl.SSLContext:
    """TLS client context: verifies the server cert against ``ca_path``.

    ``check_hostname`` is on: the server cert must be valid for
    ``localhost`` / ``127.0.0.1`` (the loopback cert is).
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_verify_locations(cafile=ca_path)
    context.check_hostname = True
    return context


# --- framing + HMAC ----------------------------------------------------------

def _canonical_envelope(envelope: dict) -> bytes:
    """The bytes the HMAC covers: everything except the ``hmac`` field."""
    unsigned = {k: v for k, v in envelope.items() if k != "hmac"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_envelope(envelope: dict, session_key_hex: str) -> dict:
    """Attach an HMAC-SHA256 (hex) to an envelope. Returns a new dict."""
    signed = dict(envelope)
    signed["hmac"] = hmac.new(
        bytes.fromhex(session_key_hex),
        _canonical_envelope(envelope),
        hashlib.sha256,
    ).hexdigest()
    return signed


def verify_envelope(envelope: dict, session_key_hex: str) -> bool:
    """Constant-time check of an envelope's HMAC. False on any problem."""
    try:
        expected = hmac.new(
            bytes.fromhex(session_key_hex),
            _canonical_envelope(envelope),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, str(envelope.get("hmac") or ""))
    except (ValueError, TypeError, AttributeError):
        return False


def _encode_frame(envelope: dict) -> bytes:
    raw = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_FRAME_BYTES:
        raise ChannelError(f"frame too large: {len(raw)} bytes")
    return len(raw).to_bytes(4, "big") + raw


def _recv_exact(sock: socket.socket, count: int) -> bytes:
    chunks = []
    remaining = count
    while remaining > 0:
        chunk = sock.recv(min(remaining, 65536))
        if not chunk:
            raise ChannelError("connection closed while reading a frame")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _recv_frame(sock: socket.socket) -> dict:
    header = _recv_exact(sock, 4)
    length = int.from_bytes(header, "big")
    if length > MAX_FRAME_BYTES or length <= 0:
        raise ChannelError(f"invalid frame length: {length}")
    raw = _recv_exact(sock, length)
    try:
        envelope = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ChannelError(f"malformed frame: {exc}") from exc
    if not isinstance(envelope, dict):
        raise ChannelError("frame is not a JSON object")
    return envelope


# --- channel -----------------------------------------------------------------

class SecureChannel:
    """One authenticated, encrypted connection between two devices.

    Wraps an already-connected (and TLS-wrapped) socket. ``session_key``
    is the hex HMAC key from the pairing session; ``device_name`` is
    this end's name (sent in the hello). Both ends track sequence
    numbers: outgoing ``seq`` increments per message, incoming frames
    with ``seq`` at or below the highest seen are rejected as replays.
    """

    def __init__(
        self,
        sock: socket.socket,
        session_key: str,
        device_name: str,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._sock = sock
        self._sock.settimeout(timeout)
        self._session_key = session_key
        self.device_name = device_name
        self._send_seq = 0
        self._recv_seq = 0
        self._seen_ids: set[str] = set()
        self.closed = False

    # -- handshake ------------------------------------------------------------

    def client_handshake(self, session_id: str) -> dict:
        """Client side: send hello, expect hello-ack. Returns the ack."""
        hello = {
            "v": PROTOCOL_VERSION,
            "type": HELLO,
            "id": uuid.uuid4().hex,
            "seq": 0,
            "session_id": session_id,
            "device": self.device_name,
        }
        self._send_raw(sign_envelope(hello, self._session_key))
        try:
            ack = _recv_frame(self._sock)
        except ChannelError as exc:
            # The server closed without acking: authentication did not
            # succeed (the server only closes here on auth failure or
            # a protocol error). Report it as an auth failure, not a
            # bare I/O error, so callers can tell "rejected" apart
            # from a mid-conversation drop.
            raise ChannelAuthError(
                f"server closed the connection during handshake: {exc}"
            ) from exc
        if ack.get("type") == HELLO_REJECTED:
            raise ChannelAuthError(
                f"server rejected the pairing: {ack.get('reason') or 'no reason given'}"
            )
        if ack.get("type") != HELLO_ACK or ack.get("v") != PROTOCOL_VERSION:
            raise ChannelAuthError("server did not acknowledge the hello")
        if not verify_envelope(ack, self._session_key):
            raise ChannelAuthError("hello-ack failed HMAC verification")
        return ack

    def server_handshake(self, authenticate, resolve_key=None) -> dict:
        """Server side: verify hello + session, send hello-ack.

        ``authenticate`` is a callable taking a session id and
        returning bool (normally ``PairingStore.authenticate``).
        ``resolve_key`` is a callable taking a session id and
        returning that session's hex HMAC key (normally
        ``PairingStore.session_key``); when omitted, the channel's
        own key is used (single-session loopback case). The key must
        be resolved *from the session id in the hello* -- the server
        cannot know which key to verify with before reading it.
        Raises :class:`ChannelAuthError` and closes nothing -- the
        caller owns the socket on failure. Before raising, it tries to
        send a ``hello-rejected`` frame (unsigned: the client cannot
        trust it, it is only a reason string) so the peer learns it
        was rejected rather than dropped.
        """
        try:
            return self._server_handshake_inner(authenticate, resolve_key)
        except ChannelAuthError as exc:
            try:
                self._send_raw(
                    {
                        "v": PROTOCOL_VERSION,
                        "type": HELLO_REJECTED,
                        "id": uuid.uuid4().hex,
                        "seq": 0,
                        "reason": str(exc),
                    }
                )
            except (ChannelError, OSError):
                pass
            raise

    def _server_handshake_inner(self, authenticate, resolve_key=None) -> dict:
        """The actual hello verification (see :meth:`server_handshake`)."""
        hello = _recv_frame(self._sock)
        if hello.get("type") != HELLO or hello.get("v") != PROTOCOL_VERSION:
            raise ChannelAuthError("first frame was not a valid hello")
        session_id = hello.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            raise ChannelAuthError("hello carried no session id")
        key = resolve_key(session_id) if resolve_key else self._session_key
        if not key or not verify_envelope(hello, key):
            raise ChannelAuthError("hello failed HMAC verification")
        if not authenticate(session_id):
            raise ChannelAuthError(
                "pairing session is not authenticated "
                "(unknown, revoked, expired or never paired)"
            )
        self._session_key = key
        ack = {
            "v": PROTOCOL_VERSION,
            "type": HELLO_ACK,
            "id": uuid.uuid4().hex,
            "seq": 0,
            "device": self.device_name,
        }
        self._send_raw(sign_envelope(ack, self._session_key))
        return hello

    # -- messaging --------------------------------------------------------------

    def send_message(self, msg_type: str, payload: dict) -> str:
        """Send one message. Returns the message id."""
        self._send_seq += 1
        envelope: dict[str, Any] = {
            "v": PROTOCOL_VERSION,
            "type": msg_type,
            "id": uuid.uuid4().hex,
            "seq": self._send_seq,
            "payload": payload,
        }
        self._send_raw(sign_envelope(envelope, self._session_key))
        return envelope["id"]

    def recv_message(self) -> dict:
        """Receive one message, verifying HMAC, id and sequence.

        Raises :class:`ChannelAuthError` on a bad HMAC, a duplicate
        message id, or a replayed/out-of-order sequence number, and
        :class:`ChannelError` on framing or I/O problems. Tampered
        messages are rejected here -- they never reach the caller.
        """
        envelope = _recv_frame(self._sock)
        if not verify_envelope(envelope, self._session_key):
            raise ChannelAuthError("message failed HMAC verification (tampered?)")
        msg_id = envelope.get("id")
        if not isinstance(msg_id, str) or msg_id in self._seen_ids:
            raise ChannelAuthError("duplicate or missing message id")
        seq = envelope.get("seq")
        if not isinstance(seq, int) or seq <= self._recv_seq:
            raise ChannelAuthError(
                f"replayed or out-of-order sequence number: {seq!r}"
            )
        self._seen_ids.add(msg_id)
        self._recv_seq = seq
        return envelope

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._sock.close()
            except OSError:
                pass

    # -- internals --------------------------------------------------------------

    def _send_raw(self, envelope: dict) -> None:
        if self.closed:
            raise ChannelError("channel is closed")
        try:
            self._sock.sendall(_encode_frame(envelope))
        except OSError as exc:
            raise ChannelError(f"send failed: {exc}") from exc


# --- loopback server helper (tests / local dev) --------------------------------

def serve_once(
    host: str,
    port: int,
    server_context: ssl.SSLContext,
    session_key: str,
    device_name: str,
    authenticate,
    handler,
    ready: threading.Event | None = None,
    resolve_key=None,
) -> None:
    """Accept exactly one TLS connection on ``(host, port)`` and run ``handler``.

    ``handler`` receives the handshook :class:`SecureChannel`. Used by
    the loopback tests; local development can reuse it. The listening
    socket binds ``host`` -- pass ``127.0.0.1`` to stay on loopback.
    Any handshake failure closes that connection and the server exits.
    """
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((host, port))
    listener.listen(1)
    try:
        if ready is not None:
            ready.set()
        conn, _addr = listener.accept()
        try:
            tls_sock = server_context.wrap_socket(conn, server_side=True)
        except ssl.SSLError:
            conn.close()
            return
        channel = SecureChannel(tls_sock, session_key, device_name)
        try:
            channel.server_handshake(authenticate, resolve_key=resolve_key)
        except ChannelError:
            channel.close()
            return
        try:
            handler(channel)
        finally:
            channel.close()
    finally:
        listener.close()


def connect(
    host: str,
    port: int,
    client_context: ssl.SSLContext,
    session_key: str,
    device_name: str,
    session_id: str,
    server_hostname: str = "localhost",
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    expected_cert_fingerprint: str = "",
) -> SecureChannel:
    """Open a TLS connection to ``(host, port)`` and run the client handshake.

    When ``expected_cert_fingerprint`` is non-empty, the peer's DER
    certificate SHA-256 fingerprint is verified immediately after the
    TLS handshake (before any session credentials or frames are sent).
    """
    from .protocol import verify_peer_cert_fingerprint

    raw = socket.create_connection((host, port), timeout=timeout)
    try:
        tls_sock = client_context.wrap_socket(raw, server_hostname=server_hostname)
    except ssl.SSLError:
        raw.close()
        raise
    if expected_cert_fingerprint:
        ok, detail = verify_peer_cert_fingerprint(
            tls_sock, expected_cert_fingerprint
        )
        if not ok:
            tls_sock.close()
            raise ChannelAuthError(detail)
    channel = SecureChannel(tls_sock, session_key, device_name, timeout=timeout)
    try:
        channel.client_handshake(session_id)
    except ChannelError:
        channel.close()
        raise
    return channel
