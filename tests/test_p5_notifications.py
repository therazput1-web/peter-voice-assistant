"""Cross-device notification management (P4.1 P5 item 123).

Dismiss / act-on / reply over the paired channel, plus the
approval flow for replies (nothing sent without ``yes <nonce>``).
Loopback tests run over a real TLS loopback pair; no real phone
is involved anywhere.
"""

import shutil
import socket
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from peter.confirm import CONFIRM_VALIDITY_S, ConfirmationManager
from peter.pairing.channel import (
    connect,
    create_client_context,
    create_loopback_credentials,
    create_server_context,
    serve_once,
)
from peter.pairing.notify import (
    NOTIFY,
    NOTIFY_ACTION,
    NOTIFY_DISMISS,
    NOTIFY_REPLY,
    Notification,
    NotificationHub,
)
from peter.pairing.pairing import PairingStore
from peter.tools.device_notifications import _device_notifications_handler

pytestmark = pytest.mark.skipif(
    shutil.which("openssl") is None,
    reason="openssl CLI needed to mint a loopback cert (stdlib cannot)",
)

T0 = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)


class _FakeChannel:
    """Records sent messages; never touches a socket."""

    def __init__(self):
        self.sent = []

    def send_message(self, msg_type, payload):
        self.sent.append((msg_type, payload))
        return payload.get("msg_id")


def _hub_with_note(actions=None):
    hub = NotificationHub(_FakeChannel(), "Alex-Laptop")
    note = Notification(level="info", title="Study session",
                        body="Flashcards at 7 pm", seq=1,
                        actions=list(actions or []))
    assert hub.handle_envelope(
        {"type": NOTIFY, "payload": note.to_payload()}) == "applied"
    return hub, note


class _Ctx:
    """Minimal stand-in for the Assistant (say + device link)."""

    def __init__(self, link=None):
        self.replies: list[str] = []
        self.device_link = link
        self.agent_confirmed = False

    def say(self, text: str) -> None:
        self.replies.append(str(text))


# --- dismiss ----------------------------------------------------------------

def test_dismiss_removes_locally_and_tells_peer() -> None:
    hub, note = _hub_with_note()
    result = hub.dismiss(note.msg_id)
    assert result == {"ok": True, "dismissed": True, "title": "Study session"}
    assert hub.unread() == []
    assert hub.channel.sent == [(NOTIFY_DISMISS, {"msg_id": note.msg_id})]


def test_dismiss_unknown_id_reports_it() -> None:
    hub, _note = _hub_with_note()
    result = hub.dismiss("no-such-id")
    assert result["ok"] is False
    assert result["dismissed"] is False
    assert hub.channel.sent == []
    assert len(hub.unread()) == 1


def test_incoming_dismiss_removes_from_inbox() -> None:
    hub, note = _hub_with_note()
    assert hub.handle_envelope(
        {"type": NOTIFY_DISMISS,
         "payload": {"msg_id": note.msg_id}}) == "applied"
    assert hub.unread() == []
    assert hub.handle_envelope(
        {"type": NOTIFY_DISMISS,
         "payload": {"msg_id": "no-such-id"}}) == "unknown"


# --- act-on -----------------------------------------------------------------

def test_act_on_offered_action_sends_request() -> None:
    hub, note = _hub_with_note(actions=["Reply", "Mark read"])
    result = hub.act_on(note.msg_id, "Mark read")
    assert result == {"ok": True, "action": "Mark read",
                      "title": "Study session"}
    assert hub.channel.sent == [
        (NOTIFY_ACTION, {"msg_id": note.msg_id, "action": "Mark read"})]


def test_act_on_unoffered_action_is_refused() -> None:
    hub, note = _hub_with_note(actions=["Reply", "Mark read"])
    result = hub.act_on(note.msg_id, "Delete")
    assert result["ok"] is False
    assert "Mark read" in result["reason"]
    assert hub.channel.sent == []


def test_act_on_unknown_notification_is_refused() -> None:
    hub, _note = _hub_with_note()
    assert hub.act_on("no-such-id", "Reply")["ok"] is False
    assert hub.channel.sent == []


def test_act_on_empty_action_is_refused() -> None:
    hub, note = _hub_with_note(actions=["Reply"])
    assert hub.act_on(note.msg_id, "   ")["ok"] is False


def test_incoming_action_ack_is_recorded() -> None:
    hub, note = _hub_with_note(actions=["Mark read"])
    assert hub.handle_envelope(
        {"type": NOTIFY_ACTION,
         "payload": {"msg_id": note.msg_id, "action": "Mark read"}}) == "applied"
    assert hub.peer_actions == [
        {"msg_id": note.msg_id, "action": "Mark read"}]
    assert hub.handle_envelope(
        {"type": NOTIFY_ACTION,
         "payload": {"msg_id": "no-such-id", "action": "x"}}) == "unknown"


# --- reply: approval flow ---------------------------------------------------

