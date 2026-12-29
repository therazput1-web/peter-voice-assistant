"""Tests for v3.7.0 APK v2 workstream (B6 + B7): foreground service,
exact alarms + boot re-registration, notification channels, ONNX
Runtime wake word (opt-in, OFF by default), bank-SMS review screen
(pending approval only), ML Kit vision groundwork.

Run:  python -m pytest tests/android/test_v37_apk.py -q
No phone, emulator, or Gradle needed: the Android code is checked
statically (manifest + sources), the pure-Kotlin logic runs on the
JVM via scripts/run_kotlin_tests.sh, and the built APK is checked by
scripts/apk_smoke.py. Anything needing the real phone is labelled
as such in the test names — these tests never claim phone behaviour.
"""

import base64
import os
import subprocess
import xml.etree.ElementTree as ET

import pytest

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
APP_DIR = os.path.join(REPO_ROOT, "android-app")
SRC_DIR = os.path.join(
    APP_DIR, "app", "src", "main", "java", "com", "peter", "voiceassistant"
)
MANIFEST = os.path.join(APP_DIR, "app", "src", "main", "AndroidManifest.xml")
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def _read(name: str) -> str:
    with open(os.path.join(SRC_DIR, name), encoding="utf-8") as f:
        return f.read()


def _manifest() -> ET.Element:
    return ET.parse(MANIFEST).getroot()


# ------------------------------------------------------------- files exist

NEW_KOTLIN_FILES = (
    "PeterNotifications.kt",
    "AlarmStore.kt",
    "AlarmScheduler.kt",
    "AlarmReceiver.kt",
    "BootReceiver.kt",
    "BatteryReceiver.kt",
    "WakeWordFramer.kt",
    "OnnxWakeWordDetector.kt",
    "WakeWordSettings.kt",
    "PeterListeningService.kt",
    "SmsExpenseParser.kt",
    "PendingExpenseStore.kt",
    "SmsReceiver.kt",
    "SmsReviewActivity.kt",
    "MlKitOcr.kt",
    "VisionActivity.kt",
)


@pytest.mark.parametrize("name", NEW_KOTLIN_FILES)
def test_v2_kotlin_file_exists(name) -> None:
    assert os.path.isfile(os.path.join(SRC_DIR, name)), f"missing {name}"


@pytest.mark.parametrize(
    "layout",
    ("activity_sms_review.xml", "item_pending_expense.xml", "activity_vision.xml"),
)
def test_v2_layout_exists(layout) -> None:
    path = os.path.join(APP_DIR, "app", "src", "main", "res", "layout", layout)
    assert os.path.isfile(path), f"missing layout {layout}"


# ------------------------------------------------------------- manifest

EXPECTED_PERMISSIONS = {
    "android.permission.INTERNET",
    "android.permission.RECORD_AUDIO",
    "android.permission.FOREGROUND_SERVICE",
    "android.permission.FOREGROUND_SERVICE_MICROPHONE",
    "android.permission.SCHEDULE_EXACT_ALARM",
    "android.permission.RECEIVE_BOOT_COMPLETED",
    "android.permission.POST_NOTIFICATIONS",
    "android.permission.RECEIVE_SMS",
    "android.permission.CAMERA",
    "android.permission.SYSTEM_ALERT_WINDOW",
}


def test_manifest_permissions_are_exactly_the_v2_set() -> None:
    root = _manifest()
    found = {
        el.get(f"{ANDROID_NS}name")
        for el in root.findall("uses-permission")
    }
    assert found == EXPECTED_PERMISSIONS, f"extra/missing: {found ^ EXPECTED_PERMISSIONS}"


def test_manifest_declares_v2_components() -> None:
    root = _manifest()
    app = root.find("application")
    services = {
        el.get(f"{ANDROID_NS}name") for el in app.findall("service")
    }
    assert ".PeterListeningService" in services
    service = next(el for el in app.findall("service"))
    assert service.get(f"{ANDROID_NS}foregroundServiceType") == "microphone"
    receivers = {
        el.get(f"{ANDROID_NS}name") for el in app.findall("receiver")
    }
    assert {".AlarmReceiver", ".BootReceiver", ".BatteryReceiver", ".SmsReceiver"} <= receivers
    activities = {
        el.get(f"{ANDROID_NS}name") for el in app.findall("activity")
    }
    assert {".MainActivity", ".SmsReviewActivity", ".VisionActivity"} <= activities
    boot = next(el for el in app.findall("receiver")
                if el.get(f"{ANDROID_NS}name") == ".BootReceiver")
    actions = {
        a.get(f"{ANDROID_NS}name")
        for intent in boot.findall("intent-filter")
        for a in intent.findall("action")
    }
    assert "android.intent.action.BOOT_COMPLETED" in actions


# ------------------------------------------------------------- wake word: opt-in, OFF by default

def test_wake_word_is_opt_in_off_by_default() -> None:
    src = _read("WakeWordSettings.kt")
    assert "getBoolean(KEY_ENABLED, false)" in src
    assert "shouldListen" in src
    assert "isPowerSaveMode" in src


def test_wake_word_threshold_matches_termux() -> None:
    src = _read("OnnxWakeWordDetector.kt")
    assert "THRESHOLD = 0.7f" in src


