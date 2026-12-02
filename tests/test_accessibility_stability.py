"""Accessibility stability tests (Phase 6, item 6.1).

Covers the hardening of the Android Accessibility app-control
path: the per-app allow-list, service-off / timeout / malformed
UI handling, stale UI trees, and bounded retry-then-give-up.
Everything runs against the loopback fake phone, stub bridges,
or a fake paired channel — no real device is involved, and no
test claims a real-device result.
"""

from peter.android.app_control import AccessibilityController
from peter.android.bridge import (
    ActionResult,
    LoopbackPhoneBridge,
    PairedChannelBridge,
    PhoneBridge,
    snapshot_from_payload,
)
from peter.android.policy import (
    MAX_LABEL_LENGTH,
    MAX_SNAPSHOT_NODES,
    PERMITTED_APPS,
    ActionTarget,
    ScreenElement,
    ScreenSnapshot,
    decide,
    describe_permitted_apps,
    is_permitted_package,
)
from peter.tools import get_tool

ALL = frozenset(
    ("CLICK", "SCROLL_FORWARD", "SCROLL_BACKWARD", "TYPE_TEXT",
     "GLOBAL_BACK", "GLOBAL_HOME", "SCREENSHOT")
)
WHATSAPP = "com.whatsapp"


def _target(package=WHATSAPP, **kwargs):
    return ActionTarget(package_name=package, **kwargs)


def _launcher_bridge(**kwargs):
    """Loopback phone: launcher with Open WhatsApp/Maps/YouTube + those apps."""
    screens = {
        "com.example.launcher": [
            ScreenElement(id="0/0", package_name="com.example.launcher",
                          label="Open WhatsApp", clickable=True),
            ScreenElement(id="0/1", package_name="com.example.launcher",
                          label="Open Maps", clickable=True),
            ScreenElement(id="0/2", package_name="com.example.launcher",
                          label="Open YouTube", clickable=True),
        ],
        WHATSAPP: [ScreenElement(id="0/0", package_name=WHATSAPP,
                                 label="Chats", clickable=True)],
        "com.google.android.apps.maps": [
            ScreenElement(id="0/0",
                          package_name="com.google.android.apps.maps",
                          label="Search here", clickable=True)],
        "com.google.android.youtube": [
            ScreenElement(id="0/0",
                          package_name="com.google.android.youtube",
                          label="Home", clickable=True)],
    }
    kwargs.setdefault("screens", screens)
    kwargs.setdefault("enabled_actions", set(ALL))
    return LoopbackPhoneBridge(**kwargs)


# --- allow-list: policy gate -------------------------------------------------

def test_permitted_apps_are_whatsapp_maps_youtube() -> None:
    assert set(PERMITTED_APPS) == {
        "com.whatsapp",
        "com.google.android.apps.maps",
        "com.google.android.youtube",
    }
    assert is_permitted_package("com.whatsapp")
    assert is_permitted_package("com.google.android.youtube")
    assert not is_permitted_package("com.evil.app")
    assert not is_permitted_package("")
    assert not is_permitted_package(None)
    named = describe_permitted_apps()
    assert "WhatsApp" in named and "Google Maps" in named
    assert "YouTube" in named


def test_decide_enforces_allow_list_when_given() -> None:
    allowed = frozenset(PERMITTED_APPS)
    assert decide("CLICK", _target(), ALL, True,
                  allowed_packages=allowed).allowed
    refused = decide("CLICK", _target("com.evil.app"), ALL, True,
                     allowed_packages=allowed)
    assert not refused.allowed
    assert "not a permitted app" in refused.reason
    assert "com.evil.app" in refused.reason


def test_decide_leaving_actions_exempt_from_allow_list() -> None:
    allowed = frozenset(PERMITTED_APPS)
    for action in ("GLOBAL_BACK", "GLOBAL_HOME"):
        assert decide(action, _target("com.evil.app"), ALL, True,
                      allowed_packages=allowed).allowed


def test_decide_without_allow_list_is_unchanged() -> None:
    # No allow-list passed: historical behaviour, any package allowed.
    assert decide("CLICK", _target("com.example.app"), ALL, True).allowed


def test_loopback_bridge_allow_list_refuses_unlisted_app() -> None:
    # Bridge-level enforcement is blunt: it checks the element's own
    # package, so even an "Open WhatsApp" tap on the launcher is
    # refused here — resolving the *destination* app is the
    # controller's job (test_controller_act_success_and_optin_preserved
    # covers the tap succeeding through the controller).
    bridge = _launcher_bridge(allowed_packages={WHATSAPP})
    refused = bridge.perform("CLICK", target_id="0/0")
    assert not refused.ok and not refused.allowed
    assert "not a permitted app" in refused.reason
    bridge2 = LoopbackPhoneBridge(
        screens={"com.evil.app": [ScreenElement(
            id="0/0", package_name="com.evil.app", label="Do it",
            clickable=True)]},
        current="com.evil.app",
        enabled_actions={"CLICK"},
        allowed_packages={WHATSAPP},
    )
    refused = bridge2.perform("CLICK", target_id="0/0")
    assert not refused.ok and not refused.allowed
    assert "not a permitted app" in refused.reason


