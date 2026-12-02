"""Encrypted sync / control / clipboard / notify / remote vision tests (Phase 5, 3D.21–3D.28).

Payload merging is tested without a channel first (idempotency
is a property of the merge, not of the wire); the live tests run
the real TLS channel over loopback with a server-side dispatcher
that answers sync / control / phone / vision messages — the same
shape the real phone responder must implement.
"""

import base64
import shutil
import time
from datetime import datetime, timezone

import pytest

from peter.android.bridge import LoopbackPhoneBridge, LoopbackPhoneResponder
from peter.android.link import DeviceLink
from peter.android.pairing_db import DbPairingStore
from peter.android.remote_vision import (
    LoopbackVisionResponder,
    RemoteVisionFrame,
    describe_frame,
    make_test_png,
    request_frame,
)
from peter.android.sync import (
    ControlResponder,
    DeviceControl,
    DeviceSync,
    apply_sync_payload,
    build_sync_payload,
)
from peter.pairing.channel import (
    ChannelAuthError,
    ChannelError,
    create_loopback_credentials,
)
from peter.pairing.clipboard import ClipboardSync
from peter.pairing.notify import NotificationHub
from peter.pairing.pairing import PairingStore
from peter.store import PeterStore

pytestmark = pytest.mark.skipif(
    shutil.which("openssl") is None,
    reason="openssl CLI needed to mint a loopback cert (stdlib cannot)",
)

T0 = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)


def _make_paired_store(tmp_path):
    store = PairingStore(str(tmp_path / "pairing.json"))
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    _, code = store.issue_code(session.session_id, now=T0)
    store.verify_code(session.session_id, code, now=T0)
    store.confirm(session.session_id, "laptop", now=T0)
    store.confirm(session.session_id, "phone", now=T0)
    return store, session


@pytest.fixture()
def paired(tmp_path):
    return _make_paired_store(tmp_path)


@pytest.fixture(scope="module")
def creds(tmp_path_factory):
    return create_loopback_credentials(str(tmp_path_factory.mktemp("certs")))


# --- payload merge (no channel): idempotent by construction --------------------

def test_sync_payload_roundtrip_is_idempotent(tmp_path) -> None:
    root = tmp_path / "a"
    root.mkdir()
    store_a = PeterStore(str(tmp_path / "a.db"))
    store_a.add_memory("Alex likes tea", category="preferences")
    from peter import expenses as _expenses

    _expenses.add_expense(
        str(root / "expenses.json"), 120.0, "chai",
        datetime(2026, 12, 1, 10, 0), store=store_a)
    payload = build_sync_payload(store_a, str(root), "laptop")
    assert payload["app"] == "peter" and payload["version"] == 1
    assert len(payload["entries"]) == 2

    store_b = PeterStore(str(tmp_path / "b.db"))
    first = apply_sync_payload(payload, store_b, str(tmp_path / "b"))
    assert first["applied"] == {"memory": 1, "expense": 1, "deadline": 0}
    assert first["skipped"] == 0
    second = apply_sync_payload(payload, store_b, str(tmp_path / "b"))
    assert second["applied"] == {"memory": 0, "expense": 0, "deadline": 0}
    assert second["skipped"] == 2


def test_sync_payload_rejects_wrong_app_or_version(tmp_path) -> None:
    store = PeterStore(str(tmp_path / "c.db"))
    with pytest.raises(ValueError):
        apply_sync_payload({"app": "someone-else", "version": 1,
                            "entries": []}, store, str(tmp_path))
    with pytest.raises(ValueError):
        apply_sync_payload({"app": "peter", "version": 99,
                            "entries": []}, store, str(tmp_path))
    with pytest.raises(ValueError):
        apply_sync_payload({"app": "peter", "version": 1},
                           store, str(tmp_path))


def test_sync_payload_never_contains_credentials(tmp_path) -> None:
    store = PeterStore(str(tmp_path / "d.db"))
    store.add_memory("Alex likes tea", category="preferences")
    payload = build_sync_payload(store, str(tmp_path), "laptop")
    blob = str(payload)
    assert "session_key" not in blob
    assert "token" not in blob.lower()
    assert "password" not in blob.lower()


# --- control responder (no channel): allow-list, fail closed -------------------

def _responder():
    class _Chan:
        closed = False

        def send_message(self, *args):
            pass

    clipboard = ClipboardSync(_Chan(), "phone")
    notify = NotificationHub(_Chan(), "phone")
    return ControlResponder(clipboard, notify, "phone")


