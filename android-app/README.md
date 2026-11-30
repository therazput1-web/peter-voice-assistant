# Peter APK — the native Android face for Peter (v2)

Peter himself keeps running in Termux (or on the laptop); this app is
only his face. It talks to Peter's local dashboard server over
`POST /command` on `127.0.0.1` — nothing leaves the device.

## Install (sideload)

1. Get the APK file (`peter-v1-debug.apk`) on the phone — WhatsApp
   or chat.
2. Tap the APK file to install. Android will ask to **allow install
   from this source** (WhatsApp / your file manager) — allow it.
   This is a normal sideload: the app is not on the Play Store.
3. Open **Peter**, allow the **microphone** permission when asked.
4. Start Peter with the dashboard first, or the app will say
   "Not connected":
   - **Phone (Termux):** run Peter with `--dashboard`
     (`python peter_android.py --dashboard`, or say "web dashboard").
   - **Laptop:** `python main.py --dashboard` — the same endpoint
     works there; the APK talks to whichever device runs Peter.
5. **Paste the dashboard token (v3.6.0).** On the first dashboard
   start, Peter prints a per-install token once in the console and
   saves it at `~/.peter/dashboard_token` (0600). Paste it into the
   "Dashboard token" field in the app and tap **Save**. Without the
   token, `POST /command` answers 401 and the app says the token is
   wrong or missing. The token never leaves the device — it is just
   the shared secret between Peter and his own app. If you lose it,
   read it back with `cat ~/.peter/dashboard_token` in Termux.

## Use

- **Tap the mic, speak.** Peter's reply appears in the chat and is
  spoken out loud (Android TextToSpeech).
- **Type instead:** the text box + Send button work the same way
  when the mic is not handy.
- **Language:** English / Hindi / Bhojpuri in the dropdown. It sets
  both speech recognition and the spoken reply voice. Bhojpuri has
  no native TTS voice — the Hindi voice reads it, same as Termux
  Peter.
- **Server address:** default `http://127.0.0.1:8765` (Peter on this
  device). Change it only if Peter's dashboard runs on another port
  — the app always talks to a server on the same device.
- **Dashboard token:** paste once (see Install step 5) and tap Save.
  It is stored in the app's own preferences, never sent anywhere
  except to Peter's server on this device.
- **Status dot:** green = connected to Peter, red = not connected.
- **Wake word (v2, opt-in, OFF by default):** turn "Hey Peter" on in the app and it listens on-device with ONNX Runtime; a mic indicator shows while it listens, it stops on battery saver, and it stops by itself after an hour. The shipped model is TTS-trained — "peter pan" will wake it (see limits below); retrain on your real voice for best results.
- **Reminders (v2):** set one from the app; it fires even if the app is killed, and survives a reboot. Needs the exact-alarm permission — if you revoke it, the app says so and falls back to an inexact alarm instead of silently failing.
- **Bank SMS review (v2):** bank/UPI expense SMS appear on a review screen for approval — nothing is auto-saved, OTPs and personal messages never appear. Approve sends the expense to Peter (he must be running with `--dashboard`).
- **Photo OCR (v2 groundwork):** take a photo or pick one from the gallery; the text is spoken back and can be added to your notes. **On-device OCR needs the Gradle build** (see below) — the manual-pipeline APK says OCR is unavailable instead of faking it.

## v2 limits — read this before expecting more

- **Wake word is opt-in and TTS-trained.** It works on-device, but "peter pan" scores ~0.97 and will wake Peter. Real-voice retrain is still needed (`docs/hotword-retrain-checklist.md`).
- **Speech recognition needs internet** on most phones: Android's
  SpeechRecognizer sends audio to Google unless an on-device
  recognition pack is installed. **No offline speech-to-text yet.**
- **Peter must be running with `--dashboard`** or the app cannot
  reach him. If Peter stops, the app shows "Not connected".
- **Same device only:** the server is `127.0.0.1` by design. The
  app cannot talk to Peter on another device over the network.
- **On-device OCR needs the Gradle build.** The manual-pipeline APK (see below) cannot bundle ML Kit, so it reports OCR as unavailable. Build with Gradle for the full vision feature.
- **The manual-pipeline APK is arm64-only** (ONNX Runtime's native libraries). That covers the Galaxy A15 5G; the Gradle build produces all ABIs.
- **Not yet run on a real phone.** v2 was verified in the VM only (badging, signature, smoke suite, JVM unit tests) — install and launch on the A15 is still to be done; see `docs/phone-test-v1.md`.

## Build it yourself

Needs JDK 17 and the Android SDK (API 34, build-tools 34.0.0):

```
cd android-app
./gradlew assembleDebug
# APK: app/build/outputs/apk/debug/app-debug.apk
```

After cloning, run `chmod +x gradlew` once — file modes do not
survive the snapshot push, so the wrapper may arrive non-executable.

The APK binary is never committed to the repo (it is large and the
snapshot rejects binaries). The debug APK is signed with the debug
key — fine for sideloading on your own phone.

The launcher icons also ship as base64 text
(`app/src/main/res-icons/*.b64` — same text-only snapshot rule).
They are decoded automatically before every build: the Gradle
`decodeIcons` task (runs on `preBuild`) and `tools/build-manual.sh`
both call `tools/decode-icons.sh`. To decode by hand:
`bash tools/decode-icons.sh`.

Note: `gradle/wrapper/gradle-wrapper.jar` is not stored in this repo
(same text-only rule). If `./gradlew` complains the wrapper jar is
missing, regenerate it once with an installed Gradle:
`gradle wrapper --gradle-version 8.5`.

### Building in this VM (no Gradle daemon)

This VM blocks loopback TCP for Java processes, so the Gradle
daemon cannot talk to its client (`./gradlew` fails with "Could
not receive a message from the daemon" even though the daemon
starts). The same Gradle project builds normally on any ordinary
machine. In this VM the APK is built with the plain Android tools
instead — same sources, same output:

```
./tools/build-manual.sh [output-apk]
# default output: ~/workspace/peter-apk/peter-v1-debug.apk
```

It runs aapt2 (resources) + kotlinc + d8 (dex) + zipalign +
apksigner, and verifies the result with `apksigner verify` and
`aapt2 dump badging`. Needs `ANDROID_SDK_ROOT` (default
`~/Android/sdk`) and `KOTLINC_HOME` (default
`~/Android/kotlin/kotlinc`). The script uses `$JAVA_HOME` when set
and otherwise falls back to `~/Android/jdk17` (Temurin 17). It also
downloads the ONNX Runtime Android 1.20.0 AAR on first use and bundles
its arm64 native libraries — that is why the manual APK is arm64-only.
ML Kit (on-device OCR) is NOT bundled by the manual pipeline: its AAR
chain needs manifest merging, so the manual APK reports OCR as
unavailable. For the full vision feature, build with Gradle
(`./gradlew assembleDebug`), which also produces all ABIs.

## How it works

- `MainActivity.kt` — mic button (Android `SpeechRecognizer`),
  chat list, `TextToSpeech` replies, language + server settings,
  connection status check every 10 seconds.
- `PeterClient.kt` — plain `HttpURLConnection`, no libraries:
  `GET /` to check Peter is up, `POST /command` with
  `{"text": "..."}` to send a command, `{"reply": "..."}` back.
- `ChatAdapter.kt` — the conversation list.
