"""Accessibility policy + phone bridge tests (Phase 5, 1D.1 / 1D.2).

The policy cases mirror
android-app/.../accessibility/AccessibilityPolicyTest.kt one for
one — the Python port must decide exactly what the Kotlin gate
decides. The bridge tests use the loopback fake phone only; no
real device is involved.
"""

from peter.android import policy
from peter.android.bridge import LoopbackPhoneBridge
from peter.android.optins import OptInStore
from peter.android.policy import (
    ActionTarget,
    ScreenElement,
    ScreenSnapshot,
    decide,
)


def _target(password=False, editable=False, payment=False, label=None):
    return ActionTarget(
        package_name="com.example.app",
        class_name="android.widget.Button",
        is_password_field=password,
        is_editable=editable,
        label=label,
        is_payment_screen=payment,
    )


ALL = frozenset(policy.ACTIONS)


def test_click_allowed_when_enabled_and_ordinary() -> None:
    assert decide("CLICK", _target(), ALL, True).allowed


def test_everything_refused_when_service_not_connected() -> None:
    assert not decide("CLICK", _target(), ALL, False).allowed


def test_action_refused_when_not_enabled() -> None:
    assert not decide("CLICK", _target(), frozenset(), True).allowed


def test_click_on_password_field_refused_even_when_enabled() -> None:
    assert not decide("CLICK", _target(password=True), ALL, True).allowed


def test_typing_into_password_field_refused() -> None:
    assert not decide(
        "TYPE_TEXT", _target(password=True, editable=True), ALL, True
    ).allowed


def test_typing_into_editable_non_password_field_allowed() -> None:
    assert decide(
        "TYPE_TEXT", _target(editable=True), ALL, True).allowed


def test_typing_into_non_editable_field_refused() -> None:
    assert not decide("TYPE_TEXT", _target(), ALL, True).allowed


def test_click_on_payment_screen_refused() -> None:
    assert not decide("CLICK", _target(payment=True), ALL, True).allowed


def test_screenshot_on_payment_screen_refused() -> None:
    assert not decide("SCREENSHOT", _target(payment=True), ALL, True).allowed


def test_going_back_off_a_payment_screen_is_allowed() -> None:
    assert decide("GLOBAL_BACK", _target(payment=True), ALL, True).allowed


def test_unknown_action_refused() -> None:
    assert not decide("PAY", _target(), ALL, True).allowed


def test_payment_heuristic_matches_and_ignores() -> None:
    assert policy.looks_like_payment("Pay now with UPI")
    assert policy.looks_like_payment("Enter your PIN")
    assert not policy.looks_like_payment("Search for a place")
    assert not policy.looks_like_payment(None)
    assert not policy.looks_like_payment("   ")


# --- snapshots: labels only, never contents ----------------------------------

def test_snapshot_describes_labels_only() -> None:
    snapshot = ScreenSnapshot(
        available=True,
        package_name="com.whatsapp",
        elements=[
            ScreenElement(
                id="0/0", package_name="com.whatsapp",
                class_name="android.widget.Button", label="Chats",
                clickable=True),
            ScreenElement(
                id="0/1", package_name="com.whatsapp",
                class_name="android.widget.EditText", label="Search",
                clickable=True, editable=True),
        ],
    )
    text = snapshot.describe()
    assert "Chats" in text
    assert "Search" in text
    assert "com.whatsapp" in text


def test_unavailable_snapshot_says_why() -> None:
    snapshot = ScreenSnapshot(
        available=False, unavailable_reason="service not connected")
    assert "not available" in snapshot.describe()
    assert "service not connected" in snapshot.describe()


def test_propose_never_suggests_pay_password_close_kill() -> None:
    snapshot = ScreenSnapshot(
        available=True, package_name="com.example.app",
        elements=[ScreenElement(
            id="0/0", package_name="com.example.app", label="Pay now",
            clickable=True)])
    for goal in ("pay for this", "type my password", "close the app",
                 "kill the app"):
        result = policy.propose_phone_actions(goal, snapshot)
        assert result["ok"] is False, goal
        assert result["proposals"] == []