# --- service off: the missing grant, not a missing element -------------------

def test_loopback_perform_when_service_off_names_the_service() -> None:
    bridge = _launcher_bridge(service_connected=False)
    result = bridge.perform("CLICK", target_id="0/0")
    assert not result.ok and not result.allowed
    assert "not connected" in result.reason
    assert "no element" not in result.reason
    assert bridge.describe().available is False


def test_controller_reports_service_off_for_act_and_open_app() -> None:
    controller = AccessibilityController(
        _launcher_bridge(service_connected=False))
    acted = controller.act("CLICK", target_id="0/0")
    assert not acted.ok and "not connected" in acted.reason
    opened = controller.open_app(WHATSAPP)
    assert not opened.ok and "not connected" in opened.reason


# --- malformed UI responses ---------------------------------------------------

def test_snapshot_from_payload_rejects_non_bool_available() -> None:
    snapshot = snapshot_from_payload({"available": "yes", "elements": []})
    assert snapshot.available is False
    assert "malformed snapshot" in snapshot.unavailable_reason
    snapshot = snapshot_from_payload({"elements": []})
    assert snapshot.available is False
    assert "malformed snapshot" in snapshot.unavailable_reason
    snapshot = snapshot_from_payload("not a dict")  # type: ignore[arg-type]
    assert snapshot.available is False
    assert "malformed snapshot" in snapshot.unavailable_reason


def test_snapshot_from_payload_caps_elements_and_labels() -> None:
    payload = {
        "available": True,
        "package_name": WHATSAPP,
        "elements": [
            {"id": f"0/{i}", "package_name": WHATSAPP,
             "label": "x" * 250, "clickable": True}
            for i in range(MAX_SNAPSHOT_NODES + 50)
        ],
    }
    snapshot = snapshot_from_payload(payload)
    assert len(snapshot.elements) == MAX_SNAPSHOT_NODES
    assert len(snapshot.elements[0].label) == MAX_LABEL_LENGTH


def test_snapshot_from_payload_skips_bad_elements() -> None:
    payload = {
        "available": True,
        "package_name": WHATSAPP,
        "elements": [
            "not a dict",
            {"package_name": WHATSAPP, "label": "no id"},
            {"id": 123, "package_name": WHATSAPP, "label": "numeric id"},
            {"id": "  ", "package_name": WHATSAPP, "label": "blank id"},
            {"id": "0/0", "package_name": WHATSAPP, "label": "Good",
             "bounds": [0, 0, "wide", 10]},
            {"id": "0/1", "package_name": WHATSAPP, "label": "Also good",
             "bounds": [0, 0, 10, 20]},
        ],
    }
    snapshot = snapshot_from_payload(payload)
    assert [el.id for el in snapshot.elements] == ["0/0", "0/1"]
    assert snapshot.elements[0].bounds is None
    assert snapshot.elements[1].bounds == (0, 0, 10, 20)


# --- paired channel: timeouts and malformed replies ----------------------------

class _FakeChannel:
    """Stand-in for SecureChannel: raises or answers on demand."""

    def __init__(self, behaviour):
        self.closed = False
        self.behaviour = behaviour
        self.sent: list[tuple[str, dict]] = []

    def send_message(self, msg_type, payload):
        self.sent.append((msg_type, payload))
        return "fake-id"

    def recv_message(self):
        if self.behaviour == "timeout":
            raise TimeoutError("timed out")
        return self.behaviour


def test_paired_bridge_timeout_is_named_not_generic() -> None:
    bridge = PairedChannelBridge(
        _FakeChannel("timeout"), enabled_actions={"CLICK"})
    snapshot = bridge.describe()
    assert snapshot.available is False
    assert "did not reply" in snapshot.unavailable_reason
    assert "timeout" in snapshot.unavailable_reason
    result = bridge.perform("CLICK", target_id="0/0")
    assert not result.ok
    assert "did not reply" in result.reason
    shot = bridge.screenshot()
    assert shot["ok"] is False
    assert "did not reply" in shot["reason"]


def test_paired_bridge_malformed_reply_fails_closed() -> None:
    bridge = PairedChannelBridge(_FakeChannel({
        "type": "phone.describe.reply",
        "payload": {"available": "yes", "elements": []},
    }))
    snapshot = bridge.describe()
    assert snapshot.available is False
    assert "malformed snapshot" in snapshot.unavailable_reason


