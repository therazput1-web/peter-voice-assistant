# What's new in Peter v3.8.0 — user guide

**Version:** 3.8.0 (laptop + phone + APK v3)
**Read this first:** v3.8.0 is a *foundations* release. Its two Python
features (bank-SMS autopilot and the fall-detection prototype) are
tested code paths that are **not yet wired into Peter's voice loop**
— there is no voice command for either yet, and turning the autopilot
file on does nothing until the call site is wired (see §4 and §5).
The APK v3 features (routine nudges, live low-battery alerts) **are**
wired and usable once the new APK is installed. Nothing in this
guide is claimed beyond what the code and the tests actually do.

**Tests:** full suite **873 passed, 3 skipped** (`python3 -m pytest tests/ -q`).
The v3.8.0 files alone: `tests/test_v38a.py` (12) + `tests/test_v38_apk.py` (19) +
`tests/test_v38b.py` (16) + `tests/test_v38c.py` (25) + `tests/test_v38d.py` (70) +
`tests/test_v38e.py` (22) + `tests/test_v38f.py` (5) + `tests/test_v38g.py` (4) +
`tests/test_v38h.py` (44) = **217 new tests, all passing**.
No microphone, model, phone or internet needed for those tests (except the
one pre-existing live speed/cricket test, which is flaky in this VM — it
fails intermittently on the Cloudflare download and passes on re-run).

**No new dependencies in v3.8.0.** If v3.7.0 runs on your machine,
v3.8.0 runs with the same installs. No new permissions in the APK
either — the v3.8.0 manifest is identical to v3.7.0's.

## At a glance

| Feature | State in v3.8.0 |
|---|---|
| APK v3 routine nudges (§1) | Shipped in the APK — needs the new APK + "learn my routine" |
| APK v3 low-battery alerts (§2) | Shipped in the APK — live from install |
| Notification channels (§3) | Shipped in the APK — all four channels created on every entry point |
| Bank-SMS autopilot (§4) | Code path only, **off by default, not wired in yet** — no voice command |
| Fall-detection prototype (§5) | **Prototype only, simulated samples only** — not a safety feature |
| Multi-tool function calling (§6) | **Shipped — 6-tool config** (18/18 value-exact on the real model; the 8-tool configs at 78% stay out) |
| Quiz banks (§7) | **18 banks × 50 questions = 900** (850 new in v3.8.0) |
| New voice commands (§8) | **25 new commands** (converters, study helpers, utilities) |

---

## 1. Routine nudges in the APK (v3) — "You usually ask about…"

Peter has learned routines since v3.6.0 ("learn my routine" — see
`README.md`, "What's new in 3.6.0"). In v3.8.0 the **APK finally uses
them**: it turns your learned patterns into gentle notifications
that fire even when the app is closed.

### How it works

1. On the laptop or in Termux, Peter learns from your command
   history. A pattern is one intent (first two words of a command),
   one weekday and one hour — e.g. `weather in — Mondays, 7 am
   (5 times)`. He keeps the top 3.
2. In the APK, tap **"Sync routine nudges"**. The app asks Peter
   over the existing `POST /command` endpoint — the same one the
   chat uses — with the existing skill trigger
   `"what have you learned about my routine?"`. **No new dashboard
   endpoint, no new permission.**
3. For each pattern the APK sets one weekly alarm that fires
   **5 minutes before** the pattern hour, with the text:
   *"You usually ask Peter about 'weather in' around now — tap to
   ask him."* Tapping the notification opens the app.
4. The alarm fires on the **nudges** notification channel, then
   re-schedules itself for next week. A sync **replaces** the old
   nudges instead of stacking new ones on top, so re-syncing is safe.

### Setup — do this once

1. **Opt in to routine learning** (it is off until you say so).
   Say to Peter (laptop or phone):
   - `"learn my routine"` — Peter reads your `history.json` and
     tells you the patterns he found.
   - `"what have you learned about my routine?"` — hear them back
     any time. If he has nothing yet, he says so; use Peter for a
     few days first — patterns need repeated commands at the same
     hour.
   - `"what data do you keep"` — lists the local files Peter keeps
     about you. `"delete everything you know about me"` (said twice
     to confirm) wipes them. Patterns live in a local-only file and
     are never uploaded.
2. **Update Peter and the APK** to v3.8.0 (§10).
3. **Start Peter with the dashboard** (`python main.py --dashboard`
   on the laptop, `python peter_android.py --dashboard` in Termux)
   and paste the dashboard token into the APK if you have not
   already (§10, step 4).
4. In the APK, tap **"Sync routine nudges"**.

### What the button tells you (honest outcomes)