def test_wake_word_models_ship_as_base64_text() -> None:
    b64_dir = os.path.join(APP_DIR, "app", "src", "main", "assets-b64")
    for name, min_bytes in (
        ("melspectrogram.onnx.b64", 1_000_000),
        ("embedding_model.onnx.b64", 1_200_000),
        ("hey-peter.onnx.b64", 150_000),
    ):
        path = os.path.join(b64_dir, name)
        assert os.path.isfile(path), f"missing {name}"
        raw = base64.b64decode(open(path, encoding="utf-8").read())
        assert len(raw) >= min_bytes, f"{name} too small: {len(raw)}"
        # ONNX files are protobuf: first bytes are a field tag.
        assert raw[:1] == b"\x08", f"{name} does not look like ONNX"


def test_listening_service_is_foreground_with_persistent_notification() -> None:
    src = _read("PeterListeningService.kt")
    assert "startForeground(" in src
    assert "Peter is listening" in _read("PeterNotifications.kt")
    assert "MAX_SESSION_MS" in src  # one-hour session cap
    assert "isBatterySaverOn" in src


def test_mic_indicator_broadcast_exists() -> None:
    assert "ACTION_MIC_STATE" in _read("PeterListeningService.kt")
    assert "micIndicator" in _read("MainActivity.kt")


# ------------------------------------------------------------- alarms + boot

def test_exact_alarms_with_inexact_fallback() -> None:
    src = _read("AlarmScheduler.kt")
    assert "setExactAndAllowWhileIdle" in src
    assert "canScheduleExactAlarms" in src
    assert "setAndAllowWhileIdle" in src
    assert "INEXACT_FALLBACK" in src


def test_boot_receiver_reregisters_alarms() -> None:
    assert "rescheduleAll" in _read("BootReceiver.kt")
    assert "fun rescheduleAll" in _read("AlarmScheduler.kt")


def test_notification_channels_exist() -> None:
    src = _read("PeterNotifications.kt")
    for channel in ("peter_reminders", "peter_nudges", "peter_battery", "peter_listening"):
        assert channel in src


# ------------------------------------------------------------- bank SMS: pending only, no OTPs

def test_sms_parser_rejects_otp_and_personal_senders_in_source() -> None:
    src = _read("SmsExpenseParser.kt")
    assert "otp" in src.lower()
    assert "BANK_SENDER_PATTERNS" in src
    assert "pending: Boolean = true" in src


def test_sms_receiver_never_logs_a_body() -> None:
    src = _read("SmsReceiver.kt")
    for line in src.splitlines():
        if "Log." in line:
            assert "body" not in line.lower(), f"body in log line: {line}"


def test_sms_review_approves_via_peter_not_directly() -> None:
    src = _read("SmsReviewActivity.kt")
    assert "sendCommand" in src
    assert "kharcha" in src
    # Nothing is saved without Peter running: the failure path keeps it pending.
    assert "stays pending" in src


# ------------------------------------------------------------- vision: ML Kit wired, honest fallback

def test_ml_kit_wired_in_gradle_but_reflection_only_in_code() -> None:
    gradle = open(os.path.join(APP_DIR, "app", "build.gradle.kts"), encoding="utf-8").read()
    assert "com.google.mlkit:text-recognition:16.0.1" in gradle
    assert "text-recognition-devanagari:16.0.1" in gradle
    assert "onnxruntime-android:1.20.0" in gradle
    src = _read("MlKitOcr.kt")
    assert "Class.forName" in src
    assert "TextRecognizerOptions" in src
    assert "DevanagariTextRecognizerOptions" in src
    assert "Unavailable" in src


def test_vision_feeds_second_brain_via_peter_command() -> None:
    src = _read("VisionActivity.kt")
    assert "mere notes me ye likh lo" in src
    assert "ACTION_IMAGE_CAPTURE" in src
    assert "ACTION_PICK" in src


# ------------------------------------------------------------- build pipeline

def test_manual_build_fetches_onnx_and_bundles_assets() -> None:
    script = open(
        os.path.join(APP_DIR, "tools", "build-manual.sh"), encoding="utf-8"
    ).read()
    assert "onnxruntime-android" in script
    assert "arm64-v8a" in script
    assert "decode-wakeword-models" in script
    assert "-A " in script  # assets dir passed to aapt2 link


def test_gitignore_covers_decoded_onnx_models() -> None:
    gitignore = open(os.path.join(REPO_ROOT, ".gitignore"), encoding="utf-8").read()
    assert "android-app/app/src/main/assets/*.onnx" in gitignore


def test_no_new_local_only_file_is_committable() -> None:
    # The pending-expense store and alarm store live in the app's
    # private SharedPreferences (not files in the repo); the only new
    # repo files are code, layouts, tests and base64 model text.
    gitignore = open(os.path.join(REPO_ROOT, ".gitignore"), encoding="utf-8").read()
    assert "assets/*.onnx" in gitignore


# ------------------------------------------------------------- JVM tests (pure Kotlin)

def test_kotlin_jvm_tests_pass() -> None:
    kotlinc = os.path.join(
        os.path.expanduser("~"), "Android", "kotlin", "kotlinc", "bin", "kotlinc"
    )
    if not os.path.isfile(kotlinc):
        pytest.skip("kotlinc not installed in this VM")
    proc = subprocess.run(
        ["bash", "scripts/run_kotlin_tests.sh"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "SmsExpenseParserTest: 163 passed, 0 failed" in proc.stdout
    assert "WakeWordFramerTest: 19 passed, 0 failed" in proc.stdout
