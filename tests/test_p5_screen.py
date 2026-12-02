"""Screen understanding + natural-language form fill (P4.1 P5 items 113, 114).

The LLM path is mocked throughout (a fake brain); the phone is the
loopback fake phone. No real device, no live network, no real
screenshot pixels are ever claimed as understood.
"""

from peter.android.bridge import LoopbackPhoneBridge
from peter.android.policy import ScreenElement, ScreenSnapshot
from peter.android.remote_vision import (
    RemoteVisionFrame,
    make_test_png,
    understand_frame,
    understand_screen,
)
from peter.confirm import ConfirmationManager
from peter.tools.phone_screen import _phone_screen_handler
from peter.tools.screen_control import (
    FormFillSession,
    fill_report,
    parse_form_values,
    plan_form_fill,
    _screen_control_handler,
)


class _FakeBrain:
    """A brain that answers with a fixed script (mocked LLM)."""

    def __init__(self, answer=None, fail=False):
        self._answer = answer
        self.fail = fail
        self.asked = []
        self.last_provider = "local"

    def ask(self, prompt):
        self.asked.append(prompt)
        if self.fail:
            raise RuntimeError("brain down")
        return self._answer


class _Ctx:
    """Minimal stand-in for the Assistant (say + bridge + brain)."""

    def __init__(self):
        self.replies: list[str] = []
        self.phone_bridge = None
        self.device_link = None
        self.agent_confirmed = False
        self.brain = None

    def say(self, text: str) -> None:
        self.replies.append(str(text))


def _form_screen(package="com.example.form"):
    """Synthetic form screen. The handler-level tests pass a
    permitted package (Phase 6, item 6.1 allow-list); the pure
    plan/session tests keep the default example package."""
    return ScreenSnapshot(
        available=True,
        package_name=package,
        elements=[
            ScreenElement(id="0/0", package_name=package,
                          class_name="android.widget.EditText",
                          label="Name", editable=True),
            ScreenElement(id="0/1", package_name=package,
                          class_name="android.widget.EditText",
                          label="Email", editable=True),
            ScreenElement(id="0/2", package_name=package,
                          class_name="android.widget.EditText",
                          label="Password", editable=True, is_password=True),
            ScreenElement(id="0/3", package_name=package,
                          class_name="android.widget.TextView",
                          label="City", editable=False),
            ScreenElement(id="0/4", package_name=package,
                          class_name="android.widget.Button",
                          label="Submit", clickable=True),
        ],
    )


def _form_bridge():
    return LoopbackPhoneBridge(
        screens={"com.example.form": _form_screen().elements},
        current="com.example.form",
        enabled_actions={"CLICK", "SCROLL_FORWARD", "SCROLL_BACKWARD",
                         "GLOBAL_BACK", "GLOBAL_HOME", "SCREENSHOT",
                         "TYPE_TEXT"},
    )


