# Getting Started with Peter (v5.0.0)

> **Who this is for:** a new user installing Peter for the first time.
> Every step below is grounded in `README.md`, `peter/wizard.py`,
> `peter/profiles.py`, `main.py`, `docs/architecture.md` and
> `docs/version-support.md` as of **v5.0.0**. Sample
> user in examples: **Alex** (fictional — use your own name). If a step
> says "planned", it is not shipped yet; do not expect it to work.
> Hindi version of this guide: `docs/hi/getting-started.md` (हिंदी में
> शुरुआती मार्गदर्शिका).

## 1. Check your device

| Device | What you need |
|---|---|
| Windows laptop | Python 3.11 or 3.12 (recommended). Python 3.13+ is supported with a patch — see `docs/version-support.md`. A microphone for voice mode; without one, use `--text` mode. |
| Android phone | Termux and Termux:API from **F-Droid** (not the Play Store). `pkg install python termux-api flac`. Python 3.13+ (Termux ships 3.14) needs the `audioop-lts` + `standard-aifc` backports, which `android/requirements.txt` already includes. |

## 2. Install

### Windows — one-click installer (recommended)

Build it once on a Windows machine:

```bat
python installer\windows\build_installer.py
```

Then run the produced `Peter-Setup-5.0.0.exe`. It installs Peter into
`C:\Program Files\Peter`, bundles the PyAudio wheel (plain
`pip install pyaudio` often fails on Windows, and `pipwin.exe` is
blocked by Device Guard on some machines), and offers first-run setup.
It includes `webrtcvad-wheels` (real voice-activity detection,
installed from a binary wheel — no build tools needed). Full details:
`installer/windows/README.md`.
**Note: the installer has not been built or tested on Windows yet —
the first real build must run on a Windows machine.**

### Windows — manual install

1. Install **Python 3.11 or 3.12** from
   https://www.python.org/downloads/ (tick "Add Python to PATH").
2. Download the repo (GitHub → Code → Download ZIP, or
   `git clone https://github.com/therazput1-web/peter-voice-assistant.git`).
3. Inside the folder:
   ```
   pip install -r requirements.txt
   ```
4. Run Peter:
   ```
   python main.py            # voice mode
   python main.py --text     # type commands instead; no mic needed
   ```

You can also install with pipx from the repo root (entry point `peter`):
`pipx install .`.

> **Voice-activity detection:** `requirements.txt` pins
> `webrtcvad-wheels`, the maintained fork of `webrtcvad`, which ships
> binary Windows wheels — `pip install -r requirements.txt` no longer
> needs Microsoft C++ Build Tools for it. (Before Phase 5 the old
> `webrtcvad==2.0.10` line did need them; the fork was measured
> identical to it on 1,931 frames — see
> `docs/voice-activity-detection-decision.md`.)

### Android — Termux

1. Install **Termux and Termux:API from F-Droid** (not the Play Store).
2. In Termux, allow storage and microphone access:
   ```
   termux-setup-storage
   ```
   (Tap **Allow** when Android asks. Also allow Contacts and SMS for
   Termux:API if you want "call mom" or SMS reading — Peter asks for
   them only when you use those features.)
3. Install Python, Termux:API tools and the libraries:
   ```
   pkg update
   pkg install python termux-api flac
   pip install -r android/requirements.txt
   ```
   `pkg install flac` is required — without it every voice command fails.
4. Get the code (`git clone` the repo, or download the ZIP and move the
   `android` folder into Termux storage) and run:
   ```
   cd peter-voice-assistant/android
   python peter_android.py
   ```
   Try text mode first (no mic needed):
   `python peter_android.py --text`

Full phone guide: `android/README.md`.

### The Kotlin app (optional)

The native app in `android-app/` is a thin client: it talks to Peter
over the local dashboard, so start Peter with `--dashboard` first and
paste the dashboard token into the app. The APK is delivered as a file
for sideloading (not in the repo, not in a store). **It has not been
verified on a real phone yet.** The Termux script is still required
for the full phone feature set (calls, SMS, flashlight, Termux:API
access).

## 3. First run — the setup wizard

Run:

```
python main.py setup
```

The wizard takes about 30 seconds and asks four things (press Enter to
skip anything optional):

1. **Your name** — e.g. Alex. If you skip it, Peter calls you "friend"
   until you set one.