| What you see | What it means | What to do |
|---|---|---|
| `SYNCED (N nudges set)` | N weekly nudges are scheduled. | Nothing. They fire from now on. |
| `NONE` | Peter has no patterns yet. | Say "learn my routine" first, and use Peter for a few days so patterns form. |
| `NOT_CONNECTED` | Peter is not running with `--dashboard`. | Start Peter with `--dashboard` and try again. |
| `UNAUTHORISED` | The dashboard token in the app is wrong or missing (HTTP 401). | Re-copy the token from `~/.peter/dashboard_token` and Save it in the app. |

A failed sync **never clears** your previously scheduled nudges —
the old ones keep firing until a sync succeeds.

### Honest limits

- **Nudges are deliberately inexact.** They use `setAndAllowWhileIdle`,
  not exact alarms: a routine nudge is "around 7 am", not a timer.
  Under Doze (phone asleep) it may drift a few minutes. That is by
  design — nudges must not need the exact-alarm permission.
- **A nudge is a reminder, not an action.** Tapping it opens the
  app; Peter does not run the command by himself.
- **Patterns come only from commands you actually ran.** If your
  routine changes, re-sync: the next sync replaces the old nudges.
- **Nudges survive a reboot.** They live in the APK's alarm store
  and the boot receiver re-registers them — the nudge flag travels
  with them, so after a reboot they still arrive as nudges, not
  reminders.
- **The APK never learns on its own.** Learning happens in Peter
  (laptop/Termux) from `history.json`; the APK only *fetches* the
  patterns when you tap Sync.

---

## 2. Low-battery alerts in the APK (v3) — live from install

In v3.7.0 the low-battery receiver existed but the notification text
was wrong (it claimed "below 10%" for a broadcast that fires around
15%). In v3.8.0 the alerts are **live and honest**:

