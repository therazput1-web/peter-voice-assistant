"""Phase 5 tool tests (1D.1–1D.5, 3D.21–3D.28).

Screen tools run against the loopback fake phone; link tools
run against a real TLS loopback pair (openssl-gated, like the
pairing tests). No real phone is involved anywhere.
"""

import shutil
from datetime import datetime, timezone

import pytest

from peter.android.bridge import LoopbackPhoneBridge
from peter.android.link import DeviceLink, set_default_link
from peter.android.policy import ScreenElement
from peter.pairing.channel import create_loopback_credentials
from peter.pairing.pairing import PairingStore
from peter.router import route
from peter.tools import all_tools, get_tool

pytestmark = pytest.mark.skipif(
    shutil.which("openssl") is None,
    reason="openssl CLI needed for the loopback link tests",
)

T0 = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)


class _Ctx:
    """Minimal stand-in for the Assistant (say + store + link)."""

    def __init__(self, store=None, project_root=None):
        self.replies: list[str] = []
        self.store = store
        self.project_root = project_root
        self.phone_bridge = None
        self.device_link = None
        self.agent_confirmed = False

    def say(self, text: str) -> None:
        self.replies.append(str(text))


def _paired_store(tmp_path):
    store = PairingStore(str(tmp_path / "pairing.json"))
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    _, code = store.issue_code(session.session_id, now=T0)
    store.verify_code(session.session_id, code, now=T0)
    store.confirm(session.session_id, "laptop", now=T0)
    store.confirm(session.session_id, "phone", now=T0)
    return store, session


@pytest.fixture()
def bridge_ctx():
    bridge = LoopbackPhoneBridge(
        screens={
            "com.example.launcher": [ScreenElement(
                id="0/0", package_name="com.example.launcher",
                label="Open WhatsApp", clickable=True)],
            "com.whatsapp": [ScreenElement(
                id="0/0", package_name="com.whatsapp",
                label="Chats", clickable=True)],
        },
        enabled_actions={"CLICK", "SCROLL_FORWARD", "SCROLL_BACKWARD",
                         "GLOBAL_BACK", "GLOBAL_HOME", "SCREENSHOT"},
    )
    ctx = _Ctx()
    ctx.phone_bridge = bridge
    return ctx, bridge


def test_router_routes_phase5_tools() -> None:
    cases = {
        "describe my phone screen": "phone_screen",
        "sync with my phone": "device_sync",
        "phone status": "device_control",
        "device health": "device_health",
        "my calendar": "calendar",
        "my email": "phone_email",
        "my drive": "phone_drive",
        "pairing status": "pairing",
        "look through my phone camera": "remote_vision",
        "sms autopilot status": "sms_autopilot",
        "shared clipboard": "clipboard_sync",
        "notifications from my phone": "device_notifications",
    }
    for query, expected in cases.items():
        result = route(query)
        assert result.tool is not None, f"no route for {query!r}"
        assert result.tool.name == expected, (
            f"{query!r}: got {result.tool.name}, want {expected}")


def test_all_phase5_tools_registered() -> None:
    names = {tool.name for tool in all_tools()}
    for name in ("phone_screen", "screen_control", "device_sync",
                 "device_control", "clipboard_sync", "device_notifications",
                 "device_health", "calendar", "phone_email", "phone_drive",
                 "pairing", "remote_vision", "sms_autopilot"):
        assert name in names, f"tool {name} is not registered"
    assert len(all_tools()) == 77


def test_phone_screen_describes_and_proposes(bridge_ctx) -> None:
    ctx, _bridge = bridge_ctx
    get_tool("phone_screen").handler(ctx, "describe my phone screen")
    assert "Open WhatsApp" in ctx.replies[-1]
    get_tool("phone_screen").handler(
        ctx, "propose actions on my phone for open whatsapp")
    assert "screen_control" in ctx.replies[-1]
    assert "0/0" in ctx.replies[-1]


def test_phone_screen_without_phone_says_so() -> None:
    ctx = _Ctx()
    get_tool("phone_screen").handler(ctx, "describe my phone screen")
    assert "No phone is connected" in ctx.replies[-1]


def test_screen_control_tap_opens_app(bridge_ctx) -> None:
    ctx, bridge = bridge_ctx
    get_tool("screen_control").handler(ctx, "tap on my phone 0/0")
    assert "Done on your phone" in ctx.replies[-1]
    assert bridge.describe().package_name == "com.whatsapp"


def test_screen_control_unknown_element_refused(bridge_ctx) -> None:
    ctx, _bridge = bridge_ctx
    get_tool("screen_control").handler(ctx, "tap on my phone 9/9")
    assert "no element" in ctx.replies[-1].lower()


