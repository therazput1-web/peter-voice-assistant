# Phase 5 — Android Ecosystem (1 Dec 2026)

PETER 4.0 Phase 5 (roadmap §5; tracker 1D.1–1D.5, 3D.21–3D.28,
3H.62, 3H.64, G8). The laptop side is built and tested; the
phone side is built as far as this VM allows. **Nothing in this
phase was verified on a real phone** — that is the user's job,
with the checklists in `docs/android/phone-test-phase5.md`.

## 1. What was built

### 1D.1 Accessibility Service app control — done (laptop side)

Stream E's service (`android-app/.../accessibility/`) is wired
into the agent loop as the `screen_control` tool (write +
sensitive), behind the Python port of the same policy gate
(`peter/android/policy.py` — rule-for-rule identical to
`AccessibilityPolicy.kt`: fail-closed order connected →
action opted in → password-field refuse → payment-screen
refuse except GLOBAL_BACK → TYPE_TEXT only into editable
fields). Per-action opt-in lives in the app now too:
`AccessibilitySettingsActivity` (one checkbox per action, all
OFF by default) + a button to system Accessibility settings
(the app cannot enable its own service) + an action-log viewer.
`phone_screen` (read) describes the node-tree snapshot
(labels only, never field content); `screen_control` taps,
scrolls, goes back/home, and types only with an explicit
"confirm" in the query (or `ctx.agent_confirmed`). The phone
re-checks the policy itself — the laptop gate is not the only
line of defence.

### 1D.2 Screen understanding from screenshots — done (loopback)

`screen_control` screenshot is gated by opt-in; the screenshot
goes through the same describe → propose pattern as Phase 3
desktop vision (`peter/computer/vision.py`): the snapshot is
described as UI state, actions are proposed from the
never-propose list (close/kill/password/pay/purchase/confirm
payment/click at). `remote_vision` describes one frame from the
phone camera and drops it — the frame is never stored.

### 1D.3 Calendar / contacts / email / Drive — done (gated)

New package `peter/android/`:

- `integrations.py` — `LocalCalendar` (profile JSON, add/list/
  upcoming, validates dates/times), `GoogleCalendarProvider`
  and `GoogleDriveProvider` (interface only: `available()`
  returns False with the exact unblock steps, no API calls),
  `find_contact_gated` (wraps `peter/contacts.py`),
  `gmail_status` (wraps `peter/gmail.py`, subjects/senders
  only), `LocalDrive` (sandbox-guarded `~/peter-files/`).
- `optins.py` — `OptInStore`, profile-local
  `android_optins.json` (mode 0600). Everything defaults OFF:
  accessibility actions + `calendar`, `contacts`, `email`,
  `drive`, `google_calendar`, `google_drive`.
- Tools: `calendar` (write; local calendar works, Google
  Calendar honestly reports unavailable), `phone_email`
  (read+network; Gmail opt-in + own credentials),
  `phone_drive` (read; local folder works, Google Drive
  honestly reports unavailable).
- Calendar awareness (tracker G8) is done for the local
  calendar: `calendar_upcoming` feeds the agent; Google
  Calendar is `[B]` on the user's credentials + opt-in.
  (The task brief cited G11 for calendar awareness; the tracker
  says G8 is calendar awareness and G11 is secure API key
  storage — G8 is what was built.)

### 1D.4 Real testing on many phones — checklists + JUnit fix

- `app/build.gradle.kts`: `testImplementation("junit:junit:4.13.2")`
  added — the two prep test suites
  (`AccessibilityPolicyTest`, 11 tests;
  `DashboardViewModelTest`, 14 tests) can now run under Gradle.
- New Kotlin tests: `JsonMiniTest` (6), `StatusPayloadTest`
  (7), `PeterClientStatusTest` (5).
- Checklists: `docs/android/phone-test-phase5.md`.
- **Gradle does not run in this VM** (see §4). The Kotlin
  suite is verified here by the kotlinc + JUnit path instead.
- The APK is verified on **no** real phone yet — that stays
  `[B]`.

### 1D.5 Battery optimisation + background reliability — done

