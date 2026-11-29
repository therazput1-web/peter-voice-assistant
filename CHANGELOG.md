# Changelog

All notable changes to JARVIS are documented here.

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
