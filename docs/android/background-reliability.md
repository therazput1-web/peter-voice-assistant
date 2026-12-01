# Android background reliability (PETER 4.0, Phase 5 — tracker 1D.5)

What Android does to background work, and what the Peter APK
does about it. The limits are platform facts, not bugs to work
around — the app works inside them and degrades honestly when
it cannot. Nothing here was measured on a real phone yet; the
phone checks are in `docs/android/phone-test-phase5.md` §5.

## 1. The six limits

These are the same six limits `peter/android/battery.py`
(`BACKGROUND_LIMITS`) reports to the agent, so the laptop and
the docs agree.

### 1. Doze mode (Android 6+)

After the phone sits idle and unplugged, Doze defers network
access, wakelocks and alarms; maintenance windows open
occasionally and get rarer over time. **Impact:** Peter cannot
reliably reach the laptop dashboard server, or fire a reminder
exactly on time, while the phone is dozing. **What the APK
does:** reminders use exact alarms (`SCHEDULE_EXACT_ALARM`),
which Doze still defers unless the alarm is set with
`setExactAndAllowWhileIdle` / `setAlarmClock` — the current
code uses exact alarms and accepts the Doze deferral rather
than claiming exactness it cannot keep. The user is told a
reminder "fires on time" only for the alarm path, never for
network-dependent work.

### 2. App Standby buckets (Android 9+)

Android sorts apps into buckets (Active / Working set /
Frequent / Rare / Restricted) by how recently the user opened
them; rarer buckets get fewer jobs, alarms and network slots.
**Impact:** if Peter is not opened for days, its background
work is throttled harder. **What the APK does:** nothing can
force a better bucket — the only honest lever is the user
opening the app, which the dashboard encourages by being the
place the user checks. No bucket is faked or requested.

### 3. Exact-alarm permission (Android 12+)

`SCHEDULE_EXACT_ALARM` is user-revocable; when revoked, exact
alarms silently become inexact. **Impact:** reminders can slip
by minutes. **What the APK does:** `AlarmScheduler` falls back
to inexact alarms when the permission is gone (documented in
the manifest comment), and the reminder screen never promises
to-the-minute firing when the permission is revoked.

### 4. Battery optimisation exemption

By default Android may optimise Peter's battery use (deferring
background work); the user can exempt the app in Settings →
Battery, but the app cannot grant itself the exemption.
**Impact:** without the exemption, Doze/Standby throttle
harder. **What the APK does:** it does not request the
exemption silently and does not nag for it — the phone
checklist (§5 in `phone-test-phase5.md`) asks the user to
decide. `BatteryReceiver` stops "Hey Peter" listening on low
battery to save power rather than fighting the system.

### 5. Foreground-service rules (Android 14+)

A foreground service must declare its type
(`FOREGROUND_SERVICE_MICROPHONE` for listening) and the user
can stop it from the notification; the system can also stop it
under memory pressure. **Impact:** "Hey Peter" listening can
stop without warning. **What the APK does:**
`PeterListeningService` declares the microphone type, runs as
a foreground service with a visible notification, and the
toggle is OFF by default. If the service is stopped, the main
screen shows listening as off — it never pretends to listen.

### 6. Reboot clears alarms

All alarms (exact and inexact) are lost on reboot.
**Impact:** every reminder and nudge dies at a restart.
**What the APK does:** `BootReceiver` (registered for
`BOOT_COMPLETED`) re-registers alarms on boot, and
`AlarmScheduler.rescheduleAll` routes nudge alarms through
`NudgeScheduler`, so nudges survive a reboot too. This is
verified by reading the code; the phone checklist confirms it
on hardware.

## 2. What was measured in this VM

Nothing with a battery: `peter/android/battery.py`
(`measure_battery_during`) reports `available: False` with
"no battery sensor" on this VM, mirroring `evals/battery.py`.
No Doze, Standby, alarm or reboot behaviour can be exercised
in this VM at all — there is no Android runtime here, only a
kotlinc compile check against `android.jar`. Any battery or
timing number claimed for the phone must come from the
checklists, not from this VM.

## 3. Design rules the APK follows

- Ask each permission at the moment its feature is used, never
  all at install (manifest comments say so per permission).
- Every background feature degrades to a named state
  ("not connected", "not available yet", "listening off")
  instead of silently pretending to work.
- No WorkManager: the app is framework-only (no AndroidX), so
  alarms + receivers are the reliability mechanism — this is a
  deliberate constraint, not an oversight. If a future phase
  needs deferred guaranteed work, adding WorkManager is a
  dependency decision, not a patch.