- `peter/android/battery.py` — `measure_battery_during`
  (honest `available: False` on this VM: no battery sensor),
  `BACKGROUND_LIMITS` (6 limits, each with what it is, its
  impact, and what the APK already does about it),
  `reliability_report`, `battery_saver_suggestions`.
- APK side, already in the app and verified by reading the
  code (not new receivers): `BootReceiver` re-registers alarms
  AND nudges (`AlarmScheduler.rescheduleAll` routes nudge
  alarms through `NudgeScheduler`); `BatteryReceiver` stops
  listening on low battery. No WorkManager — the app is
  framework-only, no AndroidX.
- Full limits write-up: `docs/android/background-reliability.md`.

### 3D.21–3D.28 Sync, control, clipboard, notifications, vision, health, offline, pairing

Stream H's pairing + TLS channel (`peter/pairing/`) is wired
into the agent loop:

- `peter/android/bridge.py` — `PhoneBridge` protocol,
  `LoopbackPhoneBridge` (in-memory fake phone for tests),
  `PairedChannelBridge` over `SecureChannel`,
  `LoopbackPhoneResponder` (message types `phone.describe` /
  `phone.act` / `phone.screenshot`, `.reply` suffix).
- `peter/android/link.py` — `DeviceLink` (raises unless the
  session is PAIRED/authenticated), `from_paired_session`
  (TLS connect by host/port + CA), `connect_loopback`.
- `peter/android/sync.py` — `DeviceSync` (memories + expenses
  + deadlines; idempotent merge; never includes credentials),
  `ControlResponder` / `DeviceControl` (allow-list: reads
  `status`/`health`/`clipboard_get`/`notifications` free;
  writes `clipboard_set`/`notify` only with `confirmed=True`).
- `peter/android/remote_vision.py` — `request_frame` /
  `describe_frame` (OCR via `peter.ocr`, temp file deleted
  after), `LoopbackVisionResponder`.
- `peter/android/pairing_db.py` — `DbPairingStore` (sessions in
  `peter.db`), `migrate_from_file`.
- Tools: `device_sync`, `device_control`, `clipboard_sync`,
  `device_notifications`, `device_health`, `pairing`,
  `remote_vision` (all write/network or sensitive as marked;
  writes need confirmation; nothing acts without a linked,
  authenticated phone).
- Live TLS loopback verified in tests: sync push, control
  request, phone describe, remote vision, clipboard + notify;
  a revoked session cannot open a channel.
- **Open:** the phone-side responder (a Kotlin/Termux
  component that receives these messages and calls
  `PeterAccessibilityService` / the camera) is specified by
  the `LoopbackPhoneResponder` reference implementation but
  not built — it needs a real device. Certificate
  provisioning + session-key delivery for production are
  still open (Stream H: loopback self-signed certs only).
  See `docs/pairing.md` §6.

### Dashboard wiring (3H.64) + memory screen (3H.62)

- `peter/dashboard.py`: `GET /status` (public, counts only:
  memories/history/expenses/reminders/deadlines/month_total;
  an unreadable count is null, never guessed) and
  `GET /memories` (token-gated: `X-Peter-Token` or ephemeral
  token, else 401; fail-closed when no token is configured).
- APK: `dashboard/JsonMini.kt` (minimal JSON parser — Android
  `org.json` is a stub in JVM unit tests), `StatusPayload.kt`
  (`ServerStatus` + `MemoryEntry`, null = unknown),
  `PeterClient.getStatus()` / `getMemories(token)`,
  `DashboardRepository` now uses live counts (separate
  Memories / Recent commands / Expenses rows when the status
  answers; the old single unknown row when it does not).
- `MemoryActivity` (+ `activity_memory.xml`): read-only memory
  list via `GET /memories`; token from `peter_prefs`, never
  shown; no edit/delete in the app (those stay voice/CLI).
- `MainActivity` gains Dashboard / Memories / Accessibility
  settings buttons; `AndroidManifest.xml` registers all three
  activities (`exported=false`).

### Bank-SMS autopilot call site — wired