def test_screen_control_type_needs_confirm(bridge_ctx) -> None:
    ctx, bridge = bridge_ctx
    bridge.screens["com.whatsapp"] = [ScreenElement(
        id="0/1", package_name="com.whatsapp",
        label="Search", clickable=True, editable=True)]
    bridge.current = "com.whatsapp"
    bridge.set_enabled_actions({"CLICK", "TYPE_TEXT"})
    get_tool("screen_control").handler(ctx, "type hello into 0/1")
    assert "confirm" in ctx.replies[-1].lower()
    get_tool("screen_control").handler(ctx, "type hello into 0/1 confirm")
    assert "Done on your phone" in ctx.replies[-1]


def test_screen_control_scroll_and_back(bridge_ctx) -> None:
    ctx, bridge = bridge_ctx
    # Scroll drives the foreground app, so it runs on a permitted
    # app (Phase 6, item 6.1 allow-list) — WhatsApp here.
    bridge.current = "com.whatsapp"
    get_tool("screen_control").handler(ctx, "scroll down on my phone")
    assert "Done on your phone" in ctx.replies[-1]
    get_tool("screen_control").handler(ctx, "go back on my phone")
    assert "Done on your phone" in ctx.replies[-1]


# --- link tools: real TLS loopback pair ---------------------------------------

@pytest.fixture(scope="module")
def creds(tmp_path_factory):
    return create_loopback_credentials(str(tmp_path_factory.mktemp("certs")))


@pytest.fixture()
def link_ctx(tmp_path, creds):
    from peter.pairing.channel import ChannelAuthError, ChannelError
    from peter.pairing.health import collect_health

    store, session = _paired_store(tmp_path)
    phone_health = collect_health("phone").to_dict()

    def _answer_control(channel):
        # Minimal phone side for the link-tool tests: answer control
        # requests, consume clipboard/notify frames (no reply — the
        # sender never waits for one).
        while True:
            try:
                envelope = channel.recv_message()
            except (ChannelError, ChannelAuthError, OSError):
                break
            msg_type = envelope.get("type")
            if msg_type == "control.request":
                payload = envelope.get("payload") or {}
                action = payload.get("action")
                if action == "health":
                    reply = {"ok": True, "health": phone_health}
                elif action == "status":
                    reply = {"ok": True, "device": "phone",
                             "connected": True}
                else:
                    reply = {"ok": False,
                             "error": f"unknown action {action!r}"}
                try:
                    channel.send_message("control.request.reply", reply)
                except (ChannelError, ChannelAuthError, OSError):
                    break

    link = DeviceLink.connect_loopback(
        store, session.session_id, creds[0], creds[1],
        handler=_answer_control)
    ctx = _Ctx()
    ctx.device_link = link
    set_default_link(link)
    yield ctx, link
    set_default_link(None)
    link.close()


def test_device_sync_without_link_says_so() -> None:
    ctx = _Ctx()
    get_tool("device_sync").handler(ctx, "sync with my phone")
    assert "No phone is paired" in ctx.replies[-1]


def test_clipboard_sync_roundtrip_via_link(link_ctx) -> None:
    ctx, link = link_ctx
    get_tool("clipboard_sync").handler(
        ctx, "share clipboard https://example.com")
    assert "Shared with your phone" in ctx.replies[-1]
    # The laptop's own end has not received anything back: honest empty.
    get_tool("clipboard_sync").handler(ctx, "shared clipboard")
    assert "empty" in ctx.replies[-1]


def test_device_notifications_send(link_ctx) -> None:
    ctx, _link = link_ctx
    get_tool("device_notifications").handler(
        ctx, "send notification to my phone Dinner is ready")
    assert "Notification sent" in ctx.replies[-1]


def test_device_health_reports_this_device(link_ctx) -> None:
    ctx, _link = link_ctx
    get_tool("device_health").handler(ctx, "device health")
    assert "This device" in ctx.replies[-1]
    assert "Your phone" in ctx.replies[-1]


def test_pairing_tool_lists_sessions(monkeypatch, tmp_path) -> None:
    store, _session = _paired_store(tmp_path)
    monkeypatch.setattr(
        "peter.tools.pairing.default_store", lambda: store)
    ctx = _Ctx()
    get_tool("pairing").handler(ctx, "pairing status")
    assert "Alex's Phone" in ctx.replies[-1]
    assert "paired" in ctx.replies[-1].lower()


def test_sms_autopilot_tool_status_and_toggle(tmp_path, monkeypatch) -> None:
    from peter import sms_autopilot as _autopilot

    flag = tmp_path / "sms_autopilot.json"
    monkeypatch.setattr(_autopilot, "AUTOPILOT_FILE", str(flag))
    ctx = _Ctx()
    get_tool("sms_autopilot").handler(ctx, "sms autopilot status")
    assert "off" in ctx.replies[-1].lower()
    get_tool("sms_autopilot").handler(ctx, "turn sms autopilot on")
    assert "confirm" in ctx.replies[-1].lower()
    get_tool("sms_autopilot").handler(ctx, "turn sms autopilot on confirm")
    assert "is on" in ctx.replies[-1]
    get_tool("sms_autopilot").handler(ctx, "turn sms autopilot off")
    assert "is off" in ctx.replies[-1]
