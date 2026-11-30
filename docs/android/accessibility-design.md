# Android Accessibility — Screen Understanding & App Control Design

PETER 4.0, Phase 5 prep (tracker items **1D.1** and **3D.21–3D.28**).
Groundwork only: code + permission design. **Not verified on a real
phone** — the APK has never run on a real device, and no Gradle build
has run in this VM (see §7). Nothing in this document claims live
behaviour that has not been observed.

## 1. What was built

| File | Purpose |
|---|---|
| `android-app/app/src/main/java/com/peter/voiceassistant/accessibility/PeterAccessibilityService.kt` | The `AccessibilityService`: screen snapshots, gated actions, screenshots, action log. |
| `android-app/app/src/main/java/com/peter/voiceassistant/accessibility/AccessibilityPolicy.kt` | Pure-Kotlin allow-list / refusal gate. No Android imports, so it is unit-testable on the JVM. |
| `android-app/app/src/main/res/xml/accessibility_service_config.xml` | Service declaration: event types, feedback type, flags. |
| `android-app/app/src/main/res/values/strings.xml` | New: holds the service description string the config must reference (the app previously had no `res/values/`). |
| `android-app/app/src/main/AndroidManifest.xml` | Additive only: the `<service>` declaration (with `BIND_ACCESSIBILITY_SERVICE`). No existing entry touched. |
| `android-app/app/src/test/java/com/peter/voiceassistant/accessibility/AccessibilityPolicyTest.kt` | JUnit 4 tests mirroring the policy checks in §6. Needs a `testImplementation("junit:junit:4.13.2")` line before Gradle can run them (Phase 5). |

Package is `com.peter.voiceassistant.accessibility` — the tree's real
package is `com.peter.voiceassistant`, not `com.peter.assistant`.

## 2. How screenshots + node trees map to actions

1. **Snapshot.** `describeScreen()` reads `rootInActiveWindow` and
   walks it (max depth 12, max 300 nodes) into a `ScreenSnapshot`:
   a flat list of visible, actionable elements. Each element gets a
   path id (`"0/2/1"`) from the root — the stable handle an action
   refers to. Bounds, class, clickability, editability and
   password-ness are recorded; **labels only, never field content**
   (§3).
2. **Decide.** Peter's agent loop (Phase 2/5 — no caller exists yet)
   picks an element id + action and calls `performAction()`. The
   service re-walks the **live** tree to resolve that id
   (`resolveNodeByPath`) instead of trusting a cached node, because
   node trees go stale within milliseconds of any UI change. If the
   element moved, the action is refused, not retried blindly.
3. **Gate.** Every request passes `AccessibilityPolicy.decide()`
   first (§4). The decision — allowed or refused, with the reason —
   is written to the action log either way.
4. **Act.** Only then is the framework action dispatched:
   `ACTION_CLICK`, `ACTION_SCROLL_FORWARD/BACKWARD`,
   `ACTION_SET_TEXT` (typing), or a global action (`GLOBAL_ACTION_BACK
   / _HOME`). Screenshots go through `requestScreenshot()` (API 30+,
   `AccessibilityService.takeScreenshot`), which converts the
   `HardwareBuffer` result to a software `Bitmap` and hands it to the
   caller only — it is never stored or logged.
5. **Screen understanding (1D.2 / 3B.7, phone side).** The snapshot
   is the "understanding": element labels + layout + which elements
   are actionable. A screenshot adds pixels for cases the tree cannot
   describe (images, canvas-drawn UI, custom views with no text).
   The intended Phase 5 pipeline is snapshot → agent decides →
   action → re-snapshot to confirm the screen actually changed. The
   confirm step matters: a click that "succeeded" at the framework
   level but changed nothing on screen must be treated as failed.

## 3. Privacy rules built into the snapshot

- Password fields contribute **no label at all** (`labelOf` returns
  null for them) and their text is never read.
- Editable fields contribute only their **hint text**, never what the
  user typed into them.