def test_paired_bridge_wrong_reply_type_fails_closed() -> None:
    bridge = PairedChannelBridge(_FakeChannel({
        "type": "phone.something-else.reply", "payload": {},
    }))
    snapshot = bridge.describe()
    assert snapshot.available is False
    assert "unexpected reply type" in snapshot.unavailable_reason


def test_paired_bridge_gate_refuses_before_sending() -> None:
    channel = _FakeChannel({
        "type": "phone.act.reply",
        "payload": {"ok": True, "allowed": True, "changed": True},
    })
    bridge = PairedChannelBridge(
        channel, enabled_actions={"CLICK"},
        allowed_packages={WHATSAPP})
    result = bridge.perform(
        "CLICK", target=_target("com.evil.app"))
    assert not result.ok and not result.allowed
    assert "not a permitted app" in result.reason
    assert channel.sent == []


# --- controller: bounded retries, stale trees, no silent success --------------

class _NoChangeBridge(PhoneBridge):
    """Accepts every action but the screen never changes."""

    def __init__(self):
        self.performs = 0
        self.describes = 0

    @property
    def connected(self) -> bool:
        return True

    def enabled_actions(self) -> set[str]:
        return set(ALL)

    def describe(self) -> ScreenSnapshot:
        self.describes += 1
        return ScreenSnapshot(
            available=True, package_name=WHATSAPP,
            elements=[ScreenElement(
                id="0/0", package_name=WHATSAPP, label="Chats",
                clickable=True)])

    def perform(self, action, target=None, target_id=None,
                text=None) -> ActionResult:
        self.performs += 1
        return ActionResult(ok=True, allowed=True, reason="accepted",
                            changed=False, target=target_id)

    def screenshot(self) -> dict:
        return {"ok": True, "allowed": True, "reason": "ok"}


class _RefusingBridge(_NoChangeBridge):
    """Every action is refused by the policy gate."""

    def perform(self, action, target=None, target_id=None,
                text=None) -> ActionResult:
        self.performs += 1
        return ActionResult(ok=False, allowed=False,
                            reason="Action CLICK is not enabled",
                            target=target_id)


def test_controller_retry_then_give_up_counts_attempts() -> None:
    bridge = _NoChangeBridge()
    controller = AccessibilityController(bridge, max_attempts=3)
    result = controller.act("CLICK", target_id="0/0")
    assert not result.ok
    assert result.attempts == 3
    assert bridge.performs == 3
    assert "tried 3 times" in result.reason
    assert "did not change" in result.reason
    assert "assumed done" in result.reason


def test_controller_never_retries_a_policy_refusal() -> None:
    bridge = _RefusingBridge()
    controller = AccessibilityController(bridge, max_attempts=3)
    result = controller.act("CLICK", target_id="0/0")
    assert not result.ok and not result.allowed
    assert result.attempts == 1
    assert bridge.performs == 1


def test_controller_stale_element_fails_with_rescribe_advice() -> None:
    controller = AccessibilityController(_launcher_bridge())
    result = controller.act("CLICK", target_id="9/9")
    assert not result.ok
    assert result.attempts == 3
    assert "no longer on the screen" in result.reason
    assert "describe the screen again" in result.reason


def test_controller_act_success_and_optin_preserved() -> None:
    controller = AccessibilityController(_launcher_bridge())
    result = controller.act("CLICK", target_id="0/0")
    assert result.ok and result.changed
    assert result.attempts == 1
    assert result.package_name == WHATSAPP

    locked = AccessibilityController(
        _launcher_bridge(enabled_actions=set()))
    refused = locked.act("CLICK", target_id="0/0")
    assert not refused.ok and not refused.allowed
    assert "not enabled" in refused.reason


def test_controller_act_refuses_empty_type_text() -> None:
    controller = AccessibilityController(_launcher_bridge())
    result = controller.act("TYPE_TEXT", target_id="0/0", text="")
    assert not result.ok
    assert result.attempts == 0
    assert "nothing to type" in result.reason


def test_controller_perform_adapter_is_bridge_shaped() -> None:
    controller = AccessibilityController(_launcher_bridge())
    result = controller.perform("CLICK", target_id="0/0")
    assert isinstance(result, ActionResult)
    assert result.ok and result.changed and result.target == "0/0"


def test_controller_act_refuses_unlisted_app() -> None:
    bridge = LoopbackPhoneBridge(
        screens={"com.evil.app": [ScreenElement(
            id="0/0", package_name="com.evil.app", label="Do it",
            clickable=True)]},
        current="com.evil.app",
        enabled_actions={"CLICK"},
    )
    result = AccessibilityController(bridge).act("CLICK", target_id="0/0")
    assert not result.ok and not result.allowed
    assert "not a permitted app" in result.reason
    assert "WhatsApp" in result.reason


