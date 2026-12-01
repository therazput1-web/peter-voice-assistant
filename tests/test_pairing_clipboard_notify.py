"""Clipboard + notification sync tests (stream H): loopback over the channel.

Run: ``python -m pytest tests/test_pairing_clipboard_notify.py -q``

The "two devices" here are two ends of one TLS loopback connection
on ``127.0.0.1``. No real second device exists in this environment;
the tests prove the protocol (send/receive, dedup, ordering,
integrity) over the real encrypted channel, not a mock of it.
"""

import shutil
import socket
import threading
from datetime import datetime, timezone

import pytest

from peter.pairing.channel import (
    connect,
    create_client_context,
    create_loopback_credentials,
    create_server_context,
    serve_once,
)
from peter.pairing.clipboard import (
    CLIPBOARD_CLEAR,
    CLIPBOARD_SET,
    ClipboardMessage,
    ClipboardSync,
)
from peter.pairing.notify import NOTIFY, Notification, NotificationHub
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
    store = PairingStore(str(tmp_path / "pairing.json"))
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    _, code = store.issue_code(session.session_id, now=T0)
    store.verify_code(session.session_id, code, now=T0)
    store.confirm(session.session_id, "laptop", now=T0)
    store.confirm(session.session_id, "phone", now=T0)
    return store, session, store.session_key(session.session_id)


@pytest.fixture(scope="session")
def creds(tmp_path_factory):
    # One cert per test session: RSA keygen is slow on this VM.
    return create_loopback_credentials(str(tmp_path_factory.mktemp("certs")))


class _LoopbackPair:
    """A client channel + server channel on one TLS loopback connection."""

    def __init__(self, paired, creds):
        store, session, key = paired
        cert_path, key_path = creds
        self.port = _free_port()
        self.server_channel = None
        self._stop = threading.Event()
        ready = threading.Event()
        self._thread = threading.Thread(
            target=serve_once,
            kwargs={
                "host": "127.0.0.1",
                "port": self.port,
                "server_context": create_server_context(cert_path, key_path),
                "session_key": key,
                "device_name": "Alex-Laptop",
                "authenticate": store.authenticate,
                "handler": self._capture,
                "ready": ready,
            },
            daemon=True,
        )
        self._thread.start()
        assert ready.wait(timeout=10)
        self.client = connect(
            "127.0.0.1",
            self.port,
            create_client_context(cert_path),
            key,
            "Alex-Phone",
            session.session_id,
        )
        # connect() returns once the client has the ack, which can be
        # before the server thread has stored its channel -- wait for it.
        deadline = threading.Event()
        for _ in range(100):
            if self.server_channel is not None:
                break
            deadline.wait(timeout=0.1)
        assert self.server_channel is not None, "server channel never arrived"

    def _capture(self, channel):
        # Hold the server channel open for the test thread to use.
        # Do NOT read here: the test reads from pair.server_channel
        # itself, and a second reader would steal its messages.
        self.server_channel = channel
        while not self._stop.wait(timeout=0.5):
            pass

    def close(self):
        self._stop.set()
        self.client.close()
        self._thread.join(timeout=10)


@pytest.fixture()
def pair(paired, creds):
    pair = _LoopbackPair(paired, creds)
    yield pair
    pair.close()


# --- clipboard over the real channel --------------------------------------------

def test_clipboard_set_loopback(pair) -> None:
    phone = ClipboardSync(pair.client, "Alex-Phone")
    laptop = ClipboardSync(pair.server_channel, "Alex-Laptop")
    phone.send_text("https://example.com/shared-link")
    envelope = pair.server_channel.recv_message()
    assert laptop.handle_envelope(envelope) == "applied"
    assert laptop.current_text == "https://example.com/shared-link"


def test_clipboard_clear_loopback(pair) -> None:
    phone = ClipboardSync(pair.client, "Alex-Phone")
    laptop = ClipboardSync(pair.server_channel, "Alex-Laptop")
    phone.send_text("something")
    laptop.handle_envelope(pair.server_channel.recv_message())
    phone.send_clear()
    envelope = pair.server_channel.recv_message()
    assert envelope["type"] == CLIPBOARD_CLEAR
    assert laptop.handle_envelope(envelope) == "applied"
    assert laptop.current_text == ""


def test_clipboard_both_directions(pair) -> None:
    """Laptop -> phone works too: sync is bidirectional, not one-way."""
    laptop = ClipboardSync(pair.server_channel, "Alex-Laptop")
    phone = ClipboardSync(pair.client, "Alex-Phone")
    laptop.send_text("copied on the laptop")
    # The phone reads from its own client channel.
    envelope = pair.client.recv_message()
    assert phone.handle_envelope(envelope) == "applied"
    assert phone.current_text == "copied on the laptop"