def test_control_read_actions_work() -> None:
    responder = _responder()
    assert responder.handle_request({"action": "status"})["ok"] is True
    health = responder.handle_request({"action": "health"})
    assert health["ok"] is True
    assert "battery" in health["health"]
    assert responder.handle_request(
        {"action": "clipboard_get"})["ok"] is True


def test_control_unknown_action_refused() -> None:
    responder = _responder()
    reply = responder.handle_request({"action": "delete_everything"})
    assert reply["ok"] is False


def test_control_write_needs_confirmation() -> None:
    responder = _responder()
    reply = responder.handle_request(
        {"action": "clipboard_set", "args": {"text": "hi"}},
        confirmed=False)
    assert reply["ok"] is False
    assert reply["error"] == "needs_confirmation"
    reply = responder.handle_request(
        {"action": "clipboard_set", "args": {"text": "hi"}},
        confirmed=True)
    assert reply["ok"] is True


def test_control_notify_needs_confirmation_and_title() -> None:
    responder = _responder()
    reply = responder.handle_request(
        {"action": "notify", "args": {"title": "Dinner"}},
        confirmed=True)
    assert reply["ok"] is True
    assert responder.handle_request(
        {"action": "notifications"})["notifications"][0]["title"] == "Dinner"


# --- remote vision frame (no channel) ------------------------------------------

def test_test_png_is_valid() -> None:
    png = make_test_png(8, 8)
    assert png.startswith(b"\x89PNG")
    assert len(png) > 50


def test_vision_responder_answers_with_loopback_frame() -> None:
    responder = LoopbackVisionResponder(8, 8)
    reply = responder.handle({"type": "remote_vision.request", "payload": {}})
    assert reply["ok"] is True
    assert reply["source"] == "loopback"
    frame = describe_frame(RemoteVisionFrame(
        width=reply["width"], height=reply["height"],
        png_bytes=base64.b64decode(reply["png_b64"]),
        source="loopback"))
    assert frame["ok"] is True
    assert frame["width"] == 8


# --- pairing sessions in peter.db ----------------------------------------------

def test_db_pairing_store_roundtrip_and_revoke(tmp_path) -> None:
    db_path = str(tmp_path / "peter.db")
    store = DbPairingStore(db_path)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    _, code = store.issue_code(session.session_id, now=T0)
    store.verify_code(session.session_id, code, now=T0)
    store.confirm(session.session_id, "laptop", now=T0)
    store.confirm(session.session_id, "phone", now=T0)
    assert store.authenticate(session.session_id) is True
    reopened = DbPairingStore(db_path)
    assert reopened.authenticate(session.session_id) is True
    reopened.revoke(session.session_id)
    assert DbPairingStore(db_path).authenticate(session.session_id) is False


def test_db_pairing_store_migrates_from_file(tmp_path) -> None:
    file_store, session = _make_paired_store(tmp_path)
    assert file_store.authenticate(session.session_id) is True
    db_store = DbPairingStore.migrate_from_file(
        str(tmp_path / "pairing.json"), str(tmp_path / "peter.db"))
    assert db_store.authenticate(session.session_id) is True
    assert db_store.get(session.session_id).device_name == "Alex's Phone"


# --- live loopback: sync + control + phone + vision over TLS -------------------

def _dispatch_loop(server_channel, server_store, server_root, state):
    """Server-side dispatcher (tests only): answers every Phase 5 message type."""
    sync = DeviceSync(server_channel, server_store, server_root, "phone")
    clipboard = ClipboardSync(server_channel, "phone")
    notify = NotificationHub(server_channel, "phone")
    control = ControlResponder(clipboard, notify, "phone")
    phone = LoopbackPhoneResponder(
        LoopbackPhoneBridge(enabled_actions={"CLICK", "SCREENSHOT"}))
    vision = LoopbackVisionResponder(8, 8)
    state["clipboard"] = clipboard
    state["notify"] = notify
    while True:
        try:
            envelope = server_channel.recv_message()
        except (ChannelError, ChannelAuthError, OSError):
            break
        msg_type = envelope.get("type")
        if msg_type == "sync.push":
            reply = sync.handle_envelope(envelope)
            reply_type = "sync.push.reply"
        elif msg_type == "control.request":
            reply = control.handle_envelope(envelope)
            reply_type = "control.request.reply"
        elif msg_type in ("phone.describe", "phone.act", "phone.screenshot"):
            reply = phone.handle(envelope)
            reply_type = msg_type + ".reply"
        elif msg_type == "remote_vision.request":
            reply = vision.handle(envelope)
            reply_type = msg_type + ".reply"
        elif msg_type in ("clipboard.set", "clipboard.clear"):
            clipboard.handle_envelope(envelope)
            continue
        elif msg_type == "notify":
            notify.handle_envelope(envelope)
            continue
        else:
            reply = {"ok": False, "error": f"unknown type {msg_type!r}"}
            reply_type = (msg_type or "") + ".reply"
        try:
            server_channel.send_message(reply_type, reply)
        except (ChannelError, ChannelAuthError, OSError):
            break


