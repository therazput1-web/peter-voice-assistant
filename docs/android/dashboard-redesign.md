# Android Dashboard Redesign

PETER 4.0, Phase 7/8 prep — tracker **3H.64**. Prep only: new code
+ design. **Not verified on a real phone** — the APK has never run
on a real device, and no Gradle build has run in this VM (see §7).
Nothing in this document claims live behaviour that has not been
observed.

## 1. What was built

New files only — no existing file was modified (additive-only
stream; `AndroidManifest.xml`, all existing Kotlin/XML, Python,
README, CHANGELOG and trackers untouched).

| File | Purpose |
|---|---|
| `android-app/app/src/main/java/com/peter/voiceassistant/dashboard/DashboardState.kt` | Pure-Kotlin state model + display formatting (status text, token text, activity lines, memory/privacy counts, filter). No Android imports. |
| `android-app/app/src/main/java/com/peter/voiceassistant/dashboard/DashboardViewModel.kt` | Plain-Kotlin state holder + `DashboardDataSource` contract + the clear-log confirmation state machine. |
| `android-app/app/src/main/java/com/peter/voiceassistant/dashboard/DashboardRepository.kt` | The real data source: on-device stores (read-only) + one `GET /` ping to Peter's local server. |
| `android-app/app/src/main/java/com/peter/voiceassistant/dashboard/DashboardActivity.kt` | Framework `Activity` that binds the state to the layout. |
| `android-app/app/src/main/res/layout/activity_dashboard.xml` | Scrollable layout, six sections, same style as `activity_main.xml` (framework widgets, `LinearLayout`, 12dp padding). |
| `android-app/app/src/test/java/com/peter/voiceassistant/dashboard/DashboardViewModelTest.kt` | 14 JUnit 4 tests for the ViewModel + formatting (pure Kotlin). |

Why a plain class and not an AndroidX `ViewModel`: this app uses
framework classes only (see `MainActivity.kt` — no AndroidX
dependency at all), so there is no `androidx.lifecycle` to extend.
`DashboardViewModel` is the holder the Activity owns; it keeps no
Android reference and no `Context`, so it is unit-testable on the
JVM. If the app ever adopts AndroidX, this class is the piece that
becomes a real `ViewModel` — the data-source contract and the
confirmation rules do not change. Same pattern as
`accessibility/AccessibilityPolicy.kt` (pure Kotlin, JVM-tested).

## 2. Design rationale

The old dashboard is `MainActivity` itself: one long screen mixing
chat, server settings, reminders, wake-word toggle and navigation
buttons, with connection status as a single dot + line. The redesign
splits it into one scrollable overview screen with six labelled
sections, each answering one question:

1. **Assistant status** — is Peter running, and is listening on?
2. **Recent activity** — what did Peter do lately?
3. **Memory** — how much does Peter remember?
4. **Quick actions** — get to the thing I want in one tap.
5. **Privacy** — what is stored, and what can I delete?
6. **Token status** — is the dashboard token saved?

Rules that shaped the design:

- **Display-first.** Five of the six sections are read-only. The
  only destructive action anywhere on the screen is clearing the
  accessibility action log, and it needs a confirmation dialog
  (§3).
- **Never a fake number.** A count that is not available yet is
  shown as "not available yet", never as 0. `MemoryCounts` fields
  are nullable for exactly this reason; `memoryTotal()` returns
  null when nothing is known.
- **Counts, never contents.** Memory and privacy sections carry
  record counts only. The activity log carries action / target
  element id / package / allowed-or-refused / reason — the same
  fields the Accessibility Service already logs, which by
  construction contain no typed text, field content, OTPs or
  screenshots.
- **No new permissions.** Quick actions only open activities that
  already exist (`MainActivity`, `SmsReviewActivity`,
  `VisionActivity`). Nothing on this screen asks for a permission
  the app does not already request, and nothing here bypasses one.
- **Framework only.** No AndroidX, no third-party UI library —
  same constraint as the rest of the app, so the manual build
  pipeline keeps working.
- **Generic product, no personal data.** No name, college,
  location or preference is hardcoded. Sample data, if ever needed
  for screenshots, uses the fictional user "Alex".

## 3. What each section shows, and what it can do