`peter/sms_autopilot.py`: `process_incoming_sms(...)` parses
via `sms_expenses.parse_sms` (OTPs/personal messages are
rejected as `not-a-bank-sms` before the autopilot sees them),
then `autopilot_apply`. Disabled → `pending` (the v3.7.0
behaviour); applied / `credit-skipped` / `failed` pass through.
SMS bodies are never logged or stored. CLI: `phone sms <sender>
"<body>"`; tool `sms_autopilot` (status/on-with-confirm/off,
default OFF).

### Tools + CLI

13 new tools (registry 50 → **63**; `android` agent gains all
13): `phone_screen`, `screen_control`, `device_sync`,
`device_control`, `clipboard_sync`, `device_notifications`,
`device_health`, `calendar`, `phone_email`, `phone_drive`,
`pairing`, `remote_vision`, `sms_autopilot`.
CLI: `pairing` (request/verify/confirm/endpoint/revoke/list),
`phone` (status/optin/action/health/connect/sms),
`sms-autopilot` (status/on/off). `main()` attaches a phone link
only when env `PETER_PHONE_SESSION` + `PETER_PHONE_CA` are both
set and the session is PAIRED with a stored endpoint; any
failure prints one line and never breaks startup.

## 2. Files

New Python: `peter/android/__init__.py`, `policy.py`,
`optins.py`, `bridge.py`, `link.py`, `integrations.py`,
`sync.py`, `remote_vision.py`, `battery.py`, `pairing_db.py`;
`peter/tools/` 13 new tool modules; tests
`tests/test_android_accessibility.py`,
`test_android_integrations.py`, `test_android_sync.py`,
`test_android_battery.py`, `test_dashboard_status.py`,
`test_sms_autopilot_callsite.py`, `test_android_tools.py`.

Modified Python: `peter/sms_autopilot.py` (call site),
`peter/pairing/pairing.py` (`endpoint_host` / `endpoint_port` /
`cert_fingerprint` on `PairingSession`, `set_endpoint`),
`peter/dashboard.py` (`/status`, `/memories`),
`peter/tools/__init__.py` (registry 50 → 63), `peter/agents.py`
(`android` agent tools), `main.py` (3 CLI commands),
`tests/tools/test_tools_phase3.py`,
`tests/tools/test_tools_v40.py` (count assertions 50 → 63).

New Kotlin: `dashboard/JsonMini.kt`, `dashboard/StatusPayload.kt`,
`dashboard/MemoryActivity.kt`,
`accessibility/AccessibilitySettingsActivity.kt`,
`res/layout/activity_memory.xml`,
`res/layout/activity_accessibility_settings.xml`;
tests `dashboard/JsonMiniTest.kt`,
`dashboard/StatusPayloadTest.kt`,
`dashboard/PeterClientStatusTest.kt`.

Modified Kotlin: `PeterClient.kt` (`getStatus`, `getMemories`),
`dashboard/DashboardRepository.kt` (live counts),
`MainActivity.kt` (+ 3 buttons), `res/layout/activity_main.xml`,
`AndroidManifest.xml` (3 activities), `app/build.gradle.kts`
(JUnit 4.13.2), test header comments in
`AccessibilityPolicyTest.kt` / `DashboardViewModelTest.kt`.

Docs: this file, `docs/android/background-reliability.md`,
`docs/android/phone-test-phase5.md`; updated
`docs/android/accessibility-design.md` §9,
`docs/android/dashboard-redesign.md` §6, `docs/pairing.md` §6,
`docs/CHANGELOG.md`, `docs/v40-tracker.md`.

## 3. Tests executed

Python (full suite, `~/workspace/peter-test-venv`, Python 3.12.3):
`pytest tests/ -q -p no:cacheprovider` — **1,604 passed, 9
skipped, 0 failed** (baseline 1,522 + 9; the 82 new Phase 5
tests are in the 1,604). Ruff clean on all new/changed files.
CLI smoke with a temp profile: `pairing list`, `phone status`,
`sms-autopilot status`, `phone sms HDFCBK "Rs.250.00 debited…"`
→ `SMS: pending`, parsed debit 250.0, merchant "Atm".

