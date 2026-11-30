# Peter — Voice Assistant for Windows

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Version](https://img.shields.io/badge/version-3.8.1-green)
![License](https://img.shields.io/badge/license-MIT-lightgrey)
![Platform](https://img.shields.io/badge/platform-Windows-lightblue)

Speak a command, Peter listens and acts. I am Peter, your personal voice assistant.

## Android (Termux) — Peter on your phone

There is a phone version too: [`android/peter_android.py`](android/peter_android.py).
It runs in Termux on Android — voice commands, calls, SMS drafts, flashlight,
volume, battery, reminders, social media post drafts (you press Post),
**UPI payments** (opens a prefilled payment link in your UPI app — you pay
with your own UPI PIN inside the app; Peter never touches the PIN), link
safety checks, malware scans, and a home-screen shortcut via Termux:Widget.
Full setup guide: [`android/README.md`](android/README.md).
UPI is mobile-only — the laptop version cannot do it.

## Peter knows you

Your profile lives in your own local profile folder,
`~/.peter/profile/` — `knowledge.json` (name, hometown, college,
course, YouTube channel, bots) and `config.json` (your settings).
Peter answers questions about you from it: "mera naam kya hai",
"main kahan padhta hoon", "mera goal kya hai". He never invents
facts: an unknown personal question gets an honest "I don't know".

First run: copy `knowledge.example.json` to
`~/.peter/profile/knowledge.json` and `config.example.json` to
`~/.peter/profile/config.json`, then fill in your own details. The
example files in the repo hold placeholders only ("Your Name",
"Your College") — no one's personal data is ever in the repo. A
`knowledge.json` / `config.json` next to the project files still
works as a fallback for installs that already have one; both are
gitignored and never pushed.

Teach him more with **"remember that my favourite colour is blue"** —
it goes into a local `memory.json` (never pushed). Ask
**"what do you remember about me"** to hear it back.

Private details (phone number, date of birth, email addresses) live only
in a local `my_info_private.json` on your own machine. It is gitignored
and **never** pushed to the repo.

## Features

- **Voice in, voice out** — listens on the microphone (Google speech recognition, `en-IN`) and answers with a Windows voice. Continuous listening uses real voice-activity detection (`webrtcvad`, on-device) — a pause mid-sentence no longer cuts you off
- **Text mode** — `python main.py --text` types commands instead of speaking; no microphone needed
- **Wake word** — `python main.py --wake-word` waits for "Hey Peter" before listening; a real OpenWakeWord model ships in the repo (`models/hey-peter.onnx.b64` — decode it once, see below) and is used when installed, with the simple spotter as fallback. `--conversation` keeps listening ~8s for a follow-up without the wake word
- **Hindi and Bhojpuri everywhere** — `--lang hi` makes every skill reply Hindi, `--lang bho` Bhojpuri (Roman script, read by the Hindi voice — there is no native Bhojpuri TTS engine). `--lang en` switches back to English (laptop default is English; the phone defaults to Hindi)
- **124 commands** — time, date, websites, apps, search, YouTube, Wikipedia, weather, jokes, calculator, notes, screenshots, volume, lock, system status, IP address, shutdown/restart, plus timer, alarm, news, currency, dictionary, unit converter, quotes, Hindi commands, file opener, memory, history, daily reminders, speed test, brightness, window management, directions, translate, cricket scores, Wi-Fi status, voice change, notes search, HUD dashboard, good-morning routine, morning briefing, and web Q&A fallback (DuckDuckGo, no key)
- **Offline mode** — `python main.py --offline` recognises speech on-device with Vosk (needs a one-time model download, see below); Google stays the default
- **Optional Gemini AI** — `python main.py --gemini` (or "gemini on") asks Gemini when Peter cannot answer; your key stays on this device only, off by default
- **AI brain (on-device LLM + second brain)** — free-form questions Peter cannot answer another way go to a small model running on this device with llama.cpp (needs a one-time ~1 GB model download, see below; the laptop runs it best); "mere notes me X kya hai" answers from your own notes, quiz banks and files in `~/peter-files/` — all local, nothing uploaded. Since v3.7.0 the LLM never invents personal facts (a grounding check in code refuses unknown personal questions with an honest "I don't know"), and Peter can do simple voice actions via 8 allowlisted tools, confirmed before anything consequential happens. Since v3.8.0 the model can also choose among six of those tools itself (multi-tool, 18/18 value-exact on the real model); remember/reminder stay single-tool-only
- **Laptop-phone sync** — `python main.py sync export` / `sync import` moves taught memory + reminders + expenses + deadlines + habits + daily alarms between devices by a file you move yourself; nothing is ever uploaded
- **Train status, quiz, OCR, SOS, habits, diary, nudges, Telegram, YouTube stats, Gmail** — see "What's new in 3.4.0" below; all opt-in, all local files, nothing uploaded
- **Safe by design** — shutdown and restart always ask for a voice "yes" first; the calculator only accepts digits and operators, never code
- **Easy to extend** — every skill is one small function in `peter/skills.py`; add one and it just works
- **Did you mean?** — an unrecognised command gets the closest known command suggested instead of a flat "I didn't understand"
- **Expenses, study mode, deadlines** — "kharcha 100 chai" records an expense; "study mode" starts a 25-minute Pomodoro; "assignment dbms 10 december yaad rakhna" stores a deadline and the morning briefing lists it; "exam countdown" speaks the days left. All stored locally, never pushed
- **Call contacts by name** — "call mom" looks the name up in a local `contacts.json` (see `contacts.example.json`) and shows the number (dialling is phone-only)
- **Local web dashboard** — `python main.py --dashboard` serves a status page on 127.0.0.1 (version, language, reminders, expenses, deadlines, battery, recent commands) plus a `POST /command` endpoint the Android app uses to talk to Peter. Since v3.6.0, `POST /command` needs the per-install token in `~/.peter/dashboard_token` (printed once on first dashboard start; paste it into the APK's token field — see `android-app/README.md`)
- **Real Android app (APK v3)** — native Kotlin app in `android-app/`: mic tap-to-talk, conversation list, Android TTS replies, language setting, connection status, plus a foreground service with a persistent notification, exact alarms that survive reboot, notifications, an opt-in on-device "Hey Peter" wake word (ONNX Runtime, off by default), a bank-SMS review screen (pending approval only), and camera OCR groundwork. Since v3.8.0 the APK also turns learned routines into proactive notification nudges and sends live low-battery alerts (4 notification channels). Talks to Peter over the local dashboard server — start Peter with `--dashboard` first. Delivered as a file for sideloading; see `android-app/README.md`
- **Optional Piper voice** — `python main.py --tts piper` speaks with a natural Hindi voice (one-time ~63 MB voice download, see below); falls back to the normal voice when missing
- **Optional speaker check (EXPERIMENTAL)** — "meri awaaz seekho" enrolls your voice; UPI, calls, SMS send and expense deletes then require the speaker to be you (WeSpeaker model, one-time ~26 MB download). Fails closed — model missing means the PIN gate instead, never auto-allow. The PIN remains the real protection
- **Tested** — 893 tests pass, 3 skipped (`pytest`); every run is logged to `peter.log`

## What's new in 3.8.1

- **Privacy first — your profile is local-only.** The repo is public, so `knowledge.json` and `config.json` are now gitignored and never pushed. Your details live only in your own `~/.peter/profile/` folder; the repo ships only the `knowledge.example.json` / `config.example.json` templates with placeholders. Loaders check the local profile first, then a repo-local file, then the example template. Note: values pushed in earlier releases (up to v3.8.0) still exist in the repo's git history — sanitising the current files does not rewrite history.
- Full suite: 893 passed, 3 skipped (was 873 passed, 3 skipped; +20 new profile/loader tests).

## What's new in 3.8.0

- **Multi-tool function calling shipped (6 tools)** — 120-attempt re-probe on the real Qwen2.5-1.5B: the 6-tool config scored 18/18 value-exact (100%); the model chooses among timer/alarm/expense/weather/notes/today's expenses, validated against the six-tool allowlist. The 8-tool configs stayed at 78% and do NOT ship; remember/reminder stay single-tool-only.
- **Quiz: 18 banks × 50 questions (900 total, 850 new)** — 13 new BCA banks (Java, Web Technology, Computer Architecture, Discrete Maths, Software Engineering, C, EVS, Communication Skills, Business Maths & Statistics, Digital Electronics, Cyber Security Fundamentals, Cloud Computing, AI) plus the 5 originals grown from 10 to 50 questions each.
- **25 new voice commands** — password generator (never logged), coin flip, dice, random number/choice/fact, stopwatch, days until/between, time in another city, BMI, palindrome, word count, even/odd, prime, interest, EMI, percentage, age, temperature, ASCII, leap year, days in month, powers/roots, tip, weekday. Laptop 99 → 124 commands, phone 107 → 132.
- **APK v3** — routine-based proactive nudges via notifications, live low-battery alerts, 4 notification channels. New APK: 9,525,207 bytes, SHA-256 `f3330a84…` (not verified on a real phone).
- **Bank-SMS autopilot (code path only, off by default)** — explicit opt-in, OTPs and personal senders rejected, never auto-applies without opt-in; not wired into the voice loop yet.
- **Fall-detection prototype (simulated samples only)** — not a safety feature.
- **Robustness: 19 fixes** — calculator crashes (including a `9**9**9` hang), Gemini malformed replies, Gmail IMAP timeouts, Telegram bridge thread-death, parser hardening, hotword ONNX graceful degradation, and more.
- **Docs** — full v3.8.0 guide (`docs/v38-new-features.md`), `CONTRIBUTING.md`, and the study doc now records the A15's 6 GB RAM.
- Honest count for this round: **1,120 additions** — 850 quiz questions + 25 commands + 217 tests + 19 fixes + 9 features. Full suite: 873 passed, 3 skipped. See [CHANGELOG.md](CHANGELOG.md) for the full list.

## What's new in 3.7.0

- **The LLM stopped inventing personal facts** — grounding-first prompting plus a deterministic check in code: 43/60 correct on the same 60-prompt harness (was 33/60), **0 invented personal facts (was 7)**, all 13 "about Alex" traps refused honestly. No general-knowledge regression.
- **Function calling shipped (minimal, guarded)** — 45/48 value-exact (94%) on single-tool prompts; 8 allowlisted tools, values validated, confirmation spoken before anything consequential happens. Multi-tool prompts scored 3/27 and were NOT shipped.
- **APK v2** — foreground service + persistent notification, exact alarms that survive reboot, notifications, opt-in on-device "Hey Peter" wake word (off by default), bank-SMS review screen (pending approval only). Camera OCR groundwork is in; on-device OCR itself needs the Gradle build + real phone.
- See [CHANGELOG.md](CHANGELOG.md) for the full list.

## What's new in 3.6.0

- **Real LLM inference, verified** — the on-device model now actually ran (prebuilt `llama-cli` + Qwen2.5-1.5B, 60 prompts, ~20 tok/s; the 0.5B model is too weak and echoes questions). 1.5B is the recommendation. See `scripts/bench_llm.py` and [CHANGELOG.md](CHANGELOG.md).
- **Smarter answers** — second-brain notes + the last few turns now go into the LLM prompt, the LLM answers non-question input too, and it streams: the first sentence is spoken while the rest is still generating.
- **Dashboard POST /command is now authenticated** — a per-install token (`~/.peter/dashboard_token`, printed once on first dashboard start). Paste it into the APK once. Rate-limited to ~10 requests/second.
- **Privacy hardening** — passwords, PINs and OTPs are redacted from the log; local-only files are 0600; enrolment recordings are deleted after reading.
- **Routine learning (opt-in)** — "learn my routine", "what have you learned about my routine", "what data do you keep", "delete everything you know about me" (double-confirmed).
- **Hotword baseline measured** — "peter pan" scores 0.97 on the shipped TTS-trained model (it will wake Peter); retrain checklist in `docs/hotword-retrain-checklist.md`.
- **Quiz fix + new banks** — a single letter counts only standalone ("b" no longer matches "database…"); OS and Data Structures banks added (10 questions each).
- **Phone test checklist** — `docs/phone-test-v1.md` (install/run APK v1 on the Galaxy A15 5G).
- **Function calling NOT shipped** — the 1.5B model emits valid JSON (10/10 parseable) but its argument values are not exact enough (8/10; chai filed as "tea" not "food"), and the same model invents personal facts. No fake function calling; the probe (`scripts/probe_json.py`) stays for re-testing later.
- See [CHANGELOG.md](CHANGELOG.md) for the full list.

## What's new in 3.5.0

- **AI brain: on-device LLM + second brain** — free-form questions go to a small model running on this device (llama.cpp, one-time ~1 GB model download; the laptop runs it best). "Mere notes me X kya hai" answers from your own notes, quiz banks and files in `~/peter-files/` — all local, nothing uploaded. Honest note: real inference was not verified in this VM — the first real answer needs the model download on his laptop/phone.
- **Real Android app (APK v1)** — a native Kotlin app (`android-app/`, `com.peter.voiceassistant`): mic tap-to-talk, conversation list, Android TTS replies, language setting, connection status. It talks to Peter over the local dashboard server, so start Peter with `--dashboard` first. The APK is delivered as a file for sideloading (not in the repo). v1 limits: tap-to-talk only (no wake word in the app yet), SpeechRecognizer needs internet unless an on-device pack is installed. The APK has not been run on a real phone yet — see `android-app/README.md`.
- **Dashboard POST /command** — `POST /command {"text": "..."}` on `http://127.0.0.1:8765/` returns Peter's reply as JSON, on laptop and phone. The APK uses it.
- See [CHANGELOG.md](CHANGELOG.md) for the full list.

## What's new in 3.4.0

- **Train status by voice** — "meri train kahan hai" / "pnr status". One-time setup: get a free key from [railwayapi.com](https://railwayapi.com) (free tier) and put it in `train_key.txt` next to `main.py`, or set `PETER_TRAIN_API_KEY`. Save your train with "my train pnr 1234567890" (or "my train 14006") — it goes in the local-only `my_train.json` (see `my_train.example.json` for the shape; your real PNR never goes in the repo). Honest note: the free no-key sources were tested from this machine on 30 Nov 2026 and none works reliably (etrain.info 404, confirmtkt public API 404, railwayapi without a key unreachable, ixigo 403), so a key is required — without one Peter says so plainly and never invents a status. Live data depends on the provider and may be delayed.
- **Quiz mode / exam prep** — "mujhse DBMS ke sawal poocho". Peter asks questions one by one from `quiz/*.json` (DBMS, Computer Networks and Python banks ship with 10 questions each), checks your answer (letter, number or the answer itself), says right/wrong with the correct answer, and keeps score. Add your own bank with "quiz banao \<subject\>" — one JSON file per subject, each question with `q`, four `options` and the `answer` number (0-3), same shape as `quiz/dbms.json`.
- **Photo OCR** — "is photo me kya likha hai". Reads the text in the newest photo (or a file you name) with Tesseract and speaks it back; "translate karo" translates it. Install Tesseract once: Windows — the UB Mannheim build; Linux — `sudo apt install tesseract-ocr`; Termux — `pkg install tesseract`. Without it Peter says so plainly instead of pretending.
- **Emergency SOS (phone)** — "emergency" / "SOS" / "madad" sends an SMS with your live location to a saved emergency contact (set it with "emergency contact mom 9876543210" — local-only `emergency_contact.json`). Peter asks once ("emergency SMS bheju?") unless you say "abhi bhejo". SOS is deliberately NOT PIN-gated — asking for a PIN in an emergency would defeat its purpose. On the laptop there is no SMS or GPS, so Peter says so.
- **Snooze + recurring alarms** — "5 minute baad phir yaad dilana" snoozes the reminder/alarm that just fired; "roz subah 7 baje alarm" creates a daily alarm (stored in local-only `alarms.json`); "mere alarm dikhao" lists them, "alarm band karo 7 baje" cancels. Alarms fire while Peter is running.
- **Habit tracker + daily diary** — "habit exercise add karo" / "aaj exercise ho gaya" tracks streaks in local-only `habits.json` ("meri streak dikhao"); "aaj ka diary" speaks the day's summary from expenses + Pomodoros + reminders + habits + deadlines.
- **Proactive nudges** — while Peter runs (voice mode only, never `--text`), a background check every ~30 seconds watches your timetable and deadlines and speaks at the right moment ("kal exam hai, revise kar lo", "30 minute me class hai"). "nudges band karo" turns them off. Cheap date arithmetic only; battery impact is small because the check is cheap and speaks only when something is due.
- **Peter on Telegram** — `python main.py --telegram` (or "telegram on") answers you on Telegram from anywhere. Put the token in `telegram_token.txt` or set `PETER_TELEGRAM_TOKEN`. **Use a new bot from BotFather — NOT your existing @alex_bot** (that is a different n8n + Gemini assistant; sharing its token would break it). Text messages only for now; voice notes get a "not supported yet" reply.
- **YouTube stats by voice** — "mere kitne subscriber hain". Needs a free YouTube Data API v3 key: Google Cloud Console → enable YouTube Data API v3 → create an API key → put it in `youtube_key.txt` or set `PETER_YOUTUBE_API_KEY`. Without a key Peter explains how to add one and never guesses the numbers.
- **Gmail by voice** — "mere kitne email aaye" (unread count; "email dikhao" also reads sender + subject of the latest 3). Needs a Google app password: turn on 2-Step Verification on the Google account, then Google Account → Security → App passwords → create one for "Mail" → put your email + the 16-letter password (spaces removed) in local-only `gmail_creds.json` (or set `PETER_GMAIL_EMAIL` / `PETER_GMAIL_APP_PASSWORD`). Only message headers are read, never bodies; the password is never logged or pushed.
- **Fast startup + battery saver** — heavy modules (Vosk, Piper, onnxruntime, webrtcvad, hotword model) now load only when first used. Measured on this machine: `import peter.assistant` 0.51s → ~0.12s; `python main.py --version` ~0.33s → ~0.20s. `python main.py --battery-saver` (or "battery saver on") turns the wake word and nudges off and keeps replies to one sentence; Peter suggests it automatically when the battery drops below 20% (phone: Termux battery reading).
- **Multi-turn conversation** — Peter keeps the last ~6 turns in session memory (never saved to disk): "aur batao" repeats the last question, "usko yaad rakhna" saves the last mentioned thing, "wahan ka mausam kaisa hai" re-asks the weather for the last city.
- See [CHANGELOG.md](CHANGELOG.md) for the full list.

## What's new in 3.3.0

- Real "Hey Peter" hotword model (OpenWakeWord, ships in the repo — validated honestly, see [CHANGELOG.md](CHANGELOG.md))
- "Did you mean?" suggestions for unrecognised commands
- Call contacts by name, SMS read + reply (phone), expense tracking, Bhojpuri
- Study mode (Pomodoro), assignment deadlines in the briefing, exam countdown
- Piper Hindi voice (`--tts piper`), local web dashboard (`--dashboard`)
- Speaker / voice check for sensitive actions (EXPERIMENTAL, fails closed)
- Phone boot auto-start via Termux:Boot (see [`android/README.md`](android/README.md))
- See [CHANGELOG.md](CHANGELOG.md) for the full list.

## Quick start (Windows laptop, 5 minutes)

**1. Install Python 3.11** — from https://www.python.org/downloads/.
While installing, tick **"Add Python to PATH"**.

**2. Download this repo** — on GitHub click the green **Code** button, then **Download ZIP**, and extract it. Or:
```
git clone https://github.com/therazput1-web/peter-voice-assistant.git
```

**3. Install the libraries** — open Command Prompt inside the folder and run:
```
pip install -r requirements.txt
pip install pipwin
pipwin install pyaudio
```
`PyAudio` is the microphone library — plain `pip install pyaudio` often fails on Windows, so `pipwin` is the reliable way.

**4. Run Peter**
```
python main.py
```
Allow microphone access when Windows asks. Peter will greet you, then listen. Speak clearly, in English (Indian accent works fine).

No microphone handy? Try text mode first:
```
python main.py --text
```

## Commands

| Say this | Peter does this |
|---|---|
| "What is the time?" | Speaks the current time |
| "What is the date today?" | Speaks today's date |
| "Open YouTube / Google / Gmail / WhatsApp / GitHub / LinkedIn" | Opens that site in the browser |
| "Open Notepad / Calculator / Paint / Chrome" | Opens that app |
| "Search for Python tutorial" | Google search in the browser |
| "Play Arijit Singh songs" | Opens the YouTube search for it |
| "Wikipedia APJ Abdul Kalam" | Speaks a short summary |
| "Weather in Example Town" | Speaks the current weather (no API key needed) |
| "Tell me a joke" | Tells a programming joke |
| "Calculate 45 * 12" | Speaks the answer |
| "Take a note buy milk tomorrow" | Saves it in `notes.txt` with date and time |
| "Take a screenshot" | Saves a screenshot in `screenshots/` |
| "Volume up / volume down / mute" | Changes the system volume |
| "Lock the screen" | Locks Windows |
| "System status" | Speaks battery, CPU and memory usage |
| "What is my IP address?" | Speaks the public IP address |
| "Shutdown" / "Restart" | Asks for voice confirmation first, then does it |
| "Set a timer for 5 minutes" | Starts a timer, speaks when it finishes |
| "Set an alarm for 7 am" | Alarm for a clock time, speaks when it fires |
| "Good morning" / "Suprabhat" | Time, weather, news, reminders, today's classes in one go |
| "Morning briefing" | Same as good morning, on demand |
| "Gemini on" / "Gemini off" | Turn the optional Gemini AI fallback on/off (key stays on this device) |
| "LLM on" / "LLM off" / "LLM status" | Turn the on-device LLM brain on/off, or check whether its model is downloaded (needs the one-time ~1 GB download, see below) |
| "Mere notes me DBMS kya hai" | Answer from your own notes, quiz banks and files (second brain, local only) |
| "Rebuild my notes" | Re-index your notes after adding files to `~/peter-files/` |
| "Offline mode on" / "Offline mode off" | On-device speech recognition (needs a Vosk model, see below) |
| "Sync export" / "Sync import" | Save/import a sync file to move memory + reminders to your phone |
| "Latest news" | Reads the top headlines (Google News RSS, no key) |
| "Convert 5 km to miles" / "Convert 100 USD to INR" | Unit / currency converter (no key) |
| "Meaning of serendipity" | Dictionary definition (dictionaryapi.dev, no key) |
| "Motivate me" | A motivational quote |
| "Samay kya hai?" / "Mausam kaisa hai?" | Hindi commands work too (samay, mausam, kholo, ...) |
| "Mera naam kya hai?" / "Who am I?" | Answers from your profile (`~/.peter/profile/knowledge.json`) |
| "Remember that my favourite colour is blue" | Teaches Peter a fact (local memory.json) |
| "What do you remember about me?" | Recalls what Peter was taught |
| "What can you do?" | Lists every skill with an example |
| "Show my history" | Reads back your recent commands |
| "Remind me every day at 7 am to study" | Daily reminder (fires while Peter runs) |
| "Open file report" | Finds and opens a file in Desktop / Documents / Downloads |
| "Play Tum Hi Ho" | Plays it from ~/Music if it is there, else YouTube |
| "Check my internet speed" | Download speed + ping (no key) |
| "Brightness 70%" / "Brightness up" | Screen brightness (Windows only) |
| "Minimise window" / "Switch to Chrome" / "Close window" | Window management (Windows only) |
| "Directions to Example Town" | Opens Google Maps directions |
| "Translate hello to Hindi" | Translation (MyMemory, no key) |
| "Cricket score" | Live scores (Cricinfo RSS, no key) |
| "Which Wi-Fi am I on?" | Current Wi-Fi network + signal (Windows) |
| "Change your voice" | Cycles the installed Windows voices |
| "Bhojpuri" / "Hindi" / "English" | Switch reply language (Bhojpuri is Roman script, read by the Hindi voice) |
| "Kharcha 100 chai" | Records a 100-rupee expense (local only) |
| "Aaj ka kharcha" / "Kharcha summary" | Today's / this month's spending |
| "Study mode" / "Padhai mode" | 25-minute Pomodoro focus timer + break |
| "Assignment DBMS 10 December yaad rakhna" | Stores a deadline (briefing lists it) |
| "Exam countdown" | Days left to the stored exam date |
| "Call Mom" | Looks the contact up and shows the number (dialling is phone-only) |
| "Piper voice" / "Normal voice" | Switch to the natural Hindi voice / back |
| "Web dashboard" | Starts the read-only local dashboard (127.0.0.1) |
| "Meri awaaz seekho" | Enrolls your voice for speaker checks (EXPERIMENTAL) |
| "Meri train kahan hai" / "PNR status" | Train running / PNR status (needs a free RailwayAPI key, see above) |
| "My train PNR 1234567890" | Saves your PNR in local-only `my_train.json` |
| "Mujhse DBMS ke sawal poocho" | Quiz mode: questions one by one, score kept |
| "Quiz banao Python" | How to add your own question bank |
| "Is photo me kya likha hai" | Reads the text in a photo (needs Tesseract, see above) |
| "Translate karo" | Translates the last photo text |
| "Emergency" / "SOS" | Phone: SMS + live location to your emergency contact (laptop: explains it needs a phone) |
| "Emergency contact Mom 9876543210" | Saves the emergency contact (local only) |
| "Roz subah 7 baje alarm" | Daily recurring alarm (local-only `alarms.json`) |
| "Mere alarm dikhao" / "Alarm band karo 7 baje" | List / cancel daily alarms |
| "5 minute baad phir yaad dilana" | Snoozes the reminder/alarm that just fired |
| "Habit exercise add karo" / "Aaj exercise ho gaya" | Habit tracker with streaks (local-only `habits.json`) |
| "Meri streak dikhao" | Current streak of every habit |
| "Aaj ka diary" | Today's diary: expenses + study + reminders + habits + deadlines |
| "Nudges band karo" / "Nudges on" | Proactive timetable/deadline nudges off/on |
| "Telegram on" / "Telegram off" | Peter on Telegram (needs a separate BotFather bot, see above) |
| "Mere kitne subscriber hain" | YouTube channel stats (needs a free YouTube API key, see above) |
| "Mere kitne email aaye" / "Email dikhao" | Unread Gmail count / latest 3 (needs an app password, see above) |
| "Battery saver on" / "Battery saver off" | Wake word + nudges off, short replies |
| "Aur batao" / "Usko yaad rakhna" / "Wahan ka mausam" | Follow-ups: repeat the last question / remember the last topic / weather for the last city |
| "Find in my notes milk" | Searches notes.txt |
| "Show dashboard" | Opens the HUD dashboard window |
| "What is the capital of France?" | Answered from the web (DuckDuckGo) when no skill matches |
| "Stop" / "Bye" / "Good night" | Peter exits |

## Configuration

Your settings live in your local profile: copy
`config.example.json` to `~/.peter/profile/config.json` and edit it
(or copy it to `config.json` next to the project files — also local-only).
You can also set environment variables:

| Setting | `config.json` key | Environment variable |
|---|---|---|
| Your name | `user_name` | `PETER_USER_NAME` |
| Assistant's name | `assistant_name` | `PETER_ASSISTANT_NAME` |
| Speaking speed | `voice_rate` | `PETER_VOICE_RATE` |
| Speech language | `language` | `PETER_LANGUAGE` |
| Default city (weather) | `default_city` | `PETER_DEFAULT_CITY` |
| Real voice detection (default on) | `vad_enabled` | `PETER_VAD` |
| Offline mode (default off) | `offline` | `PETER_OFFLINE` |
| Gemini fallback (default off) | `gemini_enabled` | `PETER_GEMINI` |
| On-device LLM brain (default on when a model is downloaded) | `llm_enabled` | `PETER_LLM` |
| Second-brain files folder (default `~/peter-files/`) | `peter_files_dir` | `PETER_FILES_DIR` |

Other flags: `python main.py --version` prints the version, `python main.py --config my-config.json` uses a different config file, `python main.py --offline` / `--gemini` / `--lang hi` turn those modes on for one run.

## Offline mode (Vosk, one-time setup)

1. `pip install vosk`
2. Download a small model once (~40 MB), e.g. `vosk-model-small-hi-0.22.zip` from https://alphacephei.com/vosk/models/ — Hindi, or `vosk-model-small-en-us-0.15.zip` for English.
3. Unzip it to `~/.peter/vosk-model-small-hi-0.22` (your home folder, `.peter` subfolder).
4. Run `python main.py --offline` or say "offline mode on".

Without a model Peter says so plainly and uses Google recognition instead — offline mode is never faked. The model is never in the repo.

## Piper voice, hotword model and voice check (v3.3.0, one-time setup)

All three are optional. Each needs a one-time download; the files live
outside the repo (in `~/.peter/`) and are never pushed.

**Piper Hindi voice** — a more natural voice than the Windows default:

1. `pip install piper-tts` (and `espeak-ng` — on Windows install it
   from https://github.com/espeak-ng/espeak-ng/releases; on the phone
   `pkg install espeak-ng`).
2. Download the voice once (~63 MB):
   `hi_IN-pratham-medium.onnx` + `hi_IN-pratham-medium.onnx.json`
   from https://huggingface.co/rhasspy/piper-voices/tree/main/hi/hi_IN/pratham/medium
   into `~/.peter/piper/`.
3. Run `python main.py --tts piper` or say "piper voice". Say
   "normal voice" to go back. When Piper or the voice is missing Peter
   says so and uses the normal voice.

**"Hey Peter" hotword model** — a trained model already ships in the
repo (`models/hey-peter.onnx.b64` — base64 text, because binary files
cannot go through the snapshot push). Decode it once after downloading:

```
base64 -d models/hey-peter.onnx.b64 > ~/.peter/hey-peter.onnx
```

Then `--wake-word` works out of the box once you
`pip install openwakeword onnxruntime`. It was trained on
synthetic TTS voices, not on your voice: it catches held-out TTS
samples well (TPR 1.00) but false-triggers on "peter pan", and
real-voice accuracy is unvalidated. For a model trained on YOUR voice:

1. On the phone, run `bash android/scripts/record_hotword_samples.sh`
   and say "Hey Peter" ~10 times when asked.
2. Copy the WAVs to the laptop and run
   `python scripts/train_hotword.py --samples-dir <folder>`.
3. The model is saved to `~/.peter/hey-peter.onnx` (copy it to the
   phone's `~/.peter/` too). The script prints an honest TPR/FAR —
   ship it only if both look good.

**Speaker / voice check (EXPERIMENTAL)** — UPI, calls, SMS send and
expense deletes require the speaker to be you, once enrolled:

1. `pip install onnxruntime numpy`.
2. Download the model once (~26 MB):
   `voxceleb_resnet34_LM.onnx` from
   https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM
   into `~/.peter/`.
3. Say "meri awaaz seekho" and speak 3 short samples when asked.
   The embedding (numbers only, no audio) is stored locally in
   `voiceprint.json`, never pushed.
4. If the model is missing Peter falls back to the PIN gate; if the
   voice does not match he refuses. Honest limit: validated
   mechanically only — on synthetic voices the same/different margin
   is small, so treat this as an extra layer, not strong security.
   The PIN remains the real protection.

## College timetable

Copy `timetable.example.json` to `timetable.json` and fill in **your real** class timings (day → list of `{"time": "09:00", "subject": "DBMS"}`). The example has placeholder slots only — no timings were invented. "Good morning" and "morning briefing" then read today's classes. If `timetable.json` is missing or empty, Peter says so and the briefing still works.

## Laptop-phone sync

1. On the laptop: `python main.py sync export` (or say "sync export") — writes `peter-sync.json`.
2. Move that file to the phone yourself (USB cable, or send the file to yourself).
3. On the phone: say "sync import" (the file must be next to the phone script, or give the path: "sync import /path/to/peter-sync.json").
4. The other way round works the same ("sync export" on the phone, "sync import" on the laptop).

Merge is newest-wins per memory entry; reminders dedupe. Nothing is uploaded anywhere — no GitHub, no cloud. `memory.json` stays local-only and is never pushed.

## Gemini AI (optional, off by default)

For questions Peter cannot answer, Gemini can answer instead — only when you turn it on, and only with **your own key, stored only on your device**:

1. Get a free key at https://aistudio.google.com/app/apikey (Google AI Studio).
2. Either set the environment variable `PETER_GEMINI_API_KEY=your-key` or put the key alone in a file called `gemini_key.txt` next to `main.py` (gitignored, never pushed, never logged).
3. Run `python main.py --gemini` or say "gemini on". Say "gemini off" to stop it.

DuckDuckGo stays the default web fallback. Gemini answers are labelled "AI se" / "From Gemini AI" so you know the source. No screen-vision, no key in code.

## AI brain: on-device LLM + second brain (v3.5.0)

For questions Peter cannot answer any other way, a small AI model running **on this device** answers — no cloud, no API key, nothing leaves the device. The laptop runs it best (more RAM/CPU); the phone works too, but answers more slowly. The order is always: commands first → what you taught Peter → DuckDuckGo web search → **on-device LLM** → Gemini (only if you turned it on). LLM answers are labelled "on-device AI se" / "From on-device AI" so you know the source.

**One-time setup — the model (~1.0 GB, downloaded once):**

1. Install the runner:
   - Laptop: `pip install llama-cpp-python`
   - Phone (Termux): `pkg install cmake clang` then `pip install llama-cpp-python` — there is no prebuilt wheel for Android, so pip compiles llama.cpp from source; it takes a while, keep the phone charging.
2. Download the model once into `~/.peter/models/` (same folder on laptop and phone):
   ```
   mkdir -p ~/.peter/models && cd ~/.peter/models
   curl -L -o qwen2.5-1.5b-instruct-q4_k_m.gguf https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf
   ```
   Recommended model: **Qwen2.5-1.5B-Instruct, Q4_K_M** (~1.0 GB, needs ~2 GB free RAM while answering). Low-RAM phone? Use the ~380 MB **Qwen2.5-0.5B-Instruct, Q4_K_M** instead: https://huggingface.co/bartowski/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/Qwen2.5-0.5B-Instruct-Q4_K_M.gguf
3. Just ask Peter a question he cannot answer another way — the model loads on first use only, so startup stays fast. Say "llm off" to stop it, "llm status" to check whether the model is ready.

Without a model (or without `llama-cpp-python`) Peter simply skips the LLM step and says he does not know — a missing model is never faked, and real inference still needs the first download on his laptop/phone.

**Second brain — "mere notes me X kya hai":**

Peter can answer from your own files instead of the web:

1. Put `.txt`, `.md` or `.pdf` files in `~/peter-files/` (laptop and phone; change it with `PETER_FILES_DIR` or `peter_files_dir` in `config.json`).
2. Ask: "mere notes me DBMS kya hai" — Peter searches his local index and answers from your notes, quiz banks (`quiz/*.json` ships with the repo) and `notes.txt`. With the LLM downloaded, the answer is generated from your notes; without it, the best matching notes are quoted with the file they came from.
3. After adding files, say "rebuild my notes" to re-index.

Everything is local-only: the index is a SQLite file at `~/.peter/secondbrain.db`, your files stay in `~/peter-files/`, and nothing is ever uploaded or pushed. `my_info_private.json` (phone, date of birth, emails) is **never** indexed. PDFs need `pypdf` (`pip install pypdf`); without it a PDF is skipped and reported, never pretended to be read.

## Project structure

```
peter-voice-assistant/
├── main.py                 # Entry point (python main.py [--text])
├── peter.py               # Backwards-compatible launcher (v1)
├── peter/
│   ├── __init__.py         # Version
│   ├── assistant.py        # The loop: listen → route → respond
│   ├── skills.py           # All command handlers (the registry)
│   ├── speech.py           # Microphone + voice (lazy imports, TTS fallback, VAD listen)
│   ├── config.py           # config.json + environment overrides
│   ├── logging_config.py   # Logs to peter.log + console
│   ├── features.py         # Pure helpers (timer, alarm, timetable, units, memory, ...)
│   ├── strings.py          # Spoken replies in English + Hindi + Bhojpuri
│   ├── vad.py              # Real voice-activity detection (webrtcvad)
│   ├── gemini.py           # Optional Gemini AI fallback (off by default)
│   ├── offline.py          # Offline recognition with Vosk
│   ├── llm.py              # On-device LLM brain (llama.cpp, lazy-loaded, v3.5.0)
│   ├── secondbrain.py      # Second brain: local FTS5 index over your files (v3.5.0)
│   ├── sync.py             # Laptop-phone sync (local file, nothing uploaded)
│   ├── suggest.py          # "Did you mean?" suggestions (v3.3.0)
│   ├── contacts.py         # Contact lookup by name (v3.3.0)
│   ├── expenses.py         # Expense tracking, local only (v3.3.0)
│   ├── deadlines.py        # Assignment deadlines + exam countdown (v3.3.0)
│   ├── study.py            # Pomodoro focus sessions (v3.3.0)
│   ├── hotword.py          # OpenWakeWord "Hey Peter" model (v3.3.0)
│   ├── piper_tts.py        # Piper natural Hindi voice (v3.3.0)
│   ├── dashboard.py        # Local web dashboard + POST /command for the Android app (v3.3.0, /command v3.5.0)
│   ├── voiceprint.py       # Speaker verification, EXPERIMENTAL (v3.3.0)
│   ├── train.py            # Train / PNR status, key-based provider (v3.4.0)
│   ├── quiz.py             # Quiz mode question banks + scoring (v3.4.0)
│   ├── ocr.py              # Photo OCR via Tesseract (v3.4.0)
│   ├── sos.py              # Emergency contact + SOS message (v3.4.0)
│   ├── alarms.py           # Daily recurring alarms + snooze (v3.4.0)
│   ├── habits.py           # Habit tracker + streaks (v3.4.0)
│   ├── diary.py            # Daily diary from local data (v3.4.0)
│   ├── nudges.py           # Proactive timetable/deadline nudges (v3.4.0)
│   ├── telegram_bot.py     # Peter on Telegram, long-polling (v3.4.0)
│   ├── youtube_stats.py    # YouTube Data API v3 channel stats (v3.4.0)
│   ├── gmail.py            # Gmail unread via IMAP, app password (v3.4.0)
│   ├── conversation.py     # Multi-turn session context (v3.4.0)
│   ├── knowledge.py        # profile loader (local profile → repo file → example)
│   ├── hud.py              # Tkinter HUD dashboard
│   └── utils.py            # Pure helpers (calculator, topic parsing)
├── models/
│   └── hey-peter.onnx.b64  # Shipped "Hey Peter" hotword model, base64 (v3.3.0)
├── scripts/
│   └── train_hotword.py    # Train a hotword model on your own voice (v3.3.0)
├── android/
│   ├── peter_android.py    # The whole phone assistant (one script)
│   ├── boot/               # Termux:Boot auto-start script (v3.3.0)
│   ├── scripts/            # Phone helper scripts (v3.3.0)
│   └── shortcuts/          # Termux:Widget one-tap launchers
├── android-app/            # Real Android app (Kotlin, v3.5.0) — see android-app/README.md
│   ├── app/src/main/java/com/peter/voiceassistant/  # MainActivity, PeterClient, ChatAdapter
│   ├── app/src/main/res-icons/  # Launcher icons as base64 text (decoded at build time)
│   └── tools/build-manual.sh + decode-icons.sh  # Plain-tools APK build (Gradle does not run in this VM)
├── knowledge.json          # Your local profile facts (gitignored, never pushed)
├── knowledge.example.json  # Placeholder profile template (placeholders only)
├── quiz/                   # Quiz question banks: dbms, networks, python (v3.4.0)
├── my_train.example.json   # Copy to my_train.json, fill your real PNR (v3.4.0)
├── timetable.example.json  # Copy to timetable.json, fill your real classes
├── contacts.example.json   # Copy to contacts.json, fill your real contacts (v3.3.0)
├── tests/
│   ├── test_skills.py      # pytest tests, no mic/internet needed
│   ├── test_features.py    # Feature helpers + HUD + speech tests
│   ├── test_knowledge.py   # Knowledge base tests
│   ├── test_vad.py         # Real VAD + segmenter (synthetic audio)
│   ├── test_strings.py     # Hindi/English/Bhojpuri reply parity
│   ├── test_sync.py        # Sync export/import + merge
│   ├── test_gemini.py      # Gemini fallback (mocked HTTP)
│   ├── test_offline.py     # Offline recognition (fake Vosk module)
│   ├── test_timetable.py   # Alarm parsing + timetable + Hindi dates
│   ├── test_v32.py         # v3.2.0 integration tests
│   ├── test_v33.py         # v3.3.0 integration tests
│   └── test_v34.py         # v3.4.0 integration tests (train, quiz, OCR, SOS,
│                           #   alarms, habits, diary, nudges, Telegram,
│                           #   YouTube, Gmail, battery saver, multi-turn)
│   ├── test_v35a.py        # v3.5.0 AI brain tests (LLM + second brain)
│   ├── test_v35b.py        # v3.5.0 dashboard /command tests (laptop + phone)
│   ├── test_v36a.py        # v3.6.0 Bucket A tests (LLM quality, grounding,
│   │                       #   streaming, latency, dashboard auth, recovery,
│   │                       #   routines, SMS parser, second brain, quiz)
│   └── test_privacy.py     # v3.6.0 privacy tests (repo secret grep,
│                           #   log scrubbing, 0600 modes, WAV deletion)
├── config.json             # Your local settings (gitignored, never pushed)
├── config.example.json     # Template settings (placeholders only)
├── requirements.txt        # Runtime dependencies
├── requirements-dev.txt    # + pytest and ruff
├── pyproject.toml          # Project metadata, pytest/ruff config
├── CHANGELOG.md
└── LICENSE                 # MIT
```

## Adding your own skill

In `peter/skills.py`, add a function and decorate it:

```python
@command(["remind me"], "Set a reminder")
def remind(ctx, query):
    ctx.say("Reminder feature coming soon.")
```

That is all — no other file needs to change. `ctx.say()` speaks, `ctx.ask()` asks a question and listens for the answer.

## Development

```
pip install -r requirements-dev.txt
python -m pytest tests/ -q   # run the tests
ruff check peter/ tests/    # lint
```

## Troubleshooting

- **"No microphone found"** — plug in a mic or headset, then Windows Settings → Privacy & security → Microphone → allow desktop apps.
- **PyAudio install fails** — make sure you used `pipwin install pyaudio`, and that Python is 3.11 (not 3.13+).
- **Peter doesn't understand me** — speak a little slower and closer to the mic; noisy rooms make it harder. Voice recognition needs internet.
- **Voice is too fast or slow** — change `voice_rate` in `config.json` (lower = slower).
- **"Could not reach the internet"** — check Wi-Fi; voice recognition needs internet.
- **Something went wrong?** — check `peter.log` in the project folder; it records every command and error.

## Privacy

Peter never sends your voice, notes or screenshots anywhere. Notes and screenshots stay in this folder on your laptop. The only internet calls are Google speech recognition, Wikipedia, wttr.in weather, api.ipify.org, Google News RSS, open.er-api.com (currency), dictionaryapi.dev, DuckDuckGo instant answers, Cricinfo RSS, MyMemory translation and the Cloudflare speed test — the services behind the commands you ask for. `memory.json`, `history.json`, `schedules.json`, `timetable.json`, `gemini_key.txt`, `peter-sync.json` and `my_info_private.json` are local-only and never pushed.

**Your profile is local-only (v3.8.1).** The repo is public, so no personal data belongs in it: `knowledge.json` and `config.json` are gitignored and never pushed. Your details live only in your own `~/.peter/profile/` folder (or in a `knowledge.json` / `config.json` next to the project files); the repo ships only the `knowledge.example.json` / `config.example.json` templates with placeholders. Note: values pushed in earlier releases (up to v3.8.0) still exist in the repo's git history — sanitising the current files does not rewrite history.

**Gemini AI fallback (optional, off by default).** Turned on only with `--gemini` or "gemini on", it sends only the question text to Google's Gemini API with your own key (stored only on your device, never logged). It never sees your screen. DuckDuckGo stays the default web fallback.

**AI brain (v3.5.0).** The on-device LLM runs entirely on your laptop/phone: no question, note or file ever leaves the device for it. The model file lives in `~/.peter/models/`, the second-brain index in `~/.peter/secondbrain.db`, and your files in `~/peter-files/` — all local-only, never pushed. `my_info_private.json` is never indexed.

## Roadmap

- Reminders that survive a restart (Termux:Boot / Windows Task Scheduler)

## License

MIT — see [LICENSE](LICENSE).
