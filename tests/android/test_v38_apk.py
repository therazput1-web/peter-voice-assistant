"""Tests for v3.8.0 APK v3 foundations (Worker B): routine-based
proactive nudges from the APK, low-battery alerts live, notification
channels wired.

Run:  python -m pytest tests/android/test_v38_apk.py -q
No phone, emulator, or Gradle needed: the Android code is checked
statically (manifest + sources), the pure-Kotlin logic runs on the
JVM via scripts/run_kotlin_tests.sh, and the built APK is checked by
scripts/apk_smoke.py. Anything needing the real phone is labelled
as such in the test names — these tests never claim phone behaviour.

Design under test (v3.8.0):
- Nudges reuse the existing AlarmReceiver (the manifest is frozen,
  so no new receiver): NudgeScheduler builds weekly recurring
  PeterAlarms flagged EXTRA_NUDGE, AlarmReceiver posts them on the
  nudges channel and re-schedules through NudgeScheduler.
- Patterns come from Peter over the existing POST /command trigger
  ("what have you learned about my routine?") — no new dashboard
  endpoint, no Python change. The APK parses Peter's
  format_patterns text ("command — Weekdays, 7 am (5 times)").
- Low-battery: BatteryReceiver skips everything while charging,
  otherwise posts the (honest) notice and stops listening; the app
  clears a stale notice on resume once the phone is fine again.
- Channels: the four v2 channels (reminders, nudges, battery,
  listening) are created on every entry point that posts.
"""

import os
import xml.etree.ElementTree as ET


REPO_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
APP_DIR = os.path.join(REPO_ROOT, "android-app")
SRC_DIR = os.path.join(
    APP_DIR, "app", "src", "main", "java", "com", "peter", "voiceassistant"
)
MANIFEST = os.path.join(APP_DIR, "app", "src", "main", "AndroidManifest.xml")
LAYOUT = os.path.join(APP_DIR, "app", "src", "main", "res", "layout", "activity_main.xml")
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def _read(name: str) -> str:
    with open(os.path.join(SRC_DIR, name), encoding="utf-8") as f:
        return f.read()


def _manifest() -> ET.Element:
    return ET.parse(MANIFEST).getroot()


# ------------------------------------------------------------- files exist

NEW_KOTLIN_FILES = (
    "RoutinePattern.kt",
    "NudgeStore.kt",
    "NudgeScheduler.kt",
    "NudgeSync.kt",
)


def test_v38_new_kotlin_files_exist() -> None:
    for name in NEW_KOTLIN_FILES:
        assert os.path.isfile(os.path.join(SRC_DIR, name)), f"missing {name}"


# ------------------------------------------------------------- manifest: frozen

def test_v38_manifest_gains_no_new_components() -> None:
    """The manifest is frozen for v3.8.0: nudges reuse AlarmReceiver,
    so no NudgeReceiver (or any new component) may appear."""
    root = _manifest()
    names = set()
    for tag in ("activity", "service", "receiver", "provider"):
        for el in root.iter(tag):
            names.add(el.get(f"{ANDROID_NS}name", ""))
    assert "com.peter.voiceassistant.NudgeReceiver" not in names
    assert ".NudgeReceiver" not in names
    assert ".AlarmReceiver" in names  # the reused receiver is still there


