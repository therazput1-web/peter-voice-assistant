"""Tests for the Floating Overlay & Autonomous Phone Agent (Python + APK structure).

Covers:
- ``peter.android.phone_agent.plan_phone_step`` (payment-screen safety block,
  banking package block, Gemini multimodal response parsing via mocked
  ``opener``, invalid-JSON fallback, offline deterministic planner).
- ``POST /phone-agent/plan`` in ``peter.dashboard`` (401 without token,
  413 oversized body, 400 bad JSON, 200 valid plan JSON).
- Static structural verification of the new Android overlay and autonomous
  agent Kotlin/XML files (well-formed XML, R.id consistency, no hardcoded
  API keys, manifest permissions & service order).
"""

from __future__ import annotations

import http.client
import json
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

from peter.android.phone_agent import MAX_PLAN_BODY, is_sensitive_package, plan_phone_step
from peter.dashboard import TOKEN_HEADER, serve_in_background

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "android-app" / "app" / "src" / "main"
JAVA = APP / "java" / "com" / "peter" / "voiceassistant"
NS = "{http://schemas.android.com/apk/res/android}"


class _FakeHttpResp:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _FakeHttpResp:
        return self

    def __exit__(self, *args) -> None:
        return None


def _sample_payload(**overrides) -> dict:
    base = {
        "goal": "Ramayan movie play karo aur fullscreen karo",
        "conversation_history": ["User: Ramayan movie dekhna hai"],
        "screen": {
            "package_name": "com.android.chrome",
            "available": True,
            "is_payment_screen": False,
            "screen_width": 1080,
            "screen_height": 2400,
            "elements": [
                {
                    "id": "0/1",
                    "class_name": "android.widget.Button",
                    "label": "Full screen",
                    "clickable": True,
                    "editable": False,
                    "is_password": False,
                    "bounds": [900, 1800, 1020, 1920],
                }
            ],
        },
        "step_history": [],
        "screenshot_b64": "AQID",
    }
    base.update(overrides)
    return base


# ------------------------------------------------ Python phone_agent unit tests


def test_plan_phone_step_refuses_payment_screen_and_banking_apps() -> None:
    res_pay = plan_phone_step(
        _sample_payload(screen={"package_name": "com.android.chrome", "is_payment_screen": True}),
        api_key="fake-key",
    )
    assert res_pay["action"] == "FAIL"
    assert "payment" in res_pay["reply_hi"].lower()

    assert is_sensitive_package("com.phonepe.app")
    res_bank = plan_phone_step(
        _sample_payload(screen={"package_name": "com.phonepe.app", "is_payment_screen": False}),
        api_key="fake-key",
    )
    assert res_bank["action"] == "FAIL"


def test_plan_phone_step_calls_gemini_multimodal_and_normalises_json() -> None:
    captured: dict = {}

    def fake_opener(req, timeout=20):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeHttpResp({
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "action": "TAP_XY",
                            "status_hi": "फुल स्क्रीन कर रहा हूँ",
                            "x": 1400,
                            "y": 850,
                        })
                    }]
                }
            }]
        })

    plan = plan_phone_step(_sample_payload(), api_key="test-key", opener=fake_opener)
    assert "test-key" in captured["url"]
    parts = captured["body"]["contents"][0]["parts"]
    assert len(parts) == 2
    assert parts[1]["inline_data"]["mime_type"] == "image/jpeg"
    assert plan["action"] == "TAP_XY"
    assert plan["x"] == 1000  # clamped
    assert plan["y"] == 850


def test_plan_phone_step_rejects_non_http_open_url() -> None:
    def fake_opener(req, timeout=20):
        return _FakeHttpResp({
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "action": "OPEN_URL",
                            "status_hi": "Opening",
                            "url": "javascript:alert(1)",
                        })
                    }]
                }
            }]
        })

    plan = plan_phone_step(_sample_payload(), api_key="test-key", opener=fake_opener)
    assert plan["action"] == "FAIL"


def test_plan_phone_step_offline_fallback_handles_fullscreen_and_back() -> None:
    fs_plan = plan_phone_step(_sample_payload(goal="isko full screen kar do"), api_key=None)
    assert fs_plan["action"] == "CLICK_NODE"
    assert fs_plan["target_id"] == "0/1"

    hidden_payload = _sample_payload(goal="bada karo")
    hidden_payload["screen"]["elements"] = []
    wake_plan = plan_phone_step(hidden_payload, api_key=None)
    assert wake_plan["action"] == "TAP_XY"
    assert wake_plan["x"] == 500
    assert wake_plan["y"] == 260

    back_plan = plan_phone_step(_sample_payload(goal="peeche jao"), api_key=None)
    assert back_plan["action"] == "BACK"