- Non-editable elements contribute visible text / content
  description, truncated to 200 chars.
- The action log (`SharedPreferences "peter_accessibility"`,
  capped at 200 entries) records timestamp, action, target element
  id, package, allowed/refused and reason. It never contains typed
  text, field content, or screenshots.
- Nothing leaves the device. There is no network call anywhere in
  this code. The Phase 5 laptop↔phone sync (3D.21–3D.28) is a
  separate, encrypted, explicitly-paired channel — not built here,
  and this service must not be wired to it until that pairing +
  encryption exists.

## 4. What the service refuses (allow-list, fail-closed)

`AccessibilityPolicy.decide()` checks, in order:

1. **Service not connected** → refuse everything.
2. **Action type not enabled by the user** → refuse. Every action
   type (`CLICK`, `SCROLL_FORWARD/BACKWARD`, `TYPE_TEXT`,
   `GLOBAL_BACK`, `GLOBAL_HOME`, `SCREENSHOT`) starts **OFF**.
   Enabling is a per-action opt-in the user toggles in the app;
   the settings UI for that is Phase 5 work, not built here.
3. **Password field** → refuse all actions on it. Detection is
   `node.isPassword()` plus the input-type variation
   (`TYPE_TEXT_VARIATION_PASSWORD`,
   `TYPE_TEXT_VARIATION_VISIBLE_PASSWORD`,
   `TYPE_NUMBER_VARIATION_PASSWORD`).
4. **Payment screen** → refuse all actions **except** `GLOBAL_BACK`
   (leaving the screen is always safe). Detection is a keyword
   heuristic over visible labels (`pay`, `upi`, `pin`, `otp`, `cvv`,
   `confirm payment`, …). **This is a heuristic, not a guarantee:**
   a payment screen using none of those words will not be caught by
   it. That is why the policy ALSO refuses password/PIN fields, and
   why consequential steps (pay / confirm / purchase / submit
   payment) must never be driven through accessibility at all.
   There is deliberately no code path for them.
5. **TYPE_TEXT into a non-editable field** → refuse.

## 5. Permission / consent flow

1. **Install** grants nothing. The service is inert until the user
   enables it; no permission is requested at install time.
2. **User enables it** in **Settings → Accessibility → Peter**
   (the description shown there is the string in
   `res/values/strings.xml`). This is a system-level switch that
   only the user can flip — the app cannot enable its own
   accessibility service, and this code never tries.
3. **Per-action opt-in** (Phase 5 UI): inside Peter's settings, the
   user toggles each action type separately (e.g. allow scrolling
   but not typing). All default OFF; `enabledActions()` reads the
   stored set from `SharedPreferences`.
4. **Revoke anytime.** The user can switch the service off in
   Settings, or toggle an action off in the app. The service then
   degrades gracefully: `performAction()` refuses with
   "service is not connected" / "action is not enabled", and
   `describeScreen()` returns `available = false`. Peter must tell
   the user which grant is missing and what to tap — never silently
   pretend the action happened, and never re-request in a loop.
5. **Check before acting.** `PeterAccessibilityService.isEnabled(context)`
   reads `Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES`; the agent
   loop must check it (and `enabledActions()`) before offering any
   screen-control capability, so Peter never promises what it cannot do.

## 6. Tests

- **Policy logic — verified in this VM, 14/14 pass.** The repo has
  no JUnit dependency and no Gradle run, so the checks were run as a
  standalone `kotlinc` compile + `java` run of a harness in `/tmp`
  (harness kept out of the repo) exercising the same rules as
  `AccessibilityPolicyTest.kt`: click allowed when enabled;
  refused when disconnected / not enabled / password field /
  payment screen; type allowed only into editable non-password
  fields; back-off-payment-screen allowed; payment-heuristic
  matches/ignores as expected.
- **JUnit file** (`AccessibilityPolicyTest.kt`, 11 tests) mirrors
  those checks for the Gradle suite — it cannot run until Phase 5
  adds `testImplementation("junit:junit:4.13.2")` to
  `app/build.gradle.kts`. That edit was out of scope for this stream
  (manifest-only additive edits allowed).