Kotlin (VM, kotlinc 1.9.24 + JUnit 4.13.2, script
`/tmp/peter-phase5-kotlin-check.sh` — scratch only, not in the
repo): whole-app compile of all 32 real `.kt` files + an ONNX
stub + a generated minimal `R.java` against the real
platform-34 `android.jar` — **exit 0** (warnings: 3
pre-existing in `MlKitOcr.kt`/`VisionActivity.kt`, none in new
files). New layouts parse as well-formed XML; every `R.id.*`
the code uses exists. JUnit: **38 executed, 0 failures**
(`JsonMiniTest` 6, `StatusPayloadTest` 7,
`DashboardViewModelTest` 14, `AccessibilityPolicyTest` 11)
+ **5 skipped** (`PeterClientStatusTest` — see §4).

## 4. What was NOT verified here (honest limits)

- **Gradle does not run in this VM.** `./gradlew` fails: the
  wrapper tries to download Gradle 8.5 and the download dies
  with `SSLException` (JVM HTTPS is intercepted by the runtime
  sandbox). The installed Gradle 8.5 starts but fails with
  "Could not receive a message from the daemon" — daemon IPC is
  loopback TCP, which the sandbox blocks for JVM processes
  (verified: a raw Java socket to a loopback server receives
  the sandbox's plain-text denial instead of the server's
  reply; curl/Python loopback works fine). No AGP/Kotlin
  plugin cache exists in this VM, so an offline Gradle build
  cannot resolve plugins either. `./gradlew
  :app:testDebugUnitTest` must be run on a dev machine.
- **`PeterClientStatusTest` (5 tests) skips itself in this VM**
  for the same sandbox reason, via a raw-socket probe + JUnit
  `Assume`. The wire format it covers is verified instead by
  the Python dashboard tests (same server, same JSON,
  including the 401 token gate) and by `StatusPayloadTest`.
- **No real phone.** The phone-side responder, the
  Accessibility Service on WhatsApp/Maps/YouTube, the
  dashboard buttons, pairing on a second device, battery/Doze
  behaviour, and the SMS autopilot on a real SMS are all
  untested on hardware. Checklists:
  `docs/android/phone-test-phase5.md`.
- **No verified on-device Bhojpuri voice (B4), wake-word
  retrain still needs his voice recordings (B3), MiniLM
  tokenizer retry still needs his decision** — carried
  forward, unchanged.
- **Push did NOT land.** The Phase 5 push was attempted 1 Dec
  2026 as a single 936 KB snapshot (91 files: 32 modified + 59
  added, computed from a blob-SHA comparison against remote
  head `ae63c652`), but the approval card timed out
  (`approval_expired`, approval id
  `connector-attempt-e007d360fa9595c2874f146447eeed72ddd5b5e54495964bcb77c02202e044d2`)
  and the action was not performed — remote head is still
  `ae63c652` (Phase 3), verified after the timeout. The
  manifest is ready at `/tmp/push-manifest-1.txt` (delta in
  `/tmp/push-delta.json`) for a coordinator-approved retry; do
  NOT retry without a fresh approval. Phase 4's 17 files are
  in the manifest, so they will ride with the retry when it
  lands — Phase 4's push never landed either.

## 5. Security notes

- Nothing in this phase bypasses Android permissions: the
  Accessibility Service only acts when the user enabled it in
  system Settings AND opted in per action; password fields and
  payment screens are always refused; the app cannot enable its
  own service.
- No credentials in sync payloads (memories + expenses +
  deadlines only); the dashboard token is never displayed or
  logged; `/memories` is 401 without it; `/status` exposes
  counts only.
- Device control is allow-listed and confirmation-gated for
  writes; control only runs over an authenticated paired TLS
  channel; a revoked session cannot open a channel.
- SMS bodies are never logged or stored; the autopilot is OFF
  by default and only applies parsed bank debits after the
  OTP/personal filter.
- No auto-posting, no UPI PIN handling anywhere in this phase.
