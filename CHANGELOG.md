# Changelog

All notable changes to Peter are documented here.

## 3.0.0 — 29 Nov 2026

- Renamed JARVIS → Peter everywhere: assistant name, greetings, package
  `jarvis/` → `peter/`, launcher `peter.py`, `android/peter_android.py`,
  project name `peter-voice-assistant`; repo renamed to
  `therazput1-web/peter-voice-assistant` (stays private)
- Personal knowledge: `knowledge.json` with Alex's safe profile facts
  (name, hometown, college, course, YouTube, bots, Gemini GID, training);
  Peter answers "mera naam kya hai", "mera goal kya hai", "who is Alex" and
  more from it — and says it does not know instead of inventing facts.
  A local-only `my_info_private.json` (phone, date of birth, emails) is
  gitignored and never pushed.
- Phone security (Android only): link safety check (SAFE / SHAK / KHATRA,
  rule-based, never opens the link), phone security status (only what can be
  checked without root), password strength check (never stored or sent),
  Peter PIN lock for call/SMS/UPI (hash in `peter_config.json`, phone only)
- Malware scan (Android only): basic static check of APK files in Downloads
  (dangerous permission combos, fake system-app package names) with
  SAFE / SUSPICIOUS verdicts — NOT a full antivirus; real protection is
  Google Play Protect + Play Store only
- New features, laptop + phone: timer/alarm, news headlines (Google News RSS,
  no key), currency converter (open.er-api.com, no key), dictionary
  (dictionaryapi.dev, no key), unit converter (length/weight/temperature),
  motivational quotes, Roman-Hindi command words (samay, mausam, kholo...),
  time-based greetings, open a file by name; laptop system status now also
  reports disk usage (psutil)
- Phone extras: take a photo, location, clipboard read/write, vibrate,
  WhatsApp message via wa.me intent (opens the chat, you send it yourself)
- UPI payments (phone only): "pay <amount> to <name or UPI ID>" confirms
  first, then opens a prefilled `upi://pay` link in your UPI app — you
  complete it with your own UPI PIN inside the app. Peter NEVER asks for,
  stores, types or handles the UPI PIN and NEVER auto-sends money.
  Saved payees live in a phone-only `payees.json` (gitignored, never pushed);
  amounts above ₹1000 need a second confirmation
- Home-screen shortcut (phone): `android/shortcuts/peter.sh` (voice) and
  `peter-text.sh` (text mode) for Termux:Widget — copy to `~/.shortcuts/`,
  add the widget, tap to start Peter. A real APK icon is out of scope
- Fixed routing: the greeting ("hello") is now registered last, so it no
  longer swallows commands that contain the word hello ("play hello",
  "whatsapp 9876543210 hello", "copy hello to clipboard")
- JARVIS-analysis batch (same 3.0.0 build): wake word "Hey Peter" (laptop,
  `--wake-word`; phone skipped — continuous listening would drain the
  battery), conversation mode (`--conversation`, ~8s follow-up listen),
  "remember this" teach-me memory (`memory.json`, local only), DuckDuckGo
  web Q&A fallback for unmatched questions (labelled "from the web"),
  "what can you do" help (auto-generated from the skill registry), command
  history (`history.json`, local only), local music playback from ~/Music,
  internet speed test, daily reminders (schedule file + background thread,
  fires while Peter runs), Tkinter HUD dashboard (`--hud`, stdlib only),
  brightness control (screen-brightness-control, Windows only), window
  management (pygetwindow, Windows only), Google Maps directions, translate
  (MyMemory, no key), cricket scores (Cricinfo RSS, live), voice choice
  (cycles Windows SAPI voices / TTS engines), notes search, simplified
  barge-in (sentence-chunked TTS with a stop flag — true full-duplex
  barge-in is not feasible), Wi-Fi status (netsh / termux-wifi-info)
- Phone extras in the same batch: wallpaper change (random image from a
  Wallpapers folder via termux-wallpaper), hourly battery/time
  announcements (background thread while running)
- Wikipedia now falls back to the DuckDuckGo web answer when the Wikipedia
  package is missing or finds nothing, instead of giving up
- Dropped: Gemini AI fallback — left out on purpose (needs an API key on
  the laptop and would send screen contents to Google for vision; the
  key-free DuckDuckGo fallback covers unmatched questions instead)
- Tests: 119 passing (was 16) — knowledge, link checker, password strength,
  PIN, malware scan with fake APKs, timer/units/currency/dictionary/Hindi,
  UPI link builder + double confirmation, shortcuts, memory/history/
  scheduler, web Q&A, music, speed, brightness, windows, directions,
  translate, Wi-Fi, notes search, HUD, barge-in, wake word

## 2.1.0 — 29 Nov 2026

- Android (Termux) version: `android/jarvis_android.py` — one self-contained
  script for Alex's phone (Galaxy A15 5G)
- Voice via `termux-microphone-record` + Google speech recognition, answers
  with `termux-tts-speak`; `--text` mode for testing without a mic
- Phone skills: call (opens dialler), SMS (opens Messages prefilled),
  flashlight, media volume, battery, system status, reminders (while running)
- Social media: opens Instagram/Facebook/WhatsApp and saves post drafts to
  `post-draft.txt` — JARVIS drafts, only you press Post (auto-posting is not
  possible and is not faked)
- Honest limits, documented in `android/README.md`: no power-off without
  root, no screen lock from Termux, reminders need the script running
- Tests for the Android pure helpers (`tests/test_android.py`)

## 2.0.0 — 29 Nov 2026

- Professional rebuild: a proper Python package (`jarvis/`) instead of one big file
- Command registry — every skill is a small registered handler; adding a new
  skill means adding one function, no other file changes
- `--text` mode: type commands instead of speaking (no microphone needed,
  and the same path the tests use)
- `--version` and `--config` flags; activity is logged to `jarvis.log`
- New skills: system status (battery, CPU, memory) and public IP address
- Tests for the pure logic (`tests/`, run with `pytest`)
- `pyproject.toml`, MIT licence and this changelog
- Fixed: "what is 45 * 12" used to go to Wikipedia instead of the calculator

## 1.0.0 — 29 Nov 2026

- First version: single-file assistant — time, date, open sites/apps, search,
  play on YouTube, Wikipedia, weather, jokes, calculate, notes, screenshot,
  volume, lock screen, shutdown/restart with voice confirmation
