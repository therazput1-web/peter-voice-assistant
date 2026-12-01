# Real-Device Test Checklist — FINAL (Phase 8, 3I.67 / 1D.4)

> **Status: CHECKLIST ONLY — nothing here has been verified on a real
> phone.** The APK has never been installed or run on a real device.
> Every item below is the user's job on his own phone(s). Tick each box
> only after running it on that phone; never mark an item done from a
> VM, an emulator result, or a loopback test.
>
> This checklist supersedes and consolidates
> `docs/android/phone-test-phase5.md` (Phase 5) and `docs/phone-test-v1.md`.
> Items already covered by VM tests are marked [VM]; everything else
> needs the phone.

## 0. APK install & run (never done)

- [ ] Install the APK from `scripts/make_release.py` output (or the debug
      APK) on a real Android phone (Android 11+). Record phone model,
      Android version, install result.
- [ ] Launch the app: main screen renders, no crash on start, no missing
      permission crash.
- [ ] Dashboard button opens the Dashboard activity; Memories / Recent
      commands / Expenses rows load from the local dashboard server.
- [ ] Memory activity: read-only list works; edit/delete stays
      voice/CLI-only by design (confirm the app does NOT offer it).
- [ ] Uninstall + reinstall: profile data handling is as documented
      (local-only, per-user).

## 1. Accessibility grants (Phase 5, 1D.1 — [VM] loopback only)

- [ ] Enable the Accessibility Service in Android Settings; confirm
      Peter appears in the Accessibility list and the grant is explicit.
- [ ] Per-action opt-in UI: every action (WhatsApp, Maps, YouTube) is OFF
      by default; turning one on works and turning it off stops it.
- [ ] `screen_control` / `phone_screen` tools act on the real screen:
      open WhatsApp, open Maps, open YouTube — each only after its grant.
- [ ] Action-log viewer shows every Accessibility action taken.
- [ ] Revoke the service: Peter reports the loss honestly and stops
      acting (no silent fallback, no bypass attempt).

## 2. Pairing, sync & control (Phase 5, 3D.21–3D.28 — [VM] loopback only)

- [ ] Pair laptop ↔ phone over the LAN (`main.py pairing`): code shown on
      screen only, never spoken; session recorded; revoke works and a
      revoked session cannot open a channel.
- [ ] Encrypted sync: a memory / expense / deadline created on one device
      appears on the other; merge is idempotent (no duplicates on re-sync).
- [ ] Clipboard sync both directions (needs Termux:API on the phone).
- [ ] Notification management: a phone notification is visible / acted on
      from the laptop, and vice versa where the OS allows it.
- [ ] Remote vision: one phone-camera frame described by the laptop;
      confirm the frame is never stored.
- [ ] Device health: real phone battery % / storage reported (not "unknown").
- [ ] Offline local-network operation: the same flows work with mobile
      data / Wi-Fi internet off (same LAN only).

## 3. Battery & background reliability (Phase 5, 1D.5)

- [ ] Battery drain over a day of normal use, measured on the phone
      (the VM has no battery sensor — `available: false` — so no battery
      number exists yet). Record % drain and what ran.
- [ ] Doze / battery optimisation: alarms and nudges still fire after
      the phone has been idle overnight; BootReceiver re-registers alarms
      after a reboot (reboot the phone and check).
- [ ] Battery saver: low-battery behaviour (listening stops, as designed)
      triggers at the documented threshold.
- [ ] Termux:Boot auto-start works after a reboot (Peter starts, no manual
      launch needed).

## 4. SMS autopilot on a real SMS (Phase 5, wired — never live-tested)

- [ ] Receive a real bank SMS: the autopilot parses it ONLY when
      explicitly enabled (default OFF); OTPs and personal data are
      filtered before the autopilot sees them.
- [ ] Confirm no SMS is ever sent without explicit confirmation.
- [ ] Confirm no message content is logged or uploaded.

## 5. Voice on the phone (Phase 4 — re-measure, VM numbers do not transfer)

- [ ] Wake word "Hey Peter" on the phone: false triggers on "peter pan",
      TV, and conversation — record the rate (VM: FAR 0.38, "peter pan"
      0.83 — the shipped model FAILS the ship bars; retrain needs the
      user's voice recordings, B3).
- [ ] Streaming STT accuracy in Hindi / Bhojpuri / English on real speech.
- [ ] First-audio latency vs the 300 ms budget; response start vs the
      1 s budget (VM: 533–783 ms / 2,641–4,094 ms — both missed).
- [ ] Barge-in on the phone's microphone/speaker; noise (traffic, crowd)
      accuracy — real numbers, not the white-noise proxy.
- [ ] Bhojpuri: confirm what the user actually hears (labelled Hindi-voice
      fallback until a native voice exists — B4).

## 6. Integrations (Phase 5, 1D.3 — opt-ins + credentials needed)

- [ ] Local calendar: add / list / upcoming work on the phone.
- [ ] Contacts / Gmail / Drive: each works only after its opt-in and the
      user's own credentials; Google Calendar / Drive are honestly
      unavailable without them (interface only).

## 7. What the VM already verified ([VM] — do not redo, do not claim more)

- Kotlin suite via kotlinc + JUnit: 38 executed + 0 failures, 5 skipped
  (`PeterClientStatusTest` — JVM loopback TCP blocked by the VM sandbox).
- Python suite incl. Android tools, sync, pairing, battery, accessibility
  policy: green in the VM (loopback-tested only).
- Gradle does NOT run in this VM — `./gradlew :app:testDebugUnitTest`
  needs a dev machine; run it there and record the result.
- Playwright Chromium binary download fails in this VM (4 tests skip);
  the browser-automation headless test needs a real machine.