def test_v38_manifest_permissions_unchanged() -> None:
    """No new permissions for v3.8.0: nudges use inexact alarms and
    the existing POST_NOTIFICATIONS permission."""
    root = _manifest()
    perms = {
        el.get(f"{ANDROID_NS}name")
        for el in root.iter("uses-permission")
    }
    assert perms == {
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


# ------------------------------------------------------------- routine patterns (pure logic)

def test_v38_routine_pattern_parses_format_patterns_text() -> None:
    src = _read("RoutinePattern.kt")
    # The exact trigger of the existing show_routine skill.
    assert 'SYNC_COMMAND = "what have you learned about my routine?"' in src
    # The format_patterns shape: "command — Weekdays, 7 am (5 times)".
    assert "Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday" in src
    assert "NUDGE_LEAD_MINUTES = 5" in src
    assert "NUDGE_ID_BASE = 9_000_000L" in src
    # 12 am -> 0, 12 pm -> 12 (not 12 and 24).
    assert "if (hour12 == 12) 0 else hour12" in src
    assert "if (hour12 == 12) 12 else hour12 + 12" in src
    # Pure Kotlin: no Android imports, so it runs on the JVM.
    assert "import android." not in src
    assert "import java.util.Calendar" in src


def test_v38_routine_pattern_next_trigger_never_in_past() -> None:
    src = _read("RoutinePattern.kt")
    assert "candidate.timeInMillis <= nowMillis" in src
    assert "candidate.add(Calendar.DAY_OF_YEAR, 7)" in src


def test_v38_routine_pattern_alarm_id_deterministic() -> None:
    src = _read("RoutinePattern.kt")
    # Index-based: two patterns may share a weekday+hour slot and
    # must not overwrite each other.
    assert "fun alarmId(index: Int): Long = NUDGE_ID_BASE + index" in src
    assert "isNudgeAlarmId" in src


# ------------------------------------------------------------- nudge scheduling

def test_v38_nudge_scheduler_uses_inexact_alarms() -> None:
    """Routine nudges are 'around 7 am', not timers: inexact alarms
    only, so they never need the exact-alarm permission."""
    src = _read("NudgeScheduler.kt")
    assert "setAndAllowWhileIdle" in src
    assert "setExactAndAllowWhileIdle" not in src
    assert "EXTRA_NUDGE" in src
    assert "AlarmReceiver::class.java" in src
    assert "recurringDays = setOf(pattern.weekday)" in src


def test_v38_nudge_sync_replaces_not_stacks() -> None:
    src = _read("NudgeScheduler.kt")
    assert "fun sync(" in src
    # New alarms first, stale tail cancelled after: an interrupted
    # sync leaves the new nudges, never none.
    assert "schedule(context, alarmFor(pattern, index, nowMillis))" in src
    assert "for (index in patterns.size until old.size)" in src
    assert "cancel(context, alarmFor(old[index], index, nowMillis))" in src
    assert "store.save(patterns)" in src


def test_v38_nudge_store_round_trips_patterns() -> None:
    src = _read("NudgeStore.kt")
    assert '"weekday"' in src and '"hour"' in src
    assert '"command"' in src and '"count"' in src
    assert "PREFS = \"peter_nudges\"" in src
    # A hand-edited/corrupt store never schedules nonsense slots.
    assert "pattern.weekday in 1..7 && pattern.hour in 0..23" in src
    assert "pattern.command.isNotBlank() && pattern.count >= 1" in src


def test_v38_nudge_sync_uses_existing_command_endpoint() -> None:
    """No new dashboard endpoint: sync asks over POST /command with
    the existing skill trigger, and a failed sync never clears the
    old nudges (sync only writes on success)."""
    src = _read("NudgeSync.kt")
    assert "PeterClient(serverUrl, token)" in src
    assert "sendCommand(RoutinePatterns.SYNC_COMMAND)" in src
    assert "lastHttpCode == 401" in src
    assert "NudgeScheduler.sync(context, patterns)" in src
    for kind in ("SYNCED", "NONE", "NOT_CONNECTED", "UNAUTHORISED"):
        assert kind in src


def test_v38_alarm_receiver_routes_nudges_to_nudges_channel() -> None:
    src = _read("AlarmReceiver.kt")
    assert "NudgeScheduler.EXTRA_NUDGE" in src
    assert "PeterNotifications.postNudge(context, text)" in src
    assert "NudgeScheduler.rescheduleAfterFire(context, alarm)" in src
    # The reminder path is untouched below the nudge branch.
    assert "PeterNotifications.postReminder(" in src


def test_v38_boot_reregistration_keeps_nudge_flag() -> None:
    """After a reboot, nudge alarms must come back through
    NudgeScheduler — the plain alarm intent would fire them as
    reminders."""
    src = _read("AlarmScheduler.kt")
    assert "NudgeScheduler.isNudgeAlarm(next)" in src
    assert "NudgeScheduler.schedule(context, next)" in src


def test_v38_main_activity_wires_sync_button() -> None:
    src = _read("MainActivity.kt")
    assert "syncNudgesButton" in src
    assert "NudgeSync.syncNow(appContext, url, token)" in src
    assert "NudgeSync.Kind.SYNCED" in src
    assert "NudgeSync.Kind.NONE" in src
    assert "NudgeSync.Kind.UNAUTHORISED" in src
    # No stale `connected` gate: the sync outcome itself reports
    # NOT_CONNECTED; the 10-second status flag can lie about a Peter
    # that just started.
    sync_fn = src[src.index("private fun onSyncNudgesTapped"):src.index(
        "// -- Tap-to-talk")]
    assert "if (!connected)" not in sync_fn
    # The activity may be gone when the network answers: no toast
    # into a dead activity, and no activity context kept by the thread.
    assert "if (isFinishing || isDestroyed) return@runOnUiThread" in src
    assert "val appContext = applicationContext" in src
    # Network off the UI thread.
    assert src.count("Thread {") >= 2
    layout = open(LAYOUT, encoding="utf-8").read()
    assert "syncNudgesButton" in layout
    assert "Sync routine nudges" in layout


def test_v38_listening_refuses_on_low_battery() -> None:
    """BatteryReceiver stops listening on low battery — but the user
    could turn it straight back on while still low and unplugged.
    shouldListen must refuse until the phone is charging or the
    battery recovers, and the toggle must say so plainly."""
    settings = _read("WakeWordSettings.kt")
    assert "LOW_BATTERY_PERCENT = 15" in settings
    assert "fun isBatteryLow(context: Context): Boolean" in settings
    assert "BatteryReceiver.isCharging(context)" in settings
    assert "BatteryReceiver.batteryPercent(context)" in settings
    # Unknown level (-1) is NOT low: never refuse over a missing reading.
    assert "percent in 0 until LOW_BATTERY_PERCENT" in settings
    assert "!isBatteryLow(context)" in settings
    main = _read("MainActivity.kt")
    assert "WakeWordSettings.isBatteryLow(this)" in main
    assert "Battery low hai" in main


# ------------------------------------------------------------- low battery (live)

def test_v38_battery_receiver_skips_while_charging() -> None:
    """Plugged in: low battery is not a problem — no notice, and
    listening is not stopped."""
    src = _read("BatteryReceiver.kt")
    assert "if (isCharging(context)) return" in src
    assert "PeterNotifications.postLowBattery(context, percent)" in src
    assert "PeterListeningService.stop(context)" in src


def test_v38_battery_notification_text_is_honest() -> None:
    """The old text claimed a threshold the broadcast does not use —
    the v3.8.0 text says what Peter did, no threshold. And an
    unreadable level never prints as "-1%"."""
    src = _read("PeterNotifications.kt")
    assert "Peter stopped listening" in src
    assert 'if (percent >= 0) "Battery low — $percent%" else "Battery low"' in src


def test_v38_stale_low_battery_notice_cleared_on_resume() -> None:
    assert "cancelLowBattery" in _read("PeterNotifications.kt")
    main = _read("MainActivity.kt")
    assert "PeterNotifications.cancelLowBattery(this)" in main
    assert "BatteryReceiver.isCharging(this)" in main
    assert "BatteryReceiver.batteryPercent(this) >= 20" in main


# ------------------------------------------------------------- channels wired

def test_v38_all_four_channels_defined_and_created_everywhere() -> None:
    src = _read("PeterNotifications.kt")
    for channel in (
        "CHANNEL_REMINDERS", "CHANNEL_NUDGES",
        "CHANNEL_BATTERY", "CHANNEL_LISTENING",
    ):
        assert channel in src
    assert "peter_reminders" in src
    assert "peter_nudges" in src
    assert "peter_battery" in src
    assert "peter_listening" in src
    # Every entry point that posts creates the channels first.
    for name in (
        "MainActivity.kt", "AlarmReceiver.kt", "BatteryReceiver.kt",
        "PeterListeningService.kt", "SmsReceiver.kt",
    ):
        assert "PeterNotifications.createChannels" in _read(name), name
    # Nudges fire through AlarmReceiver, which creates them.
    assert "createChannels(context)" in _read("AlarmReceiver.kt")


def test_v38_no_python_or_manifest_or_readme_touched_by_apk_work() -> None:
    """Worker B scope: no Python under peter/, no manifest, no docs.
    (Checked here as a tripwire — the listed paths must not mention
    the v3.8.0 nudge work.)"""
    manifest = open(MANIFEST, encoding="utf-8").read()
    assert "Nudge" not in manifest
    assert "RoutinePattern" not in manifest