| Section | Shows | Interactive? |
|---|---|---|
| Assistant status | `Connected to Peter (http://127.0.0.1:8765)` / `Not connected — start Peter with --dashboard …` / `Checking connection…`; plus "Hey Peter" ON/OFF (opt-in, off by default) | Display only. The toggle lives on the main screen; this screen does not turn listening on or off. |
| Recent activity | Up to 8 newest entries from the on-device accessibility action log, e.g. `21:04 — CLICK · 0/2/1 (allowed: allowed)`, refusals marked `refused: password field`. Empty log says "No activity recorded yet." | Read-only display + one button, **Clear action log…**, which opens a confirmation dialog (see below). |
| Memory | Total + breakdown: memories, routine patterns, reminders, bank expenses to review. Unknown counts show as `—` and the total says "not available yet" when nothing is known. | Display only. No delete, no edit from here. |
| Quick actions | Buttons: Talk to Peter, Bank expenses, Photo OCR, Refresh. | Opens the existing screen (or re-runs the refresh). No new permission. |
| Privacy summary | One row per store: reminders, routine patterns, bank expenses to review, accessibility action log, and the server-side stores (memories/history/expenses). Each row: record count + where it lives + whether it can be deleted here. | Display only, except the action log (dialog-confirmed delete). |
| Token status | `saved in this app` / `not saved` / `not checked yet`. The token value is **never shown** — `TokenState` records only presence. | Display only. Saving/rotating the token stays on the main screen / in Peter. |

### The one destructive action: clearing the action log

Two gates, both required:

1. `DashboardViewModel.requestClearActionLog()` arms the delete
   and returns false when the log is already empty (nothing to
   arm). A refresh disarms a pending delete.