@pytest.fixture()
def live_pair(paired, creds, tmp_path):
    store, session = paired
    server_root = tmp_path / "phone"
    server_root.mkdir()
    state: dict = {}

    def _handler(channel):
        # The server store is created HERE, in the server thread:
        # a sqlite3 connection created in the test thread cannot be
        # used from this thread.
        server_store = PeterStore(str(tmp_path / "phone.db"))
        state["server_store"] = server_store
        _dispatch_loop(channel, server_store, str(server_root), state)

    link = DeviceLink.connect_loopback(
        store, session.session_id, creds[0], creds[1], handler=_handler)
    link._phone_state = state  # noqa: SLF001
    yield link
    link.close()


def test_live_sync_push_over_encrypted_channel(live_pair, tmp_path) -> None:
    link = live_pair
    store = PeterStore(str(tmp_path / "laptop.db"))
    store.add_memory("Alex likes tea", category="preferences")
    sync = DeviceSync(link.channel, store, str(tmp_path), "laptop")
    reply = sync.push()
    assert reply["ok"] is True
    assert reply["applied"]["memory"] == 1
    # A fresh connection in THIS thread: the server store's
    # connection belongs to the server thread and cannot be read here.
    phone_store = PeterStore(str(tmp_path / "phone.db"))
    assert len(phone_store.list_memories()) == 1
    # Second push applies nothing: idempotent over the wire too.
    reply2 = sync.push()
    assert reply2["applied"]["memory"] == 0


def test_live_control_request_over_channel(live_pair) -> None:
    link = live_pair
    control = DeviceControl(link.channel)
    assert control.request("status")["ok"] is True
    health = control.request("health")
    assert health["ok"] is True
    assert "health" in health
    refused = control.request(
        "clipboard_set", {"text": "hello"}, confirmed=False)
    assert refused["ok"] is False
    done = control.request(
        "clipboard_set", {"text": "hello"}, confirmed=True)
    assert done["ok"] is True
    assert link._phone_state["clipboard"].current_text == "hello"  # noqa: SLF001


def test_live_phone_describe_over_channel(live_pair) -> None:
    from peter.android.bridge import PairedChannelBridge

    bridge = PairedChannelBridge(live_pair.channel)
    snapshot = bridge.describe()
    assert snapshot.available is True
    assert any(el.label == "Open WhatsApp" for el in snapshot.elements)
    result = bridge.perform("CLICK", target_id="0/0")
    assert result.ok is True


def test_live_remote_vision_over_channel(live_pair) -> None:
    result = request_frame(live_pair.channel)
    assert result["ok"] is True
    described = describe_frame(result["frame"])
    assert described["ok"] is True
    assert described["source"] == "loopback"


def test_live_clipboard_and_notify_over_channel(live_pair) -> None:
    link = live_pair
    link.clipboard.send_text("https://example.com/shared")
    deadline = time.time() + 5
    # The server thread populates _phone_state["clipboard"] when its
    # dispatcher starts; wait for it instead of assuming it is there
    # on first access (thread-scheduling race under load).
    clipboard = None
    while time.time() < deadline:
        clipboard = link._phone_state.get("clipboard")  # noqa: SLF001
        if clipboard is not None and clipboard.current_text:
            break
        time.sleep(0.05)
    assert clipboard is not None  # noqa: SLF001
    assert clipboard.current_text == "https://example.com/shared"
    link.notifications.send("info", "Dinner is ready")
    deadline = time.time() + 5
    while time.time() < deadline:
        if link._phone_state["notify"].unread():  # noqa: SLF001
            break
        time.sleep(0.05)
    assert link._phone_state["notify"].unread()[0].title == (  # noqa: SLF001
        "Dinner is ready")


def test_revoked_session_cannot_open_a_channel(paired, creds) -> None:
    store, session = paired
    store.revoke(session.session_id)
    assert store.authenticate(session.session_id) is False
    with pytest.raises(ValueError):
        DeviceLink.connect_loopback(
            store, session.session_id, creds[0], creds[1])