def test_reply_right_nonce_sends() -> None:
    hub, note = _hub_with_note()
    manager = ConfirmationManager()
    proposed = hub.propose_reply(note.msg_id, "On my way", manager)
    assert proposed["ok"] is True
    assert len(proposed["nonce"]) == 4
    result = hub.confirm_reply(f"yes {proposed['nonce']}", manager)
    assert result["ok"] is True
    assert result["sent"] == {"msg_id": note.msg_id, "text": "On my way",
                              "title": "Study session"}
    assert hub.channel.sent == [
        (NOTIFY_REPLY, {"msg_id": note.msg_id, "text": "On my way"})]


def test_reply_wrong_nonce_sends_nothing() -> None:
    hub, note = _hub_with_note()
    manager = ConfirmationManager()
    proposed = hub.propose_reply(note.msg_id, "On my way", manager)
    wrong = "0000" if proposed["nonce"] != "0000" else "9999"
    result = hub.confirm_reply(f"yes {wrong}", manager)
    assert result["ok"] is False
    assert result["sent"] is None
    assert hub.channel.sent == []


def test_reply_bare_yes_sends_nothing() -> None:
    hub, note = _hub_with_note()
    manager = ConfirmationManager()
    hub.propose_reply(note.msg_id, "On my way", manager)
    assert hub.confirm_reply("yes", manager)["ok"] is False
    assert hub.channel.sent == []


def test_reply_expired_nonce_sends_nothing() -> None:
    hub, note = _hub_with_note()
    manager = ConfirmationManager()
    proposed = hub.propose_reply(note.msg_id, "On my way", manager)
    manager.pending.issued_at = time.time() - CONFIRM_VALIDITY_S - 10
    result = hub.confirm_reply(f"yes {proposed['nonce']}", manager)
    assert result["ok"] is False
    assert hub.channel.sent == []


def test_reply_nonce_is_single_use() -> None:
    hub, note = _hub_with_note()
    manager = ConfirmationManager()
    proposed = hub.propose_reply(note.msg_id, "On my way", manager)
    assert hub.confirm_reply(f"yes {proposed['nonce']}", manager)["ok"] is True
    assert hub.confirm_reply(f"yes {proposed['nonce']}", manager)["ok"] is False
    assert len(hub.channel.sent) == 1


def test_propose_reply_unknown_notification() -> None:
    hub, _note = _hub_with_note()
    manager = ConfirmationManager()
    result = hub.propose_reply("no-such-id", "hi", manager)
    assert result["ok"] is False
    assert result["nonce"] is None


def test_propose_reply_empty_text() -> None:
    hub, note = _hub_with_note()
    manager = ConfirmationManager()
    assert hub.propose_reply(note.msg_id, "   ", manager)["ok"] is False


def test_send_reply_direct_after_caller_confirmation() -> None:
    hub, note = _hub_with_note()
    result = hub.send_reply(note.msg_id, "On my way")
    assert result["ok"] is True
    assert hub.channel.sent == [
        (NOTIFY_REPLY, {"msg_id": note.msg_id, "text": "On my way"})]


def test_send_reply_unknown_notification() -> None:
    hub, _note = _hub_with_note()
    assert hub.send_reply("no-such-id", "hi")["ok"] is False


def test_incoming_reply_ack_is_recorded() -> None:
    hub, note = _hub_with_note()
    assert hub.handle_envelope(
        {"type": NOTIFY_REPLY,
         "payload": {"msg_id": note.msg_id, "text": "Got it"}}) == "applied"
    assert hub.peer_replies == [{"msg_id": note.msg_id, "text": "Got it"}]


def test_notification_actions_round_trip_in_payload() -> None:
    note = Notification(level="info", title="Chat", actions=["Reply"])
    rebuilt = Notification.from_payload(note.to_payload())
    assert rebuilt.actions == ["Reply"]
    with pytest.raises(ValueError):
        Notification(level="info", title="Chat", actions="Reply")


# --- loopback over the real encrypted channel -------------------------------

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
            "127.0.0.1", self.port, create_client_context(cert_path),
            key, "Alex-Phone", session.session_id,
        )
        deadline = threading.Event()
        for _ in range(100):
            if self.server_channel is not None:
                break
            deadline.wait(timeout=0.1)
        assert self.server_channel is not None, "server channel never arrived"

    def _capture(self, channel):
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


def test_dismiss_loopback(pair) -> None:
    phone = NotificationHub(pair.client, "Alex-Phone")
    laptop = NotificationHub(pair.server_channel, "Alex-Laptop")
    phone.send("reminder", "Study session", "Flashcards at 7 pm")
    assert laptop.handle_envelope(
        pair.server_channel.recv_message()) == "applied"
    note = laptop.unread()[0]
    assert laptop.dismiss(note.msg_id)["ok"] is True
    assert laptop.unread() == []
    envelope = pair.client.recv_message()
    assert envelope["type"] == NOTIFY_DISMISS
    assert envelope["payload"] == {"msg_id": note.msg_id}
    # The phone hub never held this notification in its inbox (it
    # was the sender), so its dismiss handling honestly reports
    # "unknown" — the removal-from-inbox path is covered by the
    # unit test test_incoming_dismiss_removes_from_inbox.
    assert phone.handle_envelope(envelope) == "unknown"