2. **Reply language** — `en` (English), `hi` (Hindi) or `bho`
   (Bhojpuri). Default is English. You can switch later with
   `--lang hi` / `--lang bho`, or by saying "speak Hindi".
3. **Your default city for weather** (optional) — e.g. Delhi. Used for
   "weather" with no city named.
4. **What Peter should call itself** — default "Peter".

The wizard writes two files in your profile folder:

```
~/.peter/profile/config.json      # your settings
~/.peter/profile/knowledge.json   # facts about you (name, city, …)
```

It then prints where your profile was saved, and reminds you that you
can change it any time by running `python main.py setup` again.

**If you skip the wizard:** Peter still works. The first time you run
`python main.py` without a profile, it prints "No profile yet — run
`python main.py setup` to introduce yourself (name, language, city).
Peter works without it and calls you 'friend'." Nothing about any
other user is ever the default.

### Named profiles (more than one person, one device)

```
python main.py setup --profile alex
python main.py --profile alex
```

Named profiles live in `~/.peter/profiles/<name>/` (the default profile
is `~/.peter/profile/`). `PETER_PROFILE_DIR` overrides the location
entirely. Profiles never share data: each person's name, contacts,
memory, schedules and keys live in their own profile folder only.

### Filling in your profile by hand (optional)

Instead of the wizard, copy the templates and fill in your own details:

```
knowledge.example.json → ~/.peter/profile/knowledge.json
config.example.json    → ~/.peter/profile/config.json
```

The repo ships placeholders only ("Your Name", "Your College") — no
one's personal data is ever in it, and both files are gitignored and
never pushed. Settings can also come from environment variables
(`PETER_USER_NAME`, `PETER_VOICE_RATE`, `PETER_LANGUAGE`,
`PETER_DEFAULT_CITY`, … — see `config.example.json`).

## 4. Your first commands

Try these, in voice mode or with `python main.py --text`:

| Say / type this | What happens |
|---|---|
| "What is the time?" / "Samay kya hai?" | Peter speaks the current time |
| "Weather in Delhi" | Current weather (no API key needed) |
| "Tell me a joke" | A programming joke (Hindi jokes in Hindi mode) |
| "Calculate 45 * 12" | Peter speaks the answer (540) |
| "Set a timer for 5 minutes" | Timer; Peter speaks when it finishes |
| "Set an alarm for 7 am" | Alarm for a clock time |
| "Good morning" | Time, weather, news, reminders, today's classes in one go |
| "Remember that my favourite colour is blue" | Peter stores the fact locally |
| "What do you remember about me?" | Peter recalls what you taught him |
| "Take a note buy milk tomorrow" | Saves a note with date and time |
| "Quiz me on DBMS" | Quiz questions, one by one, with a score |
| "Latest news" | Top headlines (Google News RSS, no key) |
| "What can you do?" | Lists every skill with an example |
| "Stop" / "Bye" | Peter exits |

Full command list: `docs/commands.md` (laptop) and
`android/README.md` (phone).

### Try the guarded confirmation once

Say "kharcha 100 chai" (record a ₹100 expense). Peter proposes the
expense and shows a 4-digit code. Saying just "yes" does **not**
confirm it. Say `yes <the 4-digit code>` and the expense is recorded.
Then say "aaj ka kharcha" to hear today's total. This is how every
consequential action works: proposed first, confirmed only with the
code.

## 5. Where your data lives

Everything Peter knows about you lives on your device, in one place:

```
~/.peter/
├── profile/
│   ├── config.json        # your settings (from the wizard)
│   ├── knowledge.json     # facts about you
│   ├── peter.db           # SQLite store: memories, expenses,
│   │                      # deadlines, habits, alarms, contacts,
│   │                      # diary, audit log, idempotency keys
│   └── traces.jsonl       # one line per turn (query → route →
│                          # confidence → args → grounding → latency)
├── profiles/<name>/       # additional named profiles
├── dashboard_token        # per-install dashboard token (0600)
└── models/                # one-time downloads (on-device LLM ~1 GB,
                           # Vosk model, hotword model, Piper voice)
```

Older files (`memory.json`, `expenses.json`, `history.json`, …) still
exist next to the project on some installs; in Phase 1 the legacy
readers are still authoritative for their own data, and each moves to
`peter.db` one module at a time in Phase 2. The migration preserves
legacy JSON verbatim.

Your notes live in `~/peter-files/` (text, Markdown or PDF files you
put there). Your private details (phone number, date of birth, emails)
live only in a local `my_info_private.json` on your own machine —
gitignored, never pushed, and **never indexed** by the notes search.