def test_controller_open_unknown_app_name_is_refused() -> None:
    bridge = LoopbackPhoneBridge(
        screens={"com.example.launcher": [ScreenElement(
            id="0/0", package_name="com.example.launcher",
            label="Open NoSuchApp", clickable=True)]},
        current="com.example.launcher",
        enabled_actions={"CLICK"},
    )
    result = AccessibilityController(bridge).act("CLICK", target_id="0/0")
    assert not result.ok and not result.allowed
    assert "NoSuchApp" in result.reason
    assert "only opens permitted apps" in result.reason


# --- controller: open_app -------------------------------------------------------

def test_controller_open_app_success() -> None:
    controller = AccessibilityController(_launcher_bridge())
    result = controller.open_app(WHATSAPP)
    assert result.ok and result.changed
    assert result.package_name == WHATSAPP
    assert "foreground" in result.reason


def test_controller_open_app_already_foreground() -> None:
    bridge = _launcher_bridge(current=WHATSAPP)
    result = AccessibilityController(bridge).open_app(WHATSAPP)
    assert result.ok and not result.changed
    assert result.attempts == 0
    assert "already in the foreground" in result.reason


def test_controller_open_app_not_installed_is_not_success() -> None:
    bridge = LoopbackPhoneBridge(
        screens={"com.example.launcher": [ScreenElement(
            id="0/0", package_name="com.example.launcher",
            label="Open WhatsApp", clickable=True)]},
        current="com.example.launcher",
        enabled_actions={"CLICK"},
    )
    result = AccessibilityController(bridge).open_app(WHATSAPP)
    assert not result.ok
    assert "may not be installed" in result.reason
    assert "could not open WhatsApp" in result.reason


def test_controller_open_app_refuses_unlisted_package() -> None:
    controller = AccessibilityController(_launcher_bridge())
    result = controller.open_app("com.evil.app")
    assert not result.ok and not result.allowed
    assert "not a permitted app" in result.reason
    assert result.attempts == 0


def test_controller_open_app_no_launcher_element() -> None:
    bridge = LoopbackPhoneBridge(
        screens={"com.example.launcher": [ScreenElement(
            id="0/0", package_name="com.example.launcher",
            label="12:00", clickable=False)]},
        current="com.example.launcher",
        enabled_actions={"CLICK"},
    )
    result = AccessibilityController(bridge).open_app(WHATSAPP)
    assert not result.ok
    assert "no way to open WhatsApp" in result.reason


# --- tool handler: allow-list enforced where the user drives it ----------------

class _Ctx:
    """Minimal stand-in for the Assistant (say + phone bridge)."""

    def __init__(self, bridge):
        self.replies: list[str] = []
        self.phone_bridge = bridge
        self.agent_confirmed = False

    def say(self, text: str) -> None:
        self.replies.append(str(text))


def test_tool_tap_on_unlisted_app_is_refused() -> None:
    bridge = LoopbackPhoneBridge(
        screens={"com.evil.app": [ScreenElement(
            id="0/0", package_name="com.evil.app", label="Do it",
            clickable=True)]},
        current="com.evil.app",
        enabled_actions={"CLICK"},
    )
    ctx = _Ctx(bridge)
    get_tool("screen_control").handler(ctx, "tap on my phone 0/0")
    assert "not a permitted app" in ctx.replies[-1]
    assert "Done on your phone" not in ctx.replies[-1]


def test_tool_scroll_on_unlisted_app_is_refused() -> None:
    bridge = LoopbackPhoneBridge(
        screens={"com.evil.app": [ScreenElement(
            id="0/0", package_name="com.evil.app", label="Feed",
            clickable=True)]},
        current="com.evil.app",
        enabled_actions={"SCROLL_FORWARD"},
    )
    ctx = _Ctx(bridge)
    get_tool("screen_control").handler(ctx, "scroll down on my phone")
    assert "not a permitted app" in ctx.replies[-1]
    assert "Done on your phone" not in ctx.replies[-1]


def test_tool_go_back_off_unlisted_app_still_works() -> None:
    bridge = LoopbackPhoneBridge(
        screens={"com.evil.app": [ScreenElement(
            id="0/0", package_name="com.evil.app", label="Feed",
            clickable=True)]},
        current="com.evil.app",
        enabled_actions={"GLOBAL_BACK"},
    )
    ctx = _Ctx(bridge)
    get_tool("screen_control").handler(ctx, "go back on my phone")
    assert "Done on your phone" in ctx.replies[-1]