- **Service behaviour on a device — NOT tested.** No emulator or
  phone is available in this VM. `onServiceConnected`,
  `describeScreen`, `performAction`, `requestScreenshot` and the
  manifest/config wiring are unexecuted code paths until real-device
  testing (Phase 5, item 1D.4).

## 7. Build status — NOT runnable in this VM

- **Direct `kotlinc` compile: PASS.** Both new Kotlin files compile
  cleanly (exit 0, no warnings after one `@Suppress("DEPRECATION")`
  for `recycle()`/`obtain()`, deprecated in API 34) with
  `kotlinc -cp <sdk>/platforms/android-34/android.jar`, using the
  JDK 17 + kotlinc + SDK that do exist at `~/Android/` in this VM.
  This checks syntax and types only — it is not an APK build.
- **Gradle build: NOT runnable here.** `./gradlew
  :app:compileDebugKotlin --offline` fails because the wrapper
  tries to download the Gradle 8.5 distribution (network blocked —
  broken pipe / SSL failure) and there is no cached dependency set
  for AGP/Kotlin plugins. A full build needs Gradle + SDK + network
  (or a warm cache) on a machine that has them, plus the manual
  pipeline in `android-app/tools/` if that path is used.
- The XML files were checked for well-formedness (see §8). The
  manifest edit is additive only.

## 8. Honest limits — what it can and cannot do

**Can (once enabled, opted in, and device-tested):** read the active
window's node tree; click, scroll, and type into ordinary fields in
ordinary apps (e.g. opening a chat in WhatsApp, scrolling a feed,
typing a search in Maps/YouTube); go back/home; take one screenshot
per request on Android 11+; log every action and refusal.

**Cannot / will not:**
- Read `FLAG_SECURE` windows (banking apps, DRM video, some login
  screens): Android returns a null root and the service reports
  "unavailable". There is no workaround and none is attempted.
- Read passwords, PINs, OTPs, or payment screens; perform payments,
  purchases, or confirmations.
- Bypass any app protection, overlay, or permission. If an app does
  not expose its UI through accessibility, Peter cannot see or drive
  it.
- Work when the service is off, or faster than the platform allows:
  a describe → decide → act round trip is typically hundreds of
  milliseconds, longer on busy screens; rapid-fire actions will
  miss because the tree changed underneath them.
- Work below Android 11 for screenshots (needs API 30); the node
  actions need minSdk 26, which the app already targets.
- Guarantee the payment heuristic catches every payment screen
  (§4) — treat any money movement as out of scope for this service.

## 9. What Phase 5 still needs

1. **The user's phone + his explicit grants** — enable the service
   in Settings → Accessibility, then opt in per action. Nothing
   here can substitute for that.
2. **Real-device testing (1D.4):** run the service on his phone
   against WhatsApp / Maps / YouTube; verify snapshots, actions,
   refusal paths, and the revoke-and-degrade flow. Until then every
   claim above is code review + compile check, not verification.
3. **Settings UI** for the per-action opt-in toggles + an action-log
   viewer (so the user can see everything Peter did on his screen),
   and wiring the service into the agent loop (Phase 2) as a tool
   with the policy gate in front of it.
4. **`testImplementation("junit:junit:4.13.2")`** in
   `app/build.gradle.kts` + a Gradle run of
   `AccessibilityPolicyTest` (and a CI gate for it).
5. **The 3D.21–3D.28 sync channel** (encrypted laptop↔phone sync,
   authenticated pairing, revocable sessions, clipboard, notifications,
   camera-as-remote-vision, device health) — this stream only lays
   the phone-side control end; the transport, pairing and encryption
   are separate Phase 5 work and must land before any remote control
   is offered.
6. **A Gradle build on a machine with Gradle + SDK + network**
   (or a warm cache) — the full APK build, including the new
   `res/xml` config and `res/values/strings.xml`, has not been run.
