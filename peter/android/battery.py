"""Battery optimisation + background reliability (Phase 5, 1D.5).

Two halves:

- **Measure where possible.** :func:`measure_battery_during`
  reports the battery change around a workload (psutil on a
  laptop, Termux API on the phone). On a machine with no battery
  sensor (this VM) it reports ``available: False`` honestly — a
  missing sensor is not zero drain.
- **Document the Android background limits honestly.**
  :data:`BACKGROUND_LIMITS` states what the platform does to
  background work (Doze, App Standby buckets, exact-alarm
  permission, battery-optimisation exemption, foreground-service
  rules) and what the APK already does about each one
  (:func:`reliability_report`). Nothing here claims a measurement
  that was never taken, and nothing here bypasses a limit — the
  app works *within* them (exact alarms only where the user
  granted them, inexact nudges where drift is fine, a foreground
  service only while listening, and it stops listening on low
  battery instead of draining the phone).
"""

from __future__ import annotations

import time

from ..pairing.health import collect_health, read_battery

#: Android background limits, and how the APK already handles each.
#: Verified against the app's own code (receivers / schedulers),
#: not against a phone — see docs/android/background-reliability.md.
BACKGROUND_LIMITS = (
    {
        "name": "Doze mode",
        "what": ("After the phone is idle and unplugged, Doze defers "
                 "alarms, network and jobs to maintenance windows."),
        "impact": ("Inexact alarms and background jobs can fire minutes "
                   "late; exact alarms still fire on time."),
        "peter_handles": ("Reminders use exact alarms (AlarmScheduler, "
                          "SCHEDULE_EXACT_ALARM, user-revocable); routine "
                          "nudges are deliberately inexact "
                          "(setAndAllowWhileIdle) because a few minutes' "
                          "drift is fine for them."),
    },
    {
        "name": "App Standby buckets",
        "what": ("Rarely-used apps are restricted: deferred jobs, "
                 "limited alarms, no network in the background."),
        "impact": ("Peter used rarely gets fewer background chances; "
                   "frequent use keeps it in an active bucket."),
        "peter_handles": ("Nothing to bypass — the app does its work "
                          "through alarms the user asked for, not "
                          "background polling."),
    },
    {
        "name": "Exact-alarm permission (Android 12+)",
        "what": ("SCHEDULE_EXACT_ALARM is user-revocable; without it "
                 "exact alarms silently become inexact."),
        "impact": ("A reminder could fire late if the user revoked the "
                   "permission."),
        "peter_handles": ("AlarmScheduler checks canScheduleExact() and "
                          "falls back to inexact alarms with a note; the "
                          "app never assumes exactness it does not have."),
    },
    {
        "name": "Battery optimisation exemption",
        "what": ("The user may exempt Peter from battery optimisation; "
                 "the app cannot grant this to itself."),
        "impact": ("Without the exemption, Doze still applies to "
                   "background work."),
        "peter_handles": ("Not requested by the app — the phone-test "
                          "checklist tells the user how to grant it "
                          "himself if he wants it."),
    },
    {
        "name": "Foreground-service rules (Android 14+)",
        "what": ("Microphone listening must run as a foreground service "
                 "of type microphone, with a visible notification."),
        "impact": ("Listening stops when the service is killed; it "
                   "cannot restart itself silently."),
        "peter_handles": ("PeterListeningService is a microphone-type "
                          "foreground service; BatteryReceiver stops it "
                          "on low battery and the user restarts it."),
    },
    {
        "name": "Reboot clears alarms",
        "what": ("Alarms do not survive a reboot on their own."),
        "impact": ("Reminders and nudges would silently vanish after a "
                   "restart."),
        "peter_handles": ("BootReceiver re-registers every stored alarm "
                          "after BOOT_COMPLETED; nudge alarms are routed "
                          "back through NudgeScheduler so they keep "
                          "their nudge flag."),
    },
)


def measure_battery_during(work) -> dict:
    """Run ``work()`` and report the battery change around it.

    Same contract as ``evals/battery.py``: ``available`` is False
    with a note when no sensor exists on this machine.
    """
    before = None
    after = None
    try:
        info = read_battery()
        before = info.percent if info is not None else None
    except (OSError, ValueError, AttributeError, TypeError, RuntimeError):
        # A failed read is "no sensor".
        before = None
    started = time.monotonic()
    work()
    elapsed = time.monotonic() - started
    try:
        info = read_battery()
        after = info.percent if info is not None else None
    except (OSError, ValueError, AttributeError, TypeError, RuntimeError):
        # A failed read is "no sensor".
        after = None
    if before is None or after is None:
        return {
            "available": False,
            "elapsed_s": round(elapsed, 1),
            "note": "no battery sensor on this machine",
        }
    return {
        "available": True,
        "elapsed_s": round(elapsed, 1),
        "before_percent": before,
        "after_percent": after,
        "drain_percent": round(before - after, 2),
    }


def reliability_report(device_name: str = "laptop") -> dict:
    """Device health + background limits + what the APK does about them."""
    health = collect_health(device_name)
    return {
        "device": device_name,
        "health": health.to_dict(),
        "health_status": health.status,
        "background_limits": [
            {"name": item["name"], "impact": item["impact"],
             "peter_handles": item["peter_handles"]}
            for item in BACKGROUND_LIMITS
        ],
        "apk_measures": [
            "Exact alarms for reminders (fallback to inexact when revoked)",
            "Inexact, drift-tolerant alarms for routine nudges",
            "BootReceiver re-registers alarms + nudges after reboot",
            "Microphone foreground service while listening only",
            "Listening stops on low battery (BatteryReceiver)",
            "No background polling; no WorkManager dependency",
        ],
        "note": (
            "Background behaviour is documented from the app's code, "
            "not measured on a phone — real-device numbers need the "
            "phone checklist in docs/android/phone-test-phase5.md."
        ),
    }


def battery_saver_suggestions(device_name: str = "laptop") -> list[str]:
    """Honest suggestions from the readings actually available."""
    health = collect_health(device_name)
    suggestions: list[str] = []
    battery = health.battery
    if battery is None or battery.percent is None:
        suggestions.append(
            "No battery reading on this device, so no battery-based "
            "suggestion applies here."
        )
        return suggestions
    if battery.percent <= 20 and not battery.charging:
        suggestions.append(
            "Battery is low and not charging: stop \"Hey Peter\" "
            "listening — it is the biggest battery cost."
        )
    if battery.percent <= 20:
        suggestions.append("Plug in the charger; reminders still fire.")
    if battery.percent > 20:
        suggestions.append("Battery is fine for normal use.")
    return suggestions