class _RecordingBridge(LoopbackPhoneBridge):
    """Loopback bridge that records every perform() call."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.performed = []

    def perform(self, action, target=None, target_id=None, text=None):
        self.performed.append((action, target_id, text))
        return super().perform(action, target=target,
                               target_id=target_id, text=text)


# --- item 113: LLM screen understanding -------------------------------------

def test_understand_screen_uses_ocr_and_node_tree() -> None:
    brain = _FakeBrain(
        "WhatsApp is open. The Chats list is visible with a search box.")
    result = understand_screen(_form_screen(), brain=brain)
    assert result["ok"] is True
    assert result["description"].startswith("WhatsApp is open")
    assert result["provider"] == "local"
    prompt = brain.asked[0]
    # The prompt carries the node tree (labels only) and the app.
    assert "Name" in prompt
    assert "com.example.form" in prompt
    assert "is screen par kya hai" in prompt


def test_understand_screen_without_brain_makes_no_description() -> None:
    result = understand_screen(_form_screen(), brain=None)
    assert result["ok"] is False
    assert result["description"] is None
    assert "No brain" in result["error"]
    # The node tree is still reported honestly.
    assert "Name" in (result["node_text"] or "")


def test_understand_screen_brain_returns_nothing() -> None:
    brain = _FakeBrain(answer="")
    result = understand_screen(_form_screen(), brain=brain)
    assert result["ok"] is False
    assert result["description"] is None


def test_understand_screen_brain_failure_is_not_a_description() -> None:
    brain = _FakeBrain(fail=True)
    result = understand_screen(_form_screen(), brain=brain)
    assert result["ok"] is False
    assert result["description"] is None


def test_understand_frame_feeds_ocr_and_nodes_to_brain() -> None:
    brain = _FakeBrain("The screen shows a login form.")
    frame = RemoteVisionFrame(width=8, height=8,
                              png_bytes=make_test_png(8, 8),
                              source="loopback")
    result = understand_frame(frame, snapshot=_form_screen(), brain=brain)
    assert result["ok"] is True
    assert result["description"] == "The screen shows a login form."
    assert result["width"] == 8 and result["height"] == 8
    assert "text model" in " ".join(result["limits"])
    prompt = brain.asked[0]
    assert "Name" in prompt  # node tree reached the prompt


def test_understand_frame_without_brain_reports_ocr_only() -> None:
    frame = RemoteVisionFrame(width=8, height=8,
                              png_bytes=make_test_png(8, 8),
                              source="loopback")
    result = understand_frame(frame, snapshot=_form_screen(), brain=None)
    assert result["ok"] is False
    assert result["description"] is None


def test_phone_screen_tool_answers_kya_hai_with_brain() -> None:
    ctx = _Ctx()
    ctx.phone_bridge = _form_bridge()
    ctx.brain = _FakeBrain(
        "Screen par ek form hai: Naam aur Email ke field dikh rahe hain.")
    _phone_screen_handler(ctx, "is screen par kya hai?")
    assert ctx.replies == [
        "Screen par ek form hai: Naam aur Email ke field dikh rahe hain."]
    assert "Naam" in ctx.brain.asked[0] or "Name" in ctx.brain.asked[0]


def test_phone_screen_tool_without_brain_falls_back_to_node_tree() -> None:
    ctx = _Ctx()
    ctx.phone_bridge = _form_bridge()
    _phone_screen_handler(ctx, "is screen par kya hai?")
    assert len(ctx.replies) == 1
    assert "Name" in ctx.replies[0]
    assert "Email" in ctx.replies[0]


# --- item 114: natural-language form fill -----------------------------------

def test_parse_form_values_equals_and_colon() -> None:
    assert parse_form_values(
        "ye form bharo naam=Alex, email=alex@example.com") == {
        "naam": "Alex", "email": "alex@example.com"}
    assert parse_form_values("fill this form: name: Alex; city: Example City") == {
        "name": "Alex", "city": "Example City"}


def test_parse_form_values_ignores_bare_words() -> None:
    assert parse_form_values("ye form bharo naam Alex") == {}


def test_plan_matches_fields_by_label_and_alias() -> None:
    plan = plan_form_fill(
        _form_screen(), {"naam": "Alex", "email": "alex@example.com"})
    assert plan["ok"] is True
    by_label = {f["label"]: f for f in plan["fields"]}
    assert by_label["Name"]["status"] == "ready"
    assert by_label["Name"]["value"] == "Alex"
    assert by_label["Email"]["status"] == "ready"


def test_plan_refuses_password_field() -> None:
    plan = plan_form_fill(_form_screen(), {"password": "secret123"})
    assert plan["fields"][0]["status"] == "refused"
    assert "password" in plan["fields"][0]["reason"]


def test_plan_skips_unknown_and_non_editable_fields() -> None:
    plan = plan_form_fill(
        _form_screen(), {"nickname": "Alex", "city": "Example City"})
    by_label = {f["label"]: f for f in plan["fields"]}
    assert by_label["nickname"]["status"] == "skipped"
    assert "no matching field" in by_label["nickname"]["reason"]
    assert by_label["City"]["status"] == "skipped"
    assert "not editable" in by_label["City"]["reason"]


def test_plan_refuses_payment_screen() -> None:
    snapshot = ScreenSnapshot(
        available=True, package_name="com.example.pay",
        elements=[ScreenElement(
            id="0/0", package_name="com.example.pay",
            class_name="android.widget.EditText", label="UPI ID",
            editable=True)])
    plan = plan_form_fill(snapshot, {"upi": "alex@okhdfc"})
    assert plan["ok"] is False
    assert plan["payment_screen"] is True
    assert "payment" in plan["error"].lower()


def test_plan_empty_values_is_an_error() -> None:
    plan = plan_form_fill(_form_screen(), {})
    assert plan["ok"] is False


def test_form_fill_session_right_nonce_fills_field() -> None:
    bridge = _RecordingBridge(
        screens={"com.example.form": _form_screen().elements},
        current="com.example.form",
        enabled_actions={"TYPE_TEXT"},
    )
    plan = plan_form_fill(_form_screen(),
                          {"naam": "Alex", "email": "alex@example.com"})
    session = FormFillSession(bridge, plan)
    first = session.start()
    assert first["done"] is False
    assert first["field"] == "Name"
    second = session.confirm(f"yes {first['nonce']}")
    assert second["field_result"] == "filled"
    assert second["field"] == "Email"
    last = session.confirm(f"yes {second['nonce']}")
    assert last["done"] is True
    assert last["filled"] == ["Name", "Email"]
    assert last["skipped"] == []
    assert "Filled: Name, Email" in last["report"]
    assert bridge.performed == [
        ("TYPE_TEXT", "0/0", "Alex"),
        ("TYPE_TEXT", "0/1", "alex@example.com"),
    ]


def test_form_fill_session_wrong_nonce_skips_field_and_types_nothing() -> None:
    bridge = _RecordingBridge(
        screens={"com.example.form": _form_screen().elements},
        current="com.example.form",
        enabled_actions={"TYPE_TEXT"},
    )
    plan = plan_form_fill(_form_screen(), {"naam": "Alex"})
    session = FormFillSession(bridge, plan)
    first = session.start()
    wrong = "0000" if first["nonce"] != "0000" else "9999"
    result = session.confirm(f"yes {wrong}")
    assert result["done"] is True
    assert result["filled"] == []
    assert result["skipped"] == [("Name", "not confirmed — skipped")]
    assert bridge.performed == []


def test_form_fill_session_bare_yes_skips_field() -> None:
    bridge = _RecordingBridge(
        screens={"com.example.form": _form_screen().elements},
        current="com.example.form",
        enabled_actions={"TYPE_TEXT"},
    )
    plan = plan_form_fill(_form_screen(), {"naam": "Alex"})
    session = FormFillSession(bridge, plan)
    session.start()
    result = session.confirm("yes")
    assert result["filled"] == []
    assert bridge.performed == []


def test_form_fill_session_reports_skipped_and_refused() -> None:
    bridge = _RecordingBridge(
        screens={"com.example.form": _form_screen().elements},
        current="com.example.form",
        enabled_actions={"TYPE_TEXT"},
    )
    plan = plan_form_fill(
        _form_screen(),
        {"naam": "Alex", "password": "secret123", "nickname": "Alex"})
    session = FormFillSession(bridge, plan)
    first = session.start()
    result = session.confirm(f"yes {first['nonce']}")
    assert result["done"] is True
    assert result["filled"] == ["Name"]
    skipped_labels = [label for label, _ in result["skipped"]]
    assert "Password" in skipped_labels
    assert "nickname" in skipped_labels
    assert "Filled: Name." in result["report"]
    assert "Refused: Password" in result["report"]


def test_form_fill_session_cancel_skips_field() -> None:
    bridge = _RecordingBridge(
        screens={"com.example.form": _form_screen().elements},
        current="com.example.form",
        enabled_actions={"TYPE_TEXT"},
    )
    plan = plan_form_fill(_form_screen(), {"naam": "Alex"})
    session = FormFillSession(bridge, plan)
    session.start()
    result = session.cancel("no")
    assert result["done"] is True
    assert result["filled"] == []
    assert bridge.performed == []


def test_fill_report_text() -> None:
    plan = plan_form_fill(_form_screen(), {"naam": "Alex"})
    report = fill_report(plan, ["Name"], [("Email", "no matching field")])
    assert report == "Filled: Name. Skipped: Email (no matching field)."


def test_tool_form_fill_without_confirm_types_nothing() -> None:
    bridge = _RecordingBridge(
        screens={"com.whatsapp": _form_screen("com.whatsapp").elements},
        current="com.whatsapp",
        enabled_actions={"TYPE_TEXT"},
    )
    ctx = _Ctx()
    ctx.phone_bridge = bridge
    _screen_control_handler(
        ctx, "ye form bharo naam=Alex, email=alex@example.com")
    assert bridge.performed == []
    assert "confirm" in ctx.replies[0].lower()
    assert "Name" in ctx.replies[0]


def test_tool_form_fill_with_confirm_fills_and_reports() -> None:
    bridge = _RecordingBridge(
        screens={"com.whatsapp": _form_screen("com.whatsapp").elements},
        current="com.whatsapp",
        enabled_actions={"TYPE_TEXT"},
    )
    ctx = _Ctx()
    ctx.phone_bridge = bridge
    _screen_control_handler(
        ctx, "ye form bharo naam=Alex, email=alex@example.com confirm")
    assert bridge.performed == [
        ("TYPE_TEXT", "0/0", "Alex"),
        ("TYPE_TEXT", "0/1", "alex@example.com"),
    ]
    assert "Filled: Name, Email." in ctx.replies[0]


def test_tool_form_fill_refuses_password_even_with_confirm() -> None:
    bridge = _RecordingBridge(
        screens={"com.whatsapp": _form_screen("com.whatsapp").elements},
        current="com.whatsapp",
        enabled_actions={"TYPE_TEXT"},
    )
    ctx = _Ctx()
    ctx.phone_bridge = bridge
    _screen_control_handler(ctx, "ye form bharo password=secret123 confirm")
    assert bridge.performed == []
    assert "Refused" in ctx.replies[0] or "Nothing" in ctx.replies[0]


def test_tool_form_fill_uses_supplied_manager() -> None:
    manager = ConfirmationManager()
    bridge = _form_bridge()
    plan = plan_form_fill(_form_screen(), {"naam": "Alex"})
    session = FormFillSession(bridge, plan, manager=manager)
    assert session.manager is manager