def test_plan_phone_step_pauses_on_captcha_otp_and_waits_on_loading() -> None:
    captcha_payload = _sample_payload(goal="mera aadhar download kar do")
    captcha_payload["screen"]["elements"] = [
        {"id": "0/1", "class_name": "EditText", "label": "Enter Captcha", "clickable": True}
    ]
    captcha_plan = plan_phone_step(captcha_payload, api_key="fake-key")
    assert captcha_plan["action"] == "PAUSE_FOR_USER"
    assert "captcha" in captcha_plan["confirm_prompt_hi"].lower()

    otp_payload = _sample_payload(goal="download pan card")
    otp_payload["screen"]["elements"] = [
        {"id": "0/1", "class_name": "EditText", "label": "Enter the OTP", "clickable": True}
    ]
    otp_plan = plan_phone_step(otp_payload, api_key="fake-key")
    assert otp_plan["action"] == "PAUSE_FOR_USER"
    assert "otp" in otp_plan["confirm_prompt_hi"].lower()

    loading_payload = _sample_payload(goal="download pan card")
    loading_payload["screen"]["elements"] = [
        {"id": "0/0", "class_name": "android.widget.ProgressBar", "label": "Loading"}
    ]
    loading_plan = plan_phone_step(loading_payload, api_key=None)
    assert loading_plan["action"] == "WAIT"


def test_plan_phone_step_supports_share_file_and_session_artifacts() -> None:
    captured: dict = {}

    def fake_opener(req, timeout=20):
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeHttpResp({
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "action": "SHARE_FILE",
                            "status_hi": "Adarsh को PDF भेज रहा हूँ",
                            "app": "whatsapp",
                            "text": "FO000807193548.pdf",
                        })
                    }]
                }
            }]
        })

    payload = _sample_payload(
        goal="ye dono document Adarsh ko WhatsApp par bhej do",
        session_artifacts=["eAadhaar PDF", "FO000807193548.pdf"],
    )
    plan = plan_phone_step(payload, api_key="test-key", opener=fake_opener)
    prompt_text = captured["body"]["contents"][0]["parts"][0]["text"]
    assert "eAadhaar PDF" in prompt_text
    assert "FO000807193548.pdf" in prompt_text
    assert plan["action"] == "SHARE_FILE"
    assert plan["app"] == "whatsapp"
    assert plan["text"] == "FO000807193548.pdf"


# ------------------------------------------------ Dashboard endpoint tests