- Android sends `ACTION_BATTERY_LOW` at **around 15%** (system-defined,
  not Peter's choice). When it fires, Peter posts a notification on
  the **battery** channel: *"Battery low — 15%. Peter stopped
  listening for 'Hey Peter' to save battery. Turn it on again from
  the app when the phone is charging."* The title shows the real
  percentage; the text says what Peter **did**, not a threshold the
  broadcast does not use.
- **Listening stops** when the alert fires, because always-on
  listening is the biggest battery cost. Peter never restarts it by
  himself — turn "Hey Peter" back on from the app when the phone is
  charging.
- **Plugged in? No alert.** While charging, low battery is not a
  problem: no notification, and listening is not stopped.
- **Stale notice cleared.** When you open the app again and the
  phone is charging or at 20% or more, the old low-battery notice
  is dismissed automatically.

Nothing to set up: install the v3 APK and it works. The battery
saver on the laptop/Termux side is unchanged (Peter suggests it
below 20%; "battery saver on" turns the wake word and nudges off).

---

## 3. Notification channels — all four, everywhere

The APK has four notification channels, and v3.8.0 makes sure every
entry point that posts a notification creates them first (previously
a notification posted from one path could arrive before its channel
existed):

| Channel | What arrives on it |
|---|---|
| `peter_reminders` | Reminders and alarms you set |
| `peter_nudges` | Routine nudges (§1) |
| `peter_battery` | Low-battery alerts (§2) |
| `peter_listening` | The persistent "Peter is listening" foreground-service notice |

If you silenced a channel in Android Settings, that kind of
notification stays silent — that is Android working as intended, not
a Peter bug. Check Settings → Apps → Peter → Notifications if a kind
of notification never arrives.

---

## 4. Bank-SMS autopilot — opt-in, off by default, NOT WIRED IN YET

### What it is

Since v3.6.0, Peter can **parse** a bank/UPI SMS into a *pending*
expense that waits for your approval (APK: bank SMS appear on a
review screen; you approve, Peter saves `kharcha …`). The v3.8.0
autopilot (`peter/sms_autopilot.py`) adds an optional layer on top:
when — and only when — you have explicitly opted in, a parsed
**debit** is written to `expenses.json` **without** a per-transaction
approval.

### Current state — read this before enabling anything

- **The code path is tested, but nothing calls it yet.** No voice
  command, no dashboard endpoint and no phone-script call site
  invokes the autopilot in v3.8.0. Creating the opt-in file today
  changes nothing on its own; the call site is still to be wired.
  This guide will be updated when it is wired — do not assume the
  file alone enables anything.
- **Default is OFF, and OFF means v3.7.0 behaviour exactly:**
  everything stays pending for your approval.

### How to enable it (once it is wired)

1. Say **yes explicitly** — autopilot must never be enabled by
   accident. There is no voice command for this yet; enablement is
   a file you create deliberately.
2. Create `sms_autopilot.json` next to `main.py` (laptop) or next
   to `peter_android.py` (phone), containing exactly:
   ```json
   {"enabled": true}
   ```
   The file is written with mode `0600` and is gitignored — it is
   never pushed. Anything else — a missing file, broken JSON, a
   non-dict, `{"enabled": "yes"}`, `{"enabled": false}` — means
   **DISABLED**. There is no way to enable it by accident.
3. To turn it off again, change the file to `{"enabled": false}`
   or delete it.

### Hard rules the autopilot never relaxes

These come from the v3.6.0 parser and still apply in full:

1. **Only financial senders, never OTPs.** The autopilot only ever
   sees the *output* of `sms_expenses.parse_sms` — OTPs and
   personal senders are rejected by the parser before the autopilot
   is involved, and the autopilot refuses anything that is not a
   parsed, pending result.
2. **Debits only.** A parsed *credit* (money in) is never written
   into the expense store — it is skipped, not applied. Credits are
   income, not expenses.
3. **Never log the body.** The autopilot never sees the SMS body at
   all; it works only with the parsed dict (amount, merchant,
   category). The note saved is the merchant name, falling back to
   the suggested category (e.g. `Swiggy`, or `Recharge` when there
   is no merchant). The entry date comes from the parsed SMS date
   when it is a valid `YYYY-MM-DD` date, otherwise today.
4. **No auto-pay, no OTP handling, no bank login.** The autopilot
   only writes an expense record. It never moves money, never reads
   an OTP, and never asks for a bank password. (UPI itself is
   unchanged: Peter opens a prefilled payment link and **you** pay
   with your own UPI PIN inside the UPI app.)

### If you use the review screen instead (recommended for now)

Until the autopilot is wired, the **review screen is the way bank
SMS become expenses**: a bank/UPI SMS arrives → it appears on the
APK's review screen as pending → you Approve → Peter saves it
(he must be running with `--dashboard`). Nothing is auto-saved,
OTPs and personal messages never appear there, and the full SMS
body is never logged or stored.

---

## 5. Safety net: fall-detection prototype — PROTOTYPE ONLY

`peter/fall_detect.py` is a **simulation harness, not a safety
feature**. It runs only on synthetic accelerometer samples in the VM
(no real sensor exists here), its thresholds are community numbers
that have **not** been verified on a real fall, and it must **never**
be presented as "fall detection", a safety claim, or a replacement
for the manual SOS.

### What the prototype does

The detector looks for three phases **in order** — free-fall, then
an impact spike, then stillness:

1. **Free-fall:** acceleration magnitude below ~0.4 g for at least
   ~0.08 s (the phone is in the air).
2. **Impact:** within 1.0 s after free-fall ends, magnitude spikes
   above ~3.0 g.
3. **Stillness:** for the next ~2.0 s, magnitude stays near 1 g
   (0.8–1.25 g) with little variation (spread ≤ 0.3 g).

All three must happen in order or there is no detection. A bump
alone (no free-fall), a phone dropped onto a bed and picked up (no
stillness), and normal walking (no free-fall, no spike) all return
nothing. A detection means "worth starting the cancel countdown",
never "a fall definitely happened" — the result carries
`"confidence": "prototype"`.

### The SOS cancel-countdown (prototype logic)

After a candidate fall, Peter would start a countdown — **30 seconds
by default** — that you can cancel. Only if the countdown expires
**uncancelled** may SOS be sent, via the existing `peter/sos.py`.
The countdown itself sends nothing; it is pure logic with
injectable time, so it is fully testable without waiting on a clock.

### What shipping it as a real feature needs (not done)

Real falls simulated by Alex himself, a cancel countdown he can
actually reach on the phone, measured false-positive / false-negative
rates, and the failure modes documented. Until then, this is a
prototype for that future work — nothing more.

### What to use instead today (the real safety net)

- **Manual SOS (phone):** say `"emergency"` / `"SOS"` / `"madad"`.
  Peter asks once ("emergency SMS bheju?") and sends an SMS with
  your live GPS location to your saved emergency contact — set it
  with `"emergency contact mom 9876543210"` (local-only
  `emergency_contact.json`). Say `"emergency abhi bhejo"` to skip
  the confirmation. **SOS is deliberately NOT PIN-gated** — asking
  for a PIN in an emergency would defeat its purpose. It needs the
  Location and SMS permissions for Termux:API. The laptop version
  cannot send SMS, so it says so.
- **"I fell / help" voice trigger** plus the existing SOS is the
  safe v1; the prototype is the research step toward automating it.

---

## 6. Multi-tool function calling — shipped (6-tool config)

- **Single-tool function calling (v3.7.0) is unchanged and shipped:**
  8 allowlisted tools, keyword-routed single-tool prompts, 45/48
  value-exact (94%) on the real Qwen2.5-1.5B model, confirmation
  spoken before anything consequential happens. See
  `README.md`, "What's new in 3.7.0".
- **Multi-tool calling SHIPS in v3.8.0 — for six tools.** The
  v3.8.0 re-probe (120 attempts on the real Qwen2.5-1.5B at temp
  0.0, schema-only prompts with no example values) scored: the
  6-tool config (timer, alarm, expense, weather, notes, today's
  expenses) **18/18 value-exact (100%)**; the 3-tool and 2-tool
  subsets also 18/18 and 12/12. The model chooses among the six
  itself — no keyword routing — and the answer is validated
  against the six-tool allowlist (`peter/function_calling.py`,
  wired in `LocalLLM.ask_tool_call`). `remember` and
  `add_reminder` stay single-tool-only: their free-text args are
  what the model gets wrong ("favourite_colour", "Call mom"), and
  all three 8-tool configs scored only 78% (21/27, 14/18 with a
  GBNF grammar, 21/27), below the ≥90% ship bar — so the 8-tool
  path does NOT ship. Full probe report:
  `~/workspace/peter-v38-scratch/json-probe-v38-multitool.json`;
  tests: `tests/test_v38a.py`.

---

## 7. Quiz banks — 18 banks × 50 questions in v3.8.0

v3.8.0 adds 13 banks and grows the 5 original banks from 10 to 50
questions each — **900 questions in total (850 new)**. Each
question has `q`, four `options`, an `answer` number (0–3) and an
`explain` line. Every bank is validated mechanically (answer among
the options, no duplicate options, valid JSON) and the answers were
spot-checked against the BCA syllabus.

| Bank | File | Since |
|---|---|---|
| DBMS | `quiz/dbms.json` | v3.4.0 |
| Computer Networks | `quiz/networks.json` | v3.4.0 |
| Python | `quiz/python.json` | v3.4.0 |
| Operating Systems | `quiz/os.json` | v3.6.0 |
| Data Structures | `quiz/datastructures.json` | v3.6.0 |
| Java Programming | `quiz/java.json` | v3.8.0 |
| Web Technology | `quiz/webtechnologies.json` | v3.8.0 |
| Computer Architecture | `quiz/computerarchitecture.json` | v3.8.0 |
| Discrete Mathematics | `quiz/discretemathematics.json` | v3.8.0 |
| Software Engineering | `quiz/softwareengineering.json` | v3.8.0 |
| C Programming | `quiz/cprogramming.json` | v3.8.0 |
| Environmental Science | `quiz/environmentalscience.json` | v3.8.0 |
| Communication Skills | `quiz/communicationskills.json` | v3.8.0 |
| Business Maths & Statistics | `quiz/businessmathematicsstatistics.json` | v3.8.0 |
| Digital Electronics | `quiz/digitalelectronics.json` | v3.8.0 |
| Cyber Security Fundamentals | `quiz/cybersecurityfundamentals.json` | v3.8.0 |
| Cloud Computing | `quiz/cloudcomputing.json` | v3.8.0 |
| Artificial Intelligence | `quiz/artificialintelligence.json` | v3.8.0 |

Say `"mujhse DBMS ke sawal poocho"` (or `"quiz me on DBMS"` on the
phone) — Peter asks questions one by one, checks your answer
(letter a/b/c/d, number 1–4, or the answer text), says right/wrong
with the correct answer, and keeps score. Say `"stop"` to end early.
A single letter counts only standalone (since v3.6.0, `"b"` no longer
matches `"database…"`).

**Add your own bank:** make `quiz/<subject>.json` in the same shape
as `quiz/dbms.json`, or say `"quiz banao <subject>"` for the
instructions. Peter lists subjects from the files in `quiz/`, so a
new file just works.

---

## 8. New voice commands — 25 in v3.8.0

v3.8.0 adds 25 commands (laptop 99 → 124, phone 107 → 132), all in
`peter/extras.py`, all real and tested (`tests/test_v38d.py`):

| Say this | Peter does this |
|---|---|
| `"generate password"` | A strong password, shown once — never stored, never logged, never sent to the LLM |
| `"flip a coin"` | Coin flip |
| `"roll a dice"` | Dice roll |
| `"random number"` | A random number in a range (default 1 to 100) |
| `"pick between A and B"` | Picks one option at random |
| `"random fact"` | A random fact (local list, no network) |
| `"stopwatch"` | Stopwatch: start / stop / reset |
| `"days until <date>"` / `"days between <date> and <date>"` | Date arithmetic |
| `"time in <city>"` | The time in another city (real time-zone math, ~40 cities) |
| `"bmi"` | Body-mass index from weight and height |
| `"palindrome"` | Checks whether a word reads the same backwards |
| `"word count"` | Word and character count of a phrase |
| `"even or odd"` | Even/odd check |
| `"prime number"` | Prime check |
| `"simple interest"` / `"compound interest"` | Interest on a principal |
| `"emi calculator"` | Monthly EMI for a loan |
| `"percent of"` | Percentages: X% of Y, X is what % of Y, % change |
| `"how old"` | Age from a birth date you say (never your real DOB) |
| `"celsius"` / `"fahrenheit"` | Temperature conversion (C, F, K) |
| `"ascii"` | ASCII code of a character, or the character for a code |
| `"leap year"` | Leap-year check |
| `"days in <month>"` | How many days in a month (February honours leap years) |
| `"square root"` / `"cube of"` | Square, cube, square root, cube root |
| `"tip calculator"` | Tip on a bill |
| `"what day"` | What day of the week a date falls on |

The commands that matter for the other v3.8.0 features are the
**v3.6.0 routine commands** (laptop and phone):

| Say this | Peter does this |
|---|---|
| `"learn my routine"` | Opt in to routine learning from your command history |
| `"what have you learned about my routine?"` | Hear your learned patterns back (the APK sync reads this same reply) |
| `"what data do you keep"` | List the local files Peter keeps about you |
| `"delete everything you know about me"` | Wipe local data (asks twice — say yes again to confirm) |

Everything else is in `README.md` (laptop) and `android/README.md`
(phone). The APK's new control is a **button**, not a voice command:
**"Sync routine nudges"** (§1).

---

## 9. Full laptop setup (v3.8.0)

This is the complete setup — no step here needs repeating for
v3.8.0 if v3.7.0 already runs. Full detail lives in `README.md`
("Quick start"); this section is the checklist version so nothing
is missed.

1. **Python 3.11** from https://www.python.org/downloads/ — tick
   **"Add Python to PATH"** while installing. (Not 3.13+: PyAudio
   via `pipwin` is the reliable path on 3.11.)
2. **Get the code:** `git clone
   https://github.com/therazput1-web/peter-voice-assistant.git`,
   or GitHub → Code → Download ZIP and extract it.
3. **Install the libraries** (Command Prompt inside the folder):
   ```
   pip install -r requirements.txt
   pip install pipwin
   pipwin install pyaudio
   ```
   For development (tests + lint) also:
   `pip install -r requirements-dev.txt`
4. **Run Peter:** `python main.py` (allow microphone access when
   Windows asks). No mic handy? `python main.py --text`.
5. **One-time extras, only if you use them** (all optional, all
   local, all in `README.md` with full steps):
   - Offline speech (Vosk): `pip install vosk` + one ~40 MB model
     into `~/.peter/vosk-model-small-hi-0.22`.
   - Piper Hindi voice: `pip install piper-tts` + `espeak-ng` +
     the ~63 MB `hi_IN-pratham-medium` voice into `~/.peter/piper/`.
   - "Hey Peter" hotword model: decode the shipped
     `models/hey-peter.onnx.b64` once —
     `base64 -d models/hey-peter.onnx.b64 > ~/.peter/hey-peter.onnx`
     — then `pip install openwakeword onnxruntime`. TTS-trained:
     false-triggers on "peter pan"; retrain on your voice for best
     results (`docs/hotword-retrain-checklist.md`).
   - On-device LLM brain: `pip install llama-cpp-python` + the
     ~1.0 GB Qwen2.5-1.5B-Instruct Q4_K_M model into
     `~/.peter/models/`. The laptop runs it best; the phone works
     but answers more slowly. Needs ~2 GB free RAM while answering.
   - Speaker check (EXPERIMENTAL): `pip install onnxruntime numpy`
     + the ~26 MB WeSpeaker model into `~/.peter/`, then
     `"meri awaaz seekho"`. The PIN remains the real protection.
   - Timetable: copy `timetable.example.json` to `timetable.json`
     and fill in **your real** class timings.
   - Keys: see §11 — each key is optional and only needed for its
     feature.

**v3.8.0 changes nothing in this setup.** No new library, no new
model, no new key file. If `python main.py --version` prints the
new version and `python -m pytest tests/ -q` passes, setup is done.

---

## 10. Full phone / Termux update to v3.8.0

Do the steps in order. The phone code must live at
`~/peter-voice-assistant` in Termux (the boot script and the
shortcuts default to that path).

### Step 1 — Fresh code (ZIP)

1. On GitHub, open the repo → **Code → Download ZIP** (or
   `git clone` again in Termux if you use git).
2. Extract it and **replace** the old folder — do not merge the new
   files into the old folder by hand. The phone script is a
   9,000+-line single file (`android/peter_android.py`); a stale
   copy is the commonest cause of "new feature does not work".
3. Your local-only files (`memory.json`, `expenses.json`,
   `contacts.json`, `habits.json`, `alarms.json`, `my_train.json`,
   key files — see §11) live in the repo folder and are gitignored.
   **Copy them aside before replacing the folder, then copy them
   back.** Deleting the folder deletes them.

### Step 2 — Libraries (Termux)

```
pkg update
pkg install python termux-api flac
pip install -r android/requirements.txt
```

- `pkg install flac` is required — without it every voice command
  fails ("FLAC conversion utility not available").
- On Python 3.13+ (Termux ships 3.14), `requirements.txt` also
  installs `audioop-lts` and `standard-aifc` — SpeechRecognition
  needs the old `audioop`/`aifc` modules Python 3.13 removed. If
  voice fails with "Speech recognition is not installed", run
  `python -m pip install audioop-lts standard-aifc` and retry.
- Termux and Termux:API must both come from **F-Droid, same
  source** — the Play Store build of Termux is old and broken, and
  mixed Play Store + F-Droid installs do not talk to each other.

### Step 3 — One-time model files (only if missing)

- **Hotword model:** `base64 -d models/hey-peter.onnx.b64 >
  ~/.peter/hey-peter.onnx`, then
  `pip install openwakeword onnxruntime`.
- **LLM model (optional):** `pkg install cmake clang`, then
  `pip install llama-cpp-python` (compiles from source — slow, keep
  the phone charging), then download Qwen2.5-1.5B-Instruct Q4_K_M
  (~1.0 GB) into `~/.peter/models/`. The Termux compile is still
  unproven on a real phone — the first phone install is the real
  test. Without a model Peter skips the LLM step and never fakes it.
- **Piper voice (optional):** `pip install piper-tts` +
  `pkg install espeak-ng` + the voice into `~/.peter/piper/`.
- **Tesseract (for photo OCR):** `pkg install tesseract`.

### Step 4 — New APK (v3) + dashboard token

1. Get the new APK file (delivered on WhatsApp / chat — the APK is
   never committed to the repo). The v3.8.0 APK supersedes the
   v3.7.0 one; install it over the old one (same package
   `com.peter.voiceassistant`).
2. Tap the APK to install. Allow **"install from this source"**
   for the app you open it from. Allow the **microphone**
   permission when the app asks.
3. In Termux, start Peter with the dashboard:
   ```
   cd ~/peter-voice-assistant/android
   python peter_android.py --dashboard
   ```
   (On the laptop the equivalent is `python main.py --dashboard`.)
   **On the first dashboard start ever**, Peter prints a per-install
   token once in the console and saves it at
   `~/.peter/dashboard_token` (0600). If you already have a token
   from v3.6.0/v3.7.0, **it is unchanged** — the token is
   per-install, not per-version, so you do **not** need a new one
   for v3.8.0. If you lose it, read it back with
   `cat ~/.peter/dashboard_token`.
4. In the app, paste the token into the **"Dashboard token"** field
   and tap **Save** (only needed once, or again if the token
   changed). Server address stays `http://127.0.0.1:8765`.
5. **Check the status dot:** green = connected to Peter, red = not
   connected. If red while Peter is running, the token is the
   usual suspect (see §12).
6. Tap **"Sync routine nudges"** (§1) if you use routine learning.

### Step 5 — Smoke-test the phone

Type `what is the time` in the APK and send — the reply should
appear in the chat and be spoken. Then say `"learn my routine"`
to Peter once, so the APK has patterns to sync later. The full
first-run checklist is `docs/phone-test-v1.md` (written for APK v1;
steps 1–6 still apply — see the note at the top of that file).

**Not yet verified on a real phone:** the v3 APK, like v2 before
it, was verified in the VM only (manifest/permissions/sources,
JVM unit tests, APK smoke checks). Install and launch on the
Galaxy A15 5G is still to be done — write down what happens.

---

## 11. Keys evening — every key, where it goes, what breaks without it

Every key below is **optional** and **local-only**: a file next to
`main.py` (laptop) or in the `android/` folder (phone), or an
environment variable. No key is ever in the repo, never logged, never
pushed. Without a key, Peter explains how to add it and **never
guesses** — the feature just says so plainly.

| Key / token | Where it goes | Where to get it | What breaks without it |
|---|---|---|---|
| Gemini API key | `gemini_key.txt` (key alone) or `PETER_GEMINI_API_KEY` | https://aistudio.google.com/app/apikey (free, Google AI Studio) | Gemini fallback only. DuckDuckGo stays the default web fallback; everything else works. Enable with `--gemini` / `"gemini on"`. |
| Train API key | `train_key.txt` (key alone) or `PETER_TRAIN_API_KEY` | https://www.railwayapi.com/ (free tier) | Train / PNR status. The free no-key sources were tested 30 Nov 2026 and all fail — a key is required, Peter says so and never invents a status. Save your train with `"my train pnr <10-digit>"` (local-only `my_train.json`). |
| YouTube Data API v3 key | `youtube_key.txt` (key alone) or `PETER_YOUTUBE_API_KEY` | Google Cloud Console → enable YouTube Data API v3 → create an API key | `"mere kitne subscriber hain"` / channel stats. Without it Peter explains how to add one and never guesses the numbers. |
| Telegram bot token | `telegram_token.txt` (token alone) or `PETER_TELEGRAM_TOKEN` | BotFather in Telegram — **a NEW bot, NOT @alex_bot** (that is a different n8n + Gemini assistant; sharing its token would break it) | Peter on Telegram (`--telegram` / `"telegram on"`). Text messages only; voice notes get a "not supported yet" reply. |
| Gmail app password | `gmail_creds.json` — `{"email": "you@gmail.com", "app_password": "abcdefghijklmnop"}` — or `PETER_GMAIL_EMAIL` / `PETER_GMAIL_APP_PASSWORD` | Google Account → turn on 2-Step Verification → Security → App passwords → create one for "Mail" (16 letters, spaces removed) | `"mere kitne email aaye"` / `"email dikhao"`. **Never put your normal Gmail password here** — only the 16-letter app password. Only headers (sender, subject, date) are read, never bodies. Live login is still unverified in this VM — needs the first run on the phone. |
| Dashboard token | `~/.peter/dashboard_token` (0600, printed once on first dashboard start) — paste into the APK's "Dashboard token" field | Generated by Peter himself on first `--dashboard` start | The APK cannot talk to Peter at all: `POST /command` answers 401 and the app says the token is wrong or missing. The token is per-install, not per-version. |
| Peter PIN (not a key) | `android/peter_config.json` on the phone: `{"pin_sha256": "<sha256 of your PIN>"}` | Make the hash with `python3 -c "import hashlib; print(hashlib.sha256(b'1234').hexdigest())"` | Without a PIN, sensitive actions (call, SMS, UPI) have no PIN gate. The PIN remains the real protection; the voice check is experimental and fails closed. |

**Files that must never leave the device** (all gitignored):
`my_info_private.json`, `memory.json`, `history.json`, `gemini_key.txt`,
`train_key.txt`, `youtube_key.txt`, `telegram_token.txt`,
`gmail_creds.json`, `peter_config.json`, `payees.json`,
`expenses.json`, `deadlines.json`, `contacts.json`, `study.json`,
`voiceprint.json`, `habits.json`, `alarms.json`,
`emergency_contact.json`, `my_train.json`, `sms_autopilot.json`,
`timetable.json`, `peter-sync.json`, `~/.peter/dashboard_token`,
`~/.peter/models/`, `~/.peter/secondbrain.db`.

---

## 12. Troubleshooting — what Peter says, what it means, the fix

### Laptop

| What happens / what Peter says | What it means | Fix |
|---|---|---|
| `"No microphone found"` | No mic, or Windows blocked it. | Plug in a mic/headset; Windows Settings → Privacy & security → Microphone → allow desktop apps. |
| PyAudio install fails | Plain `pip install pyaudio` fails on Windows. | `pip install pipwin` then `pipwin install pyaudio`, with Python 3.11 (not 3.13+). |
| Peter doesn't understand me | Mic too far / noisy room / recognition needs internet. | Speak slower, closer to the mic, quiet room. Try `--text` mode to check the command itself works. |
| `"Could not reach the internet"` | Voice recognition needs internet. | Check Wi-Fi. Or use `--offline` with a downloaded Vosk model. |
| Voice too fast / slow | `voice_rate` in `config.json`. | Lower = slower. |
| Something went wrong | Check the log. | `peter.log` in the project folder records every command and error. |
| `"I don't know"` to a personal question | The v3.7.0 grounding guard refused an ungrounded personal question. | That is correct behaviour — teach him with `"remember that …"` or add the fact to `knowledge.json` (safe facts only). |
| LLM says the model is not ready (`"llm status"`) | No model downloaded, or `llama-cpp-python` missing. | Download Qwen2.5-1.5B into `~/.peter/models/` (§9). Without it Peter skips the LLM step, never fakes it. |
| Function-call proposal spoken, then nothing happens | Peter is waiting for your confirmation. | Say `"yes"` next turn to run it, `"no"` to cancel. Anything else drops the proposal. |

### Phone / Termux

| What happens / what Peter says | What it means | Fix |
|---|---|---|
| `"Termux:API commands were not found"` | Termux:API missing, or Play Store build. | Install Termux:API from F-Droid (same source as Termux), then open the Termux:API app once. |
| `"Could not record"` / mic not working | Microphone permission missing. | Settings → Apps → Termux:API → Permissions → Microphone → Allow. Also allow it for Termux. |
| `"Speech recognition is not installed"` | Libraries missing, or (Python 3.13+) the `audioop`/`aifc` backports. | `pip install -r android/requirements.txt` again; then `python -m pip install audioop-lts standard-aifc`. |
| `"FLAC conversion utility not available"` / `"FLAC नहीं मिला"` | `flac` not installed. | `pkg install flac` in Termux, then restart Peter. |
| Peter answers in text but never speaks | Phone TTS engine / Termux:API not responding. | Test `termux-tts-speak "hello"`. Check Settings → General management → Text-to-speech (a preferred engine must be set) and open the Termux:API app once. Peter falls back to espeak-ng, then gTTS, then text-only. |
| `"Could not reach the internet"` | Voice recognition needs internet. | Check mobile data / Wi-Fi, or use `--offline` with a Vosk model. |
| Termux:API commands do nothing | Mixed Play Store + F-Droid installs. | Both Termux and Termux:API must be the F-Droid versions (same version family). Open the Termux:API app once after installing. |
| Peter stops answering after the phone sleeps | Android killed background Termux. | Keep Termux open / use Termux:Boot (`android/boot/peter-boot.sh`) so Peter restarts at boot. Reminders and alarms only fire while Peter runs — the APK's alarms (§1, and v3.7.0 exact alarms) are the ones that survive. |
| Something went wrong | Check the log. | `peter_android.log` in the `android/` folder. |

### APK

| What happens / what Peter says | What it means | Fix |
|---|---|---|
| App says "Not connected" (red dot) | Peter is not running with `--dashboard`, or the token is wrong. | Start Peter with `--dashboard`; re-copy the token from `cat ~/.peter/dashboard_token` and Save it in the app. |
| Reply: "Token galat hai ya khaali hai" | Token in the app is wrong or empty (HTTP 401). | Re-copy the token and Save again. |
| Mic button does nothing / no permission prompt | Microphone permission missing. | Android Settings → Apps → Peter → Permissions → Microphone → Allow. |
| "Sync routine nudges" says NOT_CONNECTED | Peter is not running with `--dashboard`. | Start Peter with `--dashboard` and tap Sync again. Your old nudges keep firing meanwhile. |
| "Sync routine nudges" says NONE | Peter has no learned patterns. | Say `"learn my routine"` to Peter, use him for a few days, then Sync again. |
| "Sync routine nudges" says UNAUTHORISED | Dashboard token wrong/missing. | Re-copy the token from `~/.peter/dashboard_token`, Save, Sync again. |
| No nudge ever arrives | Channel silenced, or no patterns synced, or Doze drift. | Check Settings → Apps → Peter → Notifications (nudges channel on); tap Sync again; remember nudges are inexact ("around" the hour, §1). |
| Low-battery notice stays after charging | Stale notice (should clear on resume). | Open the app once while charging or at ≥20% — it clears the notice. If it persists, it is a bug: note the exact state and report it. |
| "OCR is unavailable" in the app | The manual-pipeline APK cannot bundle ML Kit. | Real on-device OCR needs the Gradle build (`./gradlew assembleDebug`) + the real phone. The app says so instead of faking it. The Termux photo-OCR skill (`"is photo me kya likha hai"`, needs `pkg install tesseract`) works meanwhile. |
| "peter pan" wakes Peter | Known: the shipped hotword model is TTS-trained. | Expected, not a bug. Retrain on your voice (`docs/hotword-retrain-checklist.md`). |

---

## 13. Honest limits — what v3.8.0 still does not do

- **Autopilot and fall detection are not live features yet** (§4, §5).
  They are tested code; the wiring (voice command / call site / phone
  sensor loop) is still to come.
- **Multi-tool function calling is not shipped** (§6). Single-tool
  only, as in v3.7.0.
- **The v3 APK has not been run on a real phone.** Verified in the VM
  only — install and launch on the Galaxy A15 5G is still to be done.
- **The shipped "Hey Peter" model is still TTS-trained** — "peter pan"
  scores ~0.97 and will wake Peter. Real-voice retrain is still the fix.
- **Voice check is still experimental** — the PIN remains the real
  protection for UPI, calls, SMS and expense deletes.
- **Gmail live login is still unverified** in this VM — needs the first
  run on the phone with the app password.
- **Train status still needs the provider key**, and live data may be
  delayed. Peter never invents a status.
- **Bhojpuri has no native TTS voice** — Roman Bhojpuri read by the
  Hindi voice. Intelligible, not native.
- **The on-device LLM still needs its first real run on the
  laptop/phone** with the ~1 GB model download; the Termux
  `llama-cpp-python` compile is still unproven on a real phone.
- **Reminders/alarms in Termux still die with the process** — only
  the APK's alarms (exact alarms v3.7.0, routine nudges v3.8.0)
  survive a reboot or a killed Termux.
- **Second-brain files are still not synced** between laptop and
  phone — sync moves memory/reminders/expenses/deadlines/habits/
  alarms by a file you move yourself; `~/peter-files/` and the index
  do not travel with it.

---

## Where the detail lives

- Laptop: [`README.md`](../README.md) — setup, commands, AI brain,
  troubleshooting.
- Phone: [`android/README.md`](../android/README.md) — Termux setup,
  UPI, PIN, boot auto-start, troubleshooting.
- APK: [`android-app/README.md`](../android-app/README.md) — install,
  token, build (Gradle + manual pipeline).
- Phone first-run checklist: [`phone-test-v1.md`](phone-test-v1.md)
  (written for APK v1; steps 1–6 still apply to v3).
- Hotword retrain: [`hotword-retrain-checklist.md`](hotword-retrain-checklist.md).
- Second brain files: [`peter-files-guide.md`](peter-files-guide.md).
- Full change list: [`CHANGELOG.md`](../CHANGELOG.md).
- v3.6.0 research: [`v36-study.md`](v36-study.md) — the study behind
  the autopilot, fall-detection and routine-nudge designs (§2.6).