2. The Activity shows an `AlertDialog` ("Clear action log? … does
   not delete memories, reminders or expenses"). Only its Delete
   button calls `confirmClearActionLog()`, which itself refuses
   when no delete was requested (e.g. a stray tap after a refresh
   disarmed it). Cancel — or dismissing the dialog — calls
   `cancelClearActionLog()` and deletes nothing.

Clearing deletes only the `peter_accessibility` action-log key.
It never touches memories, reminders, expenses, the token, or any
other store. There is deliberately **no** delete-all for memories
or reminders on this screen: those deletes already have their own
homes (voice command "delete everything you know about me", which
asks twice; per-item review on the Bank expenses screen), and
duplicating them here would be a second, less-tested destructive
path.

## 4. Data sources (what is live, what is honestly "not yet")

`DashboardRepository.loadSnapshot()` reads:

- **Live now:** connection (`PeterClient.ping()`, same `GET /`
  check as `MainActivity`), token presence (same `peter_prefs`
  keys as `MainActivity`), wake-word toggle
  (`WakeWordSettings.isEnabled`), action log (parses the
  `peter_accessibility` JSON, newest first, capped at 50 rows;
  corrupt store reads as empty, same rule as the service's own
  `actionLog()`), reminder count (`AlarmStore.all()`), routine
  count (`NudgeStore.load()`), pending-expense count
  (`PendingExpenseStore.all()`).
- **Not yet — shown as unknown:** memory / history / expense
  counts from Peter himself. The Python dashboard server
  (`peter/dashboard.py`) renders `GET /` as an HTML page and has
  **no JSON status endpoint**, so there is nothing for the APK to
  parse. This class must not guess counts or scrape the HTML page.
  The screen says so in its footnote (`dataNote`), which is never
  left blank.

## 5. What honestly needs a real phone to verify

- **Layout rendering:** the `ScrollView` + section spacing, text
  sizes, and whether the activity lines wrap readably on a small
  screen. The XML parses (verified, §7) but XML parsing is not
  rendering.
- **Navigation:** `DashboardActivity` is not reachable yet (see
  §6). Tapping through from the main screen, back-button
  behaviour, and rotation/recreation have not been exercised.
- **Permissions:** none new are requested, but the claim "no new
  permission" is only fully proven by installing and watching the
  permission prompts on a real device.
- **Live data:** the ping against a real Termux Peter with
  `--dashboard`, a non-empty action log, and the token
  saved/missing states. All states are covered by unit tests at
  the logic level, not by a live run.
- **The clear-log dialog:** that the dialog appears, Cancel truly
  deletes nothing, and Delete empties the list on screen.

## 6. What Phase 5 did, and what still needs a phone

Done in Phase 5 (1 Dec 2026) — see `docs/android/phase5.md`:

1. **Manifest + entry point.** `DashboardActivity` registered
   in `AndroidManifest.xml` (`exported=false`, label
   "Dashboard") and a **Dashboard** button added to
   `MainActivity` (alongside **Memories** and **Accessibility
   settings** buttons).
2. **Live dashboard backend.** `GET /status` added to
   `peter/dashboard.py` (counts only — memories/history/
   expenses/reminders/deadlines/month_total; unreadable =
   null, never guessed) and `GET /memories` (token-gated).
   `DashboardRepository` now parses `/status` via
   `PeterClient.getStatus()` (parsed with the new pure-Kotlin
   `JsonMini`, since `org.json` is a stub in JVM unit tests)
   and shows separate live Memories / Recent commands /
   Expenses rows when the status answers.
3. **Memory-management screen** (tracker 3H.62):
   `MemoryActivity` (+ `activity_memory.xml`) — a read-only
   list via `GET /memories`; no edit/delete in the app (those
   stay voice/CLI by design).
4. **JUnit dependency.**
   `testImplementation("junit:junit:4.13.2")` added to
   `app/build.gradle.kts`. `DashboardViewModelTest` (14 tests)
   now runs in this VM via the kotlinc + JUnit path, plus the
   new `JsonMiniTest` (6) and `StatusPayloadTest` (7).

Still open:

- **Gradle build on a machine with the SDK.** Run
  `./gradlew :app:testDebugUnitTest` and a full
  `./gradlew :app:assembleDebug`, then install on a real
  phone. Gradle does **not** run in this VM (wrapper download
  dies with `SSLException`; the installed Gradle 8.5 fails on
  daemon IPC — JVM loopback TCP is blocked by the runtime
  sandbox). See `docs/android/phase5.md` §4.
- **Real-device verification** of everything in §5, including
  a populated action log and the token saved/missing states.
  Checklists: `docs/android/phone-test-phase5.md`.
- **Later, not now:** per-store delete actions for memories /
  reminders (each with its own confirmation) and a
  search/filter box for the activity list
  (`DashboardFormat.filterActivity` already exists for it).

## 7. Verification done in this VM

Gradle does **not** build in this VM (no distribution/cache, no
SDK), so a toolchain was downloaded to scratch locations only
(`~/android-sdk-check`, `/tmp/kotlin-check` — removed afterwards;
nothing was added to the repo) and used for:

- **Pure-Kotlin compile + tests:** `kotlinc` 1.9.24 (the version
  the app pins) compiled `DashboardState.kt`,
  `DashboardViewModel.kt` and `DashboardViewModelTest.kt`
  against JUnit 4.13.2 from Maven Central. Result:
  **14 tests, 0 failures** (`OK (14 tests)`).
- **Whole-app compile against the real Android API:** the
  platform-34 `android.jar` was downloaded direct from Google
  (`platform-34-ext7_r03.zip`; `sdkmanager` itself fails in this
  VM on the proxy). All 27 real `.kt` files in the app — including
  the 4 new dashboard files — compiled together with exit 0.
  Two files were replaced by same-API stubs kept in `/tmp` only,
  because their libraries are not in this VM: `MlKitOcr.kt`
  (ML Kit) and `OnnxWakeWordDetector.kt` (ONNX Runtime). A
  minimal `R.java` stub (same ids as the layouts) was also used
  in `/tmp` only, since `R` is normally Gradle-generated. The
  only warnings were one pre-existing deprecation in
  `VisionActivity.kt:118` (`Bundle.get(String)`), plus unused
  parameters in the two `/tmp` stubs — no warning in any new
  dashboard file.
- **XML:** `activity_dashboard.xml` parses as well-formed XML,
  and a script check confirmed every `R.id.*` the Activity uses
  exists in the layout (12/12) with no unused ids.

What was **not** run here: `./gradlew` (no Gradle/SDK in the VM
before the scratch download, and the scratch SDK has only the
platform, not the Gradle plugin/cache), the APK on a device, and
any UI rendering. The JUnit run above covers the ViewModel logic
and formatting; the Activity/Repository are compile-checked
against real `android.jar` APIs but not executed.