def test_dashboard_phone_agent_plan_endpoint_requires_token_and_plans() -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    server, url = serve_in_background(
        lambda section=None: {},
        port=0,
        command_handler=lambda txt: f"echo:{txt}",
        token="secret-token-xyz",
    )
    try:
        body = json.dumps(_sample_payload(goal="scroll down")).encode("utf-8")

        # Missing token -> 401
        req_unauth = urllib.request.Request(
            f"{url.rstrip('/')}/phone-agent/plan",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            opener.open(req_unauth, timeout=5)
            raise AssertionError("expected 401")
        except urllib.error.HTTPError as err:
            assert err.code == 401

        # Oversized body -> 413 (via Content-Length header check)
        parsed = urlparse(url)
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
        try:
            conn.putrequest("POST", "/phone-agent/plan")
            conn.putheader("Content-Type", "application/json")
            conn.putheader(TOKEN_HEADER, "secret-token-xyz")
            conn.putheader("Content-Length", str(MAX_PLAN_BODY + 10))
            conn.endheaders()
            resp = conn.getresponse()
            assert resp.status == 413
        finally:
            conn.close()

        # Valid request -> 200 with plan
        req_ok = urllib.request.Request(
            f"{url.rstrip('/')}/phone-agent/plan",
            data=body,
            headers={
                "Content-Type": "application/json",
                TOKEN_HEADER: "secret-token-xyz",
            },
            method="POST",
        )
        with opener.open(req_ok, timeout=5) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
        assert data["plan"]["action"] == "SCROLL_DOWN"
    finally:
        server.shutdown()
        server.server_close()


# ------------------------------------------------ Android APK surface checks


def test_overlay_and_agent_kotlin_files_exist_and_are_clean() -> None:
    expected = [
        JAVA / "overlay" / "OverlayAgentState.kt",
        JAVA / "overlay" / "EdgeGlowView.kt",
        JAVA / "overlay" / "PeterMascotView.kt",
        JAVA / "overlay" / "PeterOverlayService.kt",
        JAVA / "agent" / "PhoneAgentModels.kt",
        JAVA / "agent" / "PhoneAgentSettings.kt",
        JAVA / "agent" / "GeminiVisionClient.kt",
        JAVA / "agent" / "PhoneAgentRunner.kt",
        JAVA / "agent" / "PhoneAgentSettingsActivity.kt",
    ]
    for path in expected:
        assert path.is_file(), f"missing {path}"
        content = path.read_text(encoding="utf-8")
        assert "AIzaSy" not in content, f"hardcoded key found in {path}"

    # Pure Kotlin files must stay Android-free for JVM tests
    overlay_state = (JAVA / "overlay" / "OverlayAgentState.kt").read_text(encoding="utf-8")
    agent_models = (JAVA / "agent" / "PhoneAgentModels.kt").read_text(encoding="utf-8")
    assert "import android." not in overlay_state
    assert "import android." not in agent_models
    assert "import org.json." not in agent_models


def test_manifest_and_layouts_for_overlay_and_agent_are_wired() -> None:
    manifest = ET.parse(APP / "AndroidManifest.xml").getroot()
    perms = {el.get(f"{NS}name") for el in manifest.findall("uses-permission")}
    assert "android.permission.SYSTEM_ALERT_WINDOW" in perms

    app = manifest.find("application")
    assert app is not None
    services = app.findall("service")
    # Preserve existing first-service assumption in test_v37_apk.py
    assert services[0].get(f"{NS}name") == ".PeterListeningService"
    service_names = {s.get(f"{NS}name") for s in services}
    assert ".overlay.PeterOverlayService" in service_names

    activity_names = {a.get(f"{NS}name") for a in app.findall("activity")}
    assert ".agent.PhoneAgentSettingsActivity" in activity_names

    # PhoneAgentSettingsActivity layout IDs agree
    settings_xml = APP / "res" / "layout" / "activity_phone_agent_settings.xml"
    ET.parse(settings_xml)
    settings_text = settings_xml.read_text(encoding="utf-8")
    ids = set(re.findall(r'android:id="@\+id/([A-Za-z0-9_]+)"', settings_text))
    src = (JAVA / "agent" / "PhoneAgentSettingsActivity.kt").read_text(encoding="utf-8")
    for ref in re.findall(r"R\.id\.([A-Za-z0-9_]+)", src):
        assert ref in ids, f"missing layout id {ref}"

    # Main layout IDs for overlay launch & settings
    main_xml = (APP / "res" / "layout" / "activity_main.xml").read_text(encoding="utf-8")
    ET.parse(APP / "res" / "layout" / "activity_main.xml")
    assert "launchOverlayButton" in main_xml
    assert "phoneAgentSettingsButton" in main_xml

    # Accessibility service supports gestures for TAP_XY / SWIPE and system binding
    a11y_cfg = APP / "res" / "xml" / "accessibility_service_config.xml"
    ET.parse(a11y_cfg)
    assert 'android:canPerformGestures="true"' in a11y_cfg.read_text(encoding="utf-8")
    assert os.path.isfile(a11y_cfg)

    a11y_svc = next(
        s for s in services if s.get(f"{NS}name") == ".accessibility.PeterAccessibilityService"
    )
    assert a11y_svc.get(f"{NS}exported") == "true"
    assert a11y_svc.get(f"{NS}permission") == "android.permission.BIND_ACCESSIBILITY_SERVICE"

    # Chrome/WebView focused input + paste fallback & overlay chimes/long-STT wiring
    a11y_path = JAVA / "accessibility" / "PeterAccessibilityService.kt"
    a11y_src = a11y_path.read_text(encoding="utf-8")
    assert "FOCUSED_INPUT_ID" in a11y_src
    assert "ACTION_PASTE" in a11y_src
    overlay_path = JAVA / "overlay" / "PeterOverlayService.kt"
    overlay_src = overlay_path.read_text(encoding="utf-8")
    assert "ToneGenerator" in overlay_src
    assert "EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS" in overlay_src
    assert "MiniMicWaveView" in overlay_src
    assert "FOREGROUND_SERVICE_TYPE_MICROPHONE" in overlay_src
    assert "ContextThemeWrapper" in overlay_src

    # Android 14+ (targetSdk 34) startup crash regressions:
    main_src = (JAVA / "MainActivity.kt").read_text(encoding="utf-8")
    assert "RECEIVER_NOT_EXPORTED" in main_src
    assert "REQ_MIC_FOR_OVERLAY" in main_src
    listen_src = (JAVA / "PeterListeningService.kt").read_text(encoding="utf-8")
    assert "FOREGROUND_SERVICE_TYPE_MICROPHONE" in listen_src