def test_propose_tap_matches_visible_element() -> None:
    snapshot = ScreenSnapshot(
        available=True, package_name="com.example.launcher",
        elements=[ScreenElement(
            id="0/0", package_name="com.example.launcher",
            label="Open WhatsApp", clickable=True)])
    result = policy.propose_phone_actions("open whatsapp", snapshot)
    assert result["ok"] is True
    assert result["proposals"][0]["tool"] == "screen_control"
    assert result["proposals"][0]["args"]["target"] == "0/0"


# --- loopback bridge: describe -> act -> re-describe --------------------------

def test_loopback_bridge_tap_opens_app_and_redescribes() -> None:
    bridge = LoopbackPhoneBridge(
        screens={
            "com.example.launcher": [ScreenElement(
                id="0/0", package_name="com.example.launcher",
                label="Open WhatsApp", clickable=True)],
            "com.whatsapp": [ScreenElement(
                id="0/0", package_name="com.whatsapp",
                label="Chats", clickable=True)],
        },
        current="com.example.launcher",
        enabled_actions={"CLICK"},
    )
    assert bridge.describe().package_name == "com.example.launcher"
    result = bridge.perform("CLICK", target_id="0/0")
    assert result.ok and result.changed
    assert bridge.describe().package_name == "com.whatsapp"


def test_loopback_bridge_refuses_when_action_not_opted_in() -> None:
    bridge = LoopbackPhoneBridge(enabled_actions=set())
    result = bridge.perform("CLICK", target_id="0/0")
    assert not result.ok and not result.allowed
    assert "not enabled" in result.reason


def test_loopback_bridge_refuses_password_element() -> None:
    bridge = LoopbackPhoneBridge(
        screens={"com.example.app": [ScreenElement(
            id="0/0", package_name="com.example.app",
            label="Password", clickable=True, editable=True,
            is_password=True)]},
        current="com.example.app",
        enabled_actions={"CLICK", "TYPE_TEXT"},
    )
    assert not bridge.perform("CLICK", target_id="0/0").allowed
    assert not bridge.perform(
        "TYPE_TEXT", target_id="0/0", text="secret").allowed


def test_loopback_bridge_tap_without_change_counts_as_failed() -> None:
    bridge = LoopbackPhoneBridge(
        screens={"com.example.launcher": [ScreenElement(
            id="0/0", package_name="com.example.launcher",
            label="Open NoSuchApp", clickable=True)]},
        current="com.example.launcher",
        enabled_actions={"CLICK"},
    )
    result = bridge.perform("CLICK", target_id="0/0")
    assert not result.ok and not result.changed


def test_loopback_bridge_unknown_element_refused() -> None:
    bridge = LoopbackPhoneBridge(enabled_actions={"CLICK"})
    result = bridge.perform("CLICK", target_id="9/9")
    assert not result.ok
    assert "no element" in result.reason


def test_loopback_bridge_screenshot_needs_optin() -> None:
    bridge = LoopbackPhoneBridge(enabled_actions=set())
    assert bridge.screenshot()["ok"] is False
    bridge.set_enabled_actions({"SCREENSHOT"})
    assert bridge.screenshot()["ok"] is True


# --- opt-ins: everything defaults OFF ----------------------------------------

def test_optins_default_everything_off(tmp_path) -> None:
    store = OptInStore(str(tmp_path / "android_optins.json"))
    assert store.enabled_actions() == set()
    assert store.status()["integrations"] == {
        name: False for name in (
            "calendar", "contacts", "email", "drive",
            "google_calendar", "google_drive", "google_gmail")
    }


def test_optins_enable_disable_roundtrip(tmp_path) -> None:
    store = OptInStore(str(tmp_path / "android_optins.json"))
    assert store.set_action("CLICK", True) is True
    assert store.action_enabled("CLICK") is True
    assert store.set_action("CLICK", False) is True
    assert store.action_enabled("CLICK") is False
    assert store.set_integration("calendar", True) is True
    assert store.integration_enabled("calendar") is True


def test_optins_unknown_names_refused(tmp_path) -> None:
    store = OptInStore(str(tmp_path / "android_optins.json"))
    assert store.set_action("PAY", True) is False
    assert store.set_integration("smart_fridge", True) is False
    assert store.integration_enabled("smart_fridge") is False
