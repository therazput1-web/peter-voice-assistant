# Phone test v1 — Peter APK on the Galaxy A15 5G (B1)

> **Note (v3.8.0):** this checklist was written for APK v1. The
> current APK is v3 — steps 1–6 still apply as written (the token,
> the connection check and tap-to-talk work the same way), step 7
> now covers the opt-in on-device wake word added in APK v2, and
> the permissions the smoke suite checks are the nine-permission
> v3 set, not the two-permission v1 set (see "Before you start").

First run of the real Peter APK (v1, `com.peter.voiceassistant`) on
the user's phone. Do this once, in order, and write down what happens —
do not skip ahead when something fails; the failure *is* the result.

## Before you start

- Phone: Samsung Galaxy A15 5G, Android 14. Peter (Termux) must
  already be running on the phone — the APK is only Peter's face;
  it talks to Peter's dashboard server on the phone itself.
- You need two files from the laptop: the APK
  (`peter-v1-debug.apk`, delivered on WhatsApp + main chat) and the
  dashboard token (see step 2).
- The APK was pre-checked in the VM before delivery
  (`scripts/apk_smoke.py`): package, launcher activity, permissions
  (INTERNET, RECORD_AUDIO, FOREGROUND_SERVICE,
  FOREGROUND_SERVICE_MICROPHONE, SCHEDULE_EXACT_ALARM,
  RECEIVE_BOOT_COMPLETED, POST_NOTIFICATIONS, RECEIVE_SMS, CAMERA),
  signature, zipalign. If the smoke
  suite failed, the APK would not have been sent.

## Steps

### 1. Install the APK
- Open the APK file on the phone. Allow "Install unknown apps" for
  the app you open it from (Files / WhatsApp) when Android asks.
- **Blocker if:** install fails, or Android says the APK is corrupt
  / "App not installed". Note the exact message.

### 2. Start Peter's dashboard + copy the token
- In Termux, start Peter with the dashboard (from the `android/`
  folder — `main.py` is the laptop launcher, it does not run in
  Termux):
  `cd ~/peter-voice-assistant/android && python peter_android.py --dashboard`
  (or the usual start command + flag).
- On the FIRST dashboard start, Peter prints a dashboard token
  once in the console (a long hex string). Copy it.
  - The token is also saved at `~/.peter/dashboard_token` (0600).
    If you lose the printed one, read it back with
    `cat ~/.peter/dashboard_token`.
- **Blocker if:** Peter does not start, or no token is printed and
  no token file exists.

### 3. Paste the token into the APK
- Open the Peter app. At the bottom there is a "Dashboard token"
  field. Paste the token, tap **Save**.
- The server address should already read `http://127.0.0.1:8765`.
- **Blocker if:** the app crashes on open, or there is no token field.

### 4. Connection check
- The app shows a status line. It should say Peter is reachable.
- **Blocker if:** status says unreachable while Peter is running in
  Termux. Check: is Termux Peter still running? Is the address
  `http://127.0.0.1:8765`?

### 5. Text a command
- Type `what is the time` and send. Peter's reply should appear in
  the chat and be spoken.
- Try `calculate 45 * 12` — expect `540` in the reply.
- **Blocker if:** no reply, or the reply is "Token galat hai ya
  khaali hai" — that means the token in step 3 is wrong or empty;
  re-copy it from `~/.peter/dashboard_token` and Save again.

### 6. Tap-to-talk
- Tap the mic button, allow the microphone permission, say
  "what is the time" in Hindi or English.
- **Blocker if:** the mic button does nothing, the permission
  prompt never appears, or Peter hears nothing (check the mic
  permission in Android Settings > Apps > Peter > Permissions).

### 7. Wake word (expect this to be imperfect)
- Say "Hey Peter" near the phone. Note whether it wakes.
- Then say "peter pan" — the current model is TTS-trained and is
  *expected* to false-trigger on "peter pan" (baseline measured in
  v3.6.0, see `docs/hotword-retrain-checklist.md`). That is a known
  issue, not a blocker for v1 — but write down exactly what happened.

### 8. Leave it running
- Put the phone down for 10 minutes, then send another command.
  Does Peter still answer, or did Android kill Termux in the
  background?
- **Blocker if:** Peter stops answering after the phone sleeps
  (battery optimisation killing Termux — needs the Termux:Boot /
  battery-optimisation fix, not an APK fix).

## What counts as a blocker (v1 must not ship past these)

1. APK does not install.
2. App crashes on open.
3. No reply to a typed command with the token pasted correctly.
4. Mic button does nothing / no permission prompt.
5. Peter stops answering after the phone sleeps (Termux killed).

## What is NOT a blocker for v1

- "peter pan" waking Peter (known, TTS-model baseline; retrain is B3).
- Slow first reply the very first time (the on-device model loads
  once; later replies are faster).
- Voice check / speaker verification being unreliable (experimental
  in v3.3.0, still experimental in v3.8.0 — the PIN is the real
  protection for sensitive actions).
- The app looking plain — v1 is a face, not a finished product.

## Report back (one message, in Hinglish is fine)

- Phone model + Android version (Settings > About phone).
- For each step above: worked / failed + the exact message.
- A screenshot of the app's main screen and of any error.
- Whether "peter pan" woke it, and whether it still answers after
  10 minutes asleep.