def test_clipboard_message_validation() -> None:
    with pytest.raises(ValueError):
        ClipboardMessage(kind="clipboard.explode", text="x")
    with pytest.raises(ValueError):
        ClipboardMessage(kind=CLIPBOARD_SET, text="x" * 1_000_001)
    msg = ClipboardMessage(kind=CLIPBOARD_SET, text="abc", seq=1)
    assert msg.verify() is True
    msg.text = "tampered"
    assert msg.verify() is False


def test_clipboard_send_rejects_empty() -> None:
    class _Stub:
        def send_message(self, *args, **kwargs):
            raise AssertionError("must not send")

    sync = ClipboardSync(_Stub(), "Alex-Phone")
    with pytest.raises(ValueError):
        sync.send_text("")


# --- clipboard dedup / ordering (no sockets needed) ------------------------------

class _FakeChannel:
    def __init__(self):
        self.sent = []

    def send_message(self, msg_type, payload):
        self.sent.append((msg_type, payload))
        return payload["msg_id"]


def _envelope(msg_type, payload):
    return {"type": msg_type, "payload": payload}


def test_clipboard_duplicate_ignored() -> None:
    sync = ClipboardSync(_FakeChannel(), "Alex-Laptop")
    msg = ClipboardMessage(kind=CLIPBOARD_SET, text="hello", seq=1)
    env = _envelope(CLIPBOARD_SET, msg.to_payload())
    assert sync.handle_envelope(env) == "applied"
    assert sync.handle_envelope(env) == "duplicate"
    assert sync.current_text == "hello"


def test_clipboard_stale_ignored() -> None:
    sync = ClipboardSync(_FakeChannel(), "Alex-Laptop")
    newer = ClipboardMessage(kind=CLIPBOARD_SET, text="newer", seq=5)
    older = ClipboardMessage(kind=CLIPBOARD_SET, text="older", seq=3)
    assert sync.handle_envelope(_envelope(CLIPBOARD_SET, newer.to_payload())) == "applied"
    assert sync.handle_envelope(_envelope(CLIPBOARD_SET, older.to_payload())) == "stale"
    assert sync.current_text == "newer"


def test_clipboard_hash_mismatch_rejected() -> None:
    sync = ClipboardSync(_FakeChannel(), "Alex-Laptop")
    msg = ClipboardMessage(kind=CLIPBOARD_SET, text="real", seq=1)
    payload = msg.to_payload()
    payload["text"] = "forged"
    assert sync.handle_envelope(_envelope(CLIPBOARD_SET, payload)) == "rejected"
    assert sync.current_text == ""


def test_clipboard_unknown_type_rejected() -> None:
    sync = ClipboardSync(_FakeChannel(), "Alex-Laptop")
    assert sync.handle_envelope({"type": "clipboard.explode", "payload": {}}) == "rejected"


# --- notifications over the real channel ----------------------------------------

def test_notify_loopback(pair) -> None:
    phone = NotificationHub(pair.client, "Alex-Phone")
    laptop = NotificationHub(pair.server_channel, "Alex-Laptop")
    phone.send("reminder", "Study session", "Flashcards at 7 pm")
    envelope = pair.server_channel.recv_message()
    assert laptop.handle_envelope(envelope) == "applied"
    assert len(laptop.inbox) == 1
    note = laptop.inbox[0]
    assert note.level == "reminder"
    assert note.title == "Study session"
    assert note.body == "Flashcards at 7 pm"


def test_notify_levels_validated() -> None:
    with pytest.raises(ValueError):
        Notification(level="urgent!!!", title="x")
    with pytest.raises(ValueError):
        Notification(level="info", title="   ")
    with pytest.raises(ValueError):
        Notification(level="info", title="t", body="b" * 2001)


def test_notify_duplicate_and_stale() -> None:
    hub = NotificationHub(_FakeChannel(), "Alex-Laptop")
    note = Notification(level="info", title="one", seq=2)
    env = {"type": NOTIFY, "payload": note.to_payload()}
    assert hub.handle_envelope(env) == "applied"
    assert hub.handle_envelope(env) == "duplicate"
    older = Notification(level="info", title="older", seq=1)
    assert hub.handle_envelope({"type": NOTIFY, "payload": older.to_payload()}) == "stale"
    assert [n.title for n in hub.unread()] == ["one"]


def test_notify_wrong_type_rejected() -> None:
    hub = NotificationHub(_FakeChannel(), "Alex-Laptop")
    assert hub.handle_envelope({"type": "clipboard.set", "payload": {}}) == "rejected"