### Managing what Peter remembers

```
python main.py memory list              # see stored memories
python main.py memory export [file]     # export them to a file
python main.py memory import <file>     # import them back
python main.py memory delete <id>       # delete one memory
python main.py memory edit <id> <text>  # change one memory
```

"Delete everything you know about me" is double-confirmed and wipes
local data — but never documents you wrote yourself (`notes.txt`,
`timetable.json`). The privacy dashboard (in the local dashboard, or
via the memory commands) shows **counts only, never contents**, of
what is stored.

### Laptop–phone sync

Sync is a file you move yourself — nothing is uploaded:

```
# On the laptop:
python main.py sync export        # writes the sync file
python main.py sync import        # reads a sync file from the phone

# On the phone, say "sync export" / "sync import" instead.
```

Move the file by USB cable or by sending it to yourself. Merge is
newest-wins per memory entry; reminders dedupe.

## 6. Optional one-time setups

These are all **optional** and **off by default**. Each needs something
only you can provide (a key, a download, a permission). Peter never
fakes a feature whose setup is missing — it says so plainly and tells
you the step.

| Feature | One-time setup | Notes |
|---|---|---|
| On-device LLM brain | Download Qwen2.5-1.5B (~1 GB) to `~/.peter/models/`; `pip install llama-cpp-python` on the phone (needs `cmake` + `clang`) | Low-RAM phone: use the ~380 MB 0.5B model instead. Without a model Peter skips the step. Phone compile is unproven on a real phone. |
| Offline speech recognition | `pip install vosk`; download a small Vosk model (~40 MB) to `~/.peter/`; run with `--offline` | Hindi model `vosk-model-small-hi-0.22`, English `vosk-model-small-en-us-0.15`. |
| "Hey Peter" wake word | Decode the shipped model: `base64 -d models/hey-peter.onnx.b64 > ~/.peter/hey-peter.onnx`; `pip install openwakeword onnxruntime`; run with `--wake-word` | Off by default. Trained on TTS voices — false-triggers on "peter pan". Retrain on your voice with `android/scripts/record_hotword_samples.sh` + `scripts/train_hotword.py`. |
| Natural Hindi voice (Piper) | `pip install piper-tts`, `pkg install espeak-ng`; download `hi_IN-pratham-medium` voice (~63 MB) to `~/.peter/piper/` | Run with `--tts piper` or say "piper voice". `piper-tts` 1.8.x and 1.9.x both work — PETER imports whichever is installed. |
| Gemini fallback | Get a free key at Google AI Studio; set `PETER_GEMINI_API_KEY` or put it in local-only `gemini_key.txt`; run with `--gemini` or say "gemini on" | Off by default; key stays on your device. |
| Train / PNR status | Free key from railwayapi.com; set `PETER_TRAIN_API_KEY` or local-only `train_key.txt` | Free no-key sources were tested and all fail. Live data may be delayed. |
| YouTube stats | YouTube Data API v3 key; local-only `youtube_key.txt` or `PETER_YOUTUBE_API_KEY` | Without a key Peter explains how to add one; it never guesses the numbers. |
| Gmail by voice | Google app password (16 letters, needs 2-Step Verification — **never your normal password**); local-only `gmail_creds.json` or env vars | Headers only (sender, subject, date) — never bodies. Live login unverified. |
| Telegram | Your own bot from BotFather (a separate bot, not anyone else's); token in local-only `telegram_token.txt` or `PETER_TELEGRAM_TOKEN`; run with `--telegram` | Text only; voice notes are not supported. |
| Local dashboard | `python main.py --dashboard` | Serves on 127.0.0.1 only. Token printed once on first start, saved at `~/.peter/dashboard_token`. `POST /command` needs the `X-Peter-Token` header. `--token-rotate` replaces the token; `--dashboard-tls-cert` / `--dashboard-tls-key` enable TLS for LAN use. |
| Emergency SOS (phone) | Save a contact once: "emergency contact mom 1111111111" | Sends a **real SMS with live GPS** to that contact. Deliberately **not** PIN-gated. Needs Location + SMS permissions. |
| PIN lock (sensitive actions) | Set a PIN (see `android/README.md` for the phone setup) | Salted Argon2id hash, 5-minute unlock session. Voice recognition alone never authorises financial actions. |

## 7. How to update Peter

**There is an update *check*, but no auto-update and no signed
releases yet.** `python main.py --check-update` checks GitHub
Releases for a newer version and exits 0 (up to date), 1 (update
available, or the check failed — offline / API error), or 2 (the
check itself could not run). It never installs anything. To update,
follow the manual steps below:

1. Download a fresh copy of the repo (GitHub → Code → Download ZIP, or
   `git pull` if you cloned it).
2. Reinstall the dependencies: `pip install -r requirements.txt`
   (laptop) or `pip install -r android/requirements.txt` (phone).
3. On the phone, also copy the fresh code over, reinstall the APK if a
   new one is provided, and copy the dashboard token if it changed.
   Your profile in `~/.peter/profile/` is separate from the code, so
   updating the code does not wipe your data — but keep a copy of your
   profile folder before any big update, just in case.
4. Check `docs/CHANGELOG.md` for what changed, and
   `docs/version-support.md` if you moved to a new Python version.

Signed APK releases with checksums and release notes are planned
(tracker 2F.32) but do not exist yet — there are zero GitHub Releases
so far, and the APK is delivered as a file.

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| "No microphone found" | Plug in a mic, then Windows Settings → Privacy & security → Microphone → allow desktop apps. Or use `python main.py --text`. |
| PyAudio install fails | Use the one-click installer (it bundles the wheel), or install the wheel from `installer/windows/`. Do not rely on `pipwin.exe` — it is blocked by Device Guard on some machines. |
| Peter doesn't understand me | Speak slower and closer to the mic. Try `--text` mode to check the command itself works. |
| "Speech recognition is not installed" (phone) | Run `pip install -r android/requirements.txt` again in the `android` folder. On Python 3.13+, also check the `audioop-lts` / `standard-aifc` backports. |
| "FLAC conversion utility not available" (phone) | `pkg install flac` in Termux, then restart Peter. |
| Peter answers in text but never speaks (phone) | Test `termux-tts-speak "hello"`. Check Settings → General management → Text-to-speech, and open the Termux:API app once. |
| Termux:API commands do nothing | Open the Termux:API app once after installing, and make sure Termux and Termux:API are both the F-Droid versions (same source). Mixed Play Store + F-Droid installs do not talk to each other. |
| Something went wrong? | Check `peter.log`; every turn is also traced to `~/.peter/traces.jsonl`. On the phone, check `peter_android.log` in the `android` folder. |

## 9. Honest limits — read before you rely on Peter

- The APK has **not** been verified on a real phone yet.
- The hotword model false-triggers on "peter pan" and was trained on
  TTS voices, not yours.
- Bhojpuri has no native TTS voice (Hindi voice reads Roman Bhojpuri).
- The voice check for sensitive actions is **experimental** — the PIN
  remains the real protection.
- The malware scan is a basic static check, **not** a full antivirus.
- The bank-SMS autopilot is a code path only, off by default, with no
  call site yet — turning it on does nothing.
- Fall detection is a prototype on synthetic samples only, never a
  safety claim.
- Peter cannot switch the phone off or lock the screen (no root), and
  cannot post to social media, call, or pay by itself — it opens the
  app and you press the button. It never handles your UPI PIN.
- Reminders and alarms fire only while Peter is running — on the
  phone this is explicit in `android/README.md` ("Reminders only fire
  while Peter is running. If you close Termux, the reminder is lost").
  On the laptop the scheduler is durable across restarts (jobs persist
  in `peter.db`, tracker 2D.23), so a restart does not lose them.
- A 7B phone model is not viable on 6 GB RAM; the 1.5B model is the
  recommendation.
- Old git history (up to v3.8.0) still contains personal values from
  before the repo was sanitised — sanitising the current files does
  not rewrite history.

## 10. Next steps

- Full command list: `docs/commands.md` — Hindi: `docs/hi/commands.md`
- Hindi getting-started: `docs/hi/getting-started.md`
- Phone guide: `android/README.md`
- How Peter works: `docs/architecture.md`
- What changed: `docs/CHANGELOG.md`
- What's coming: `PETER_4_ROADMAP.md` and `docs/v40-tracker.md`
- Website draft: `docs/website.md` · Demo script:
  `docs/demo-video-script.md` · Competitor comparison:
  `docs/comparison.md` (v3.8.0 vs 4.0.0 table preserved at
  `docs/comparison-v3.8-vs-4.0-historical.md`)
- Contributing: `CONTRIBUTING.md`