def test_act_on_loopback(pair) -> None:
    phone = NotificationHub(pair.client, "Alex-Phone")
    laptop = NotificationHub(pair.server_channel, "Alex-Laptop")
    phone.send("info", "New message", "Hi there")
    assert laptop.handle_envelope(
        pair.server_channel.recv_message()) == "applied"
    note = laptop.unread()[0]
    # The phone-side notification offers a "Mark read" action.
    note.actions = ["Mark read"]
    assert laptop.act_on(note.msg_id, "Mark read")["ok"] is True
    envelope = pair.client.recv_message()
    assert envelope["type"] == NOTIFY_ACTION
    assert envelope["payload"]["action"] == "Mark read"
    # The phone hub never held this notification (it was the
    # sender), so the ack honestly reports "unknown" here; the
    # recording path is covered by test_incoming_action_ack_is_recorded.
    assert phone.handle_envelope(envelope) == "unknown"


def test_reply_loopback_after_nonce(pair) -> None:
    phone = NotificationHub(pair.client, "Alex-Phone")
    laptop = NotificationHub(pair.server_channel, "Alex-Laptop")
    phone.send("info", "New message", "Hi there")
    assert laptop.handle_envelope(
        pair.server_channel.recv_message()) == "applied"
    note = laptop.unread()[0]
    manager = ConfirmationManager()
    proposed = laptop.propose_reply(note.msg_id, "On my way", manager)
    assert proposed["ok"] is True
    assert laptop.confirm_reply(
        f"yes {proposed['nonce']}", manager)["ok"] is True
    envelope = pair.client.recv_message()
    assert envelope["type"] == NOTIFY_REPLY
    assert envelope["payload"]["text"] == "On my way"
    # The phone hub never held this notification (it was the
    # sender), so the ack honestly reports "unknown" here; the
    # recording path is covered by test_incoming_reply_ack_is_recorded.
    assert phone.handle_envelope(envelope) == "unknown"


# --- tool handler -----------------------------------------------------------

def test_tool_dismiss_by_title() -> None:
    hub, note = _hub_with_note()
    link = SimpleNamespace(connected=True, notifications=hub)
    ctx = _Ctx(link)
    _device_notifications_handler(ctx, "dismiss notification study session")
    assert ctx.replies == ["Dismissed notification: Study session."]
    assert hub.unread() == []


def test_tool_dismiss_unknown_title() -> None:
    hub, _note = _hub_with_note()
    link = SimpleNamespace(connected=True, notifications=hub)
    ctx = _Ctx(link)
    _device_notifications_handler(ctx, "dismiss notification no such thing")
    assert "No notification matching" in ctx.replies[0]
    assert len(hub.unread()) == 1


def test_tool_act_on_offered_action() -> None:
    hub, note = _hub_with_note(actions=["Reply", "Mark read"])
    link = SimpleNamespace(connected=True, notifications=hub)
    ctx = _Ctx(link)
    _device_notifications_handler(
        ctx, "act on notification study session action Mark read")
    assert "Mark read" in ctx.replies[0]
    assert hub.channel.sent == [
        (NOTIFY_ACTION, {"msg_id": note.msg_id, "action": "Mark read"})]


def test_tool_act_on_without_action_lists_offers() -> None:
    hub, _note = _hub_with_note(actions=["Reply", "Mark read"])
    link = SimpleNamespace(connected=True, notifications=hub)
    ctx = _Ctx(link)
    _device_notifications_handler(ctx, "act on notification study session")
    assert "Mark read" in ctx.replies[0]
    assert hub.channel.sent == []


def test_tool_reply_without_confirm_sends_nothing() -> None:
    hub, _note = _hub_with_note()
    link = SimpleNamespace(connected=True, notifications=hub)
    ctx = _Ctx(link)
    _device_notifications_handler(
        ctx, "reply to notification study session with On my way")
    assert "confirm" in ctx.replies[0].lower()
    assert hub.channel.sent == []


def test_tool_reply_with_confirm_sends() -> None:
    hub, note = _hub_with_note()
    link = SimpleNamespace(connected=True, notifications=hub)
    ctx = _Ctx(link)
    _device_notifications_handler(
        ctx, "reply to notification study session with On my way confirm")
    assert ctx.replies == ["Replied to Study session: 'On my way'."]
    assert hub.channel.sent == [
        (NOTIFY_REPLY, {"msg_id": note.msg_id, "text": "On my way"})]


def test_tool_no_link_reports_not_paired() -> None:
    ctx = _Ctx(None)
    _device_notifications_handler(ctx, "notifications from my phone")
    assert "No phone is paired" in ctx.replies[0]
