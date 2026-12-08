"""Peter for Android (Termux) — voice assistant for your phone.

Runs in Termux on Android. Speak a command, Peter listens and acts.

Setup (see android/README.md for the full guide):
    1. Install Termux AND Termux:API from F-Droid (not the Play Store).
    2. In Termux:  pkg install python termux-api flac
                    pip install -r android/requirements.txt
    3. Run:  python android/peter_android.py
    4. No microphone handy?  python android/peter_android.py --text

How voice works here: the script records with ``termux-microphone-record``
(Termux:API) until you stop speaking — real voice-activity detection
(webrtcvad, on-device) decides when you finished, so a pause mid-sentence
does not cut you off (max 30 seconds per command). Speech is recognised
with Google speech recognition (Hindi first, then English), and Peter
answers out loud with ``termux-tts-speak``. Replies are in Hindi by
default; use ``--lang en`` for English. ``--offline`` uses on-device
Vosk recognition instead (needs a model, see README), and ``--wake-word``
waits for "Hey Peter" first (off by default, uses more battery).

Honest limits (also in android/README.md):
- No power-off: Android does not let any normal app switch the phone off
  without root. Peter tells you so instead of pretending.
- No screen lock: there is no reliable non-root way to lock the screen from
  Termux. Use the power button.
- No auto-posting: Peter can open Instagram/Facebook/WhatsApp and save a
  post draft for you, but only you can press Post inside those apps.
- Reminders only fire while this script is running.
- Voice replies need the phone's text-to-speech engine and the Termux:API
  app to respond; if termux-tts-speak fails, Peter falls back to espeak-ng
  and then gTTS automatically, and only goes text-only when all three fail.
- The wake word ("--wake-word") uses a real on-device OpenWakeWord
  "Hey Peter" model when one is decoded on the phone (see README),
  and falls back to the v3.2.0 energy-gated spotter when no model is
  found: a loud TV can wake the spotter, and it uses more battery
  than idle. It is off by default.
- Offline mode needs a Vosk model downloaded once (see README); without
  it Peter says so and uses Google recognition instead.
- Fetched content (news headlines, Wikipedia text, web answers, English
  jokes) stays in its source language; only Peter's own replies are
  translated.
- v3.4.0: train status needs a provider API key (free no-key sources
  were tested 30 Nov 2026 and all fail); photo OCR needs one install
  (`pkg install tesseract`); emergency SOS sends a real SMS with live
  location and is NOT PIN-gated by design; Telegram needs its own bot
  from BotFather (NOT the existing @example_bot); YouTube stats and
  Gmail need their own key / app password (see android/README.md).
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import email
import email.header
import email.utils
import hashlib
import hmac
import imaplib
import html
import http.client
import http.server
import json
import logging
import math
import os
import random
import re
import secrets
import shutil
import socketserver
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from logging.handlers import RotatingFileHandler
from urllib.parse import quote_plus, urlencode

from pa_config import (__version__, __author__)  # noqa: E402,F401  (7.1 re-export)
from pa_data import (PIPER_VOICE_NAMES, RECOGNITION_LANGUAGES, _TIME_UNITS, _TIMER_RE, _UNIT_RE, _CURRENCY_ALIASES, _CURRENCY_RE, QUOTES, BHOJPURI_QUOTES, HINDI_QUOTES, HINDI_JOKES, HINDI_WORDS, _HINDI_WORD_RE, BHOJPURI_WORDS, _BHOJPURI_PHRASES, DEVANAGARI_WORDS, _DEVANAGARI_WORD_RE, _REMEMBER_RE, _SCHEDULE_RE, _QUESTION_WORDS, _PING_RE, LANG_CODES, _TRANSLATE_RE, _ALARM_RE, PNR_RE, TRAIN_NO_RE, _SOS_NUMBER_RE, _MORE_PHRASES, _REMEMBER_PHRASES, _WEATHER_PRONOUN_RE, ACTIVE_TIMERS, ACTIVE_ALARMS, SITES, APP_INTENTS)  # noqa: E402,F401  (7.1 re-export)
from pa_config import (BASE_DIR, NOTES_PATH, REMINDERS_PATH, DRAFTS_PATH, REC_PATH, REC_PATH_16K, LOG_PATH, PROFILE_DIR, REPO_ROOT, PIN_CONFIG_PATH, PAYEES_PATH, EXPENSES_PATH, DEADLINES_PATH, CONTACTS_PATH, STUDY_PATH, VOICEPRINT_PATH, PETER_HOME, HOTWORD_MODEL_NAMES, PIPER_VOICE_DIR, VOICEPRINT_MODEL_NAMES, USER_NAME, ASSISTANT_NAME, LANGUAGE, RECORD_SECONDS, MAX_RECORD_SECONDS, SPEECH_WAIT_SECONDS, SILENCE_AFTER_SPEECH_SECONDS, SPEECH_RMS_THRESHOLD, TTS_TIMEOUT, MEMORY_PATH, HISTORY_PATH, SCHEDULES_PATH, TIMETABLE_PATH, GEMINI_KEY_FILE, SYNC_DEFAULT_FILE, SYNC_APP, SYNC_VERSION, HABITS_PATH, ALARMS_PATH, SOS_PATH, MY_TRAIN_PATH, TRAIN_KEY_FILE, TELEGRAM_TOKEN_FILE, YOUTUBE_KEY_FILE, GMAIL_CREDS_FILE, QUIZ_DIR, YOUTUBE_CHANNEL_ID, TRAIN_PNR_URL, TRAIN_LIVE_URL, IMAGE_EXTS, TELEGRAM_API_BASE, GMAIL_IMAP_HOST, GMAIL_IMAP_PORT, MAX_TURNS, VOSK_MODEL_DIR_NAMES, SUGGEST_MIN_RATIO, SUGGEST_MIN_WORD_RATIO, SUGGEST_MAX_WORD_LEN_DIFF, CONTACT_MIN_RATIO, HOTWORD_MODEL_FRAMES, HOTWORD_MODEL_FEATURES, HOTWORD_DEFAULT_THRESHOLD, VOICEPRINT_EMBEDDING_DIM, VOICEPRINT_VERIFY_THRESHOLD, VOICEPRINT_ENROLL_SAMPLES, DASHBOARD_PORT, MAX_COMMAND_LENGTH, MAX_COMMAND_BODY, DEFAULT_TOKEN_PATH, TOKEN_HEADER, RATE_LIMIT_PER_SECOND, RATE_LIMIT_WINDOW_S)  # noqa: E402,F401  (7.1 re-export)


# Personal knowledge: per-user local profile first, then the repo root
# (backwards compatibility — a local knowledge.json there is gitignored,
# never pushed), then the shipped knowledge.example.json template
# (placeholders only). Personal data lives in the user's own profile
# under ~/.peter/profile/, never in the repo. PETER_PROFILE_DIR
# overrides the profile location (used by tests).
# KNOWLEDGE_PATH / KNOWLEDGE_EXAMPLE_PATH / PRIVATE_PATH come from
# the pa_core.knowledge import below (same repo-root paths).
# Optional local PIN config (phone only, gitignored, never in the repo).
# Saved UPI payees (phone only, gitignored, never in the repo).
# v3.3.0 local-only files (phone only, gitignored, never in the repo).
# Same formats as the laptop side so sync can move them (see peter/sync.py).
# Downloaded ML models live in ~/.peter/ on the device, never in the repo.
# The one exception is the shipped "Hey Peter" hotword model, which ships
# as base64 TEXT (models/hey-peter.onnx.b64) and is decoded once on the
# phone — the binary models/hey-peter.onnx is never in the repo.

# Speech recognition tries Hindi first, then English (see
# recognition_languages). TTS speaks the reply language.
# Fixed-length recording (fallback when live monitoring cannot run).
# Continuous listening: stop this long after speech ends, wait this long
# for speech to start, and never record longer than this per command.
# RMS level (16-bit PCM scale, max 32768) above which a chunk counts as
# speech. Quiet-room noise is far below this; normal speech is far above.
# termux-tts-speak runs in a background thread, so it can never block the
# main loop; a single call may take at most this long.

log = logging.getLogger(__name__)




# --------------------------------------------------------------------------
# Pure helpers (covered by tests/test_android.py)
# --------------------------------------------------------------------------

# Core replies, Hindi by default. Only the listed core messages are
# translated — skill-specific replies (jokes, Wikipedia summaries, news,
# UPI, PIN, security) stay in their source language for now.
from pa_core.strings_data import STRINGS



# Pure helpers used by the extra commands live in pa_extra
# (moved verbatim, P6 item 129).
from pa_extra import (
    _BHOJPURI_MONTHS,
    _BHOJPURI_WEEKDAYS,
    _HINDI_MONTHS,
    _HINDI_WEEKDAYS,
    _LENGTH_TO_METRE,
    _TEMPERATURE,
    _WEIGHT_TO_GRAM,
    _bhojpuri_daypart,
    _convert_temperature,
    _hindi_daypart,
    _lang_of,
    convert_units,
    format_duration,
    format_date_bhojpuri,
    format_date_hindi,
    format_time_bhojpuri,
    format_time_hindi,
)




def flac_available() -> bool:
    """True when the `flac` binary is installed (needed by SpeechRecognition)."""
    return shutil.which("flac") is not None


def load_lang_preference() -> str:
    """Reply language: peter_config.json "lang" if set, else Hindi.

    The config file is phone-only (gitignored); a missing or broken file
    simply means Hindi.
    """
    try:
        with open(PIN_CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("lang") in ("hi", "en", "bho"):
            return data["lang"]
    except (OSError, ValueError):
        pass
    return "hi"


# --- continuous listening: audio energy (dependency-free) -------------------









# --- real voice-activity detection (v3.2.0) ---------------------------------
# v3.1.0 decided speech vs silence by RMS loudness — a pause mid-sentence
# could cut a command short and steady noise could hold the mic open.
# webrtcvad (free, on-device, no key) decides per 20 ms frame instead.
# The recorder's WAV is usually 44.1 kHz, which webrtcvad does not accept
# (8000/16000/32000/48000 only), so new audio is resampled to 16 kHz in
# pure Python first (linear interpolation — good enough for detection).















from pa_core.core import (
    _ARITHMETIC,
    extract_topic,
    parse_phone_number,
    parse_reminder,
    safe_calculate,
)


# --------------------------------------------------------------------------
from pa_core import knowledge as _knowledge_mod
from pa_core.knowledge import (
    KNOWLEDGE_EXAMPLE_PATH,
    KNOWLEDGE_PATH,
    PRIVATE_PATH,
    answer_about_user,
    load_knowledge_file,
    short_bio,
)


def load_knowledge() -> dict:
    """Load the profile knowledge (see ``pa_core.knowledge``).

    Thin wrapper: tests patch ``PROFILE_DIR`` / ``KNOWLEDGE_PATH`` on
    THIS module, so the ``pa_core`` globals are synced from here on
    every call before delegating.
    """
    _knowledge_mod.PROFILE_DIR = PROFILE_DIR
    _knowledge_mod.KNOWLEDGE_PATH = KNOWLEDGE_PATH
    _knowledge_mod.KNOWLEDGE_EXAMPLE_PATH = KNOWLEDGE_EXAMPLE_PATH
    return _knowledge_mod.load_knowledge()


def load_private_info() -> dict:
    """Load the local-only private facts (see ``pa_core.knowledge``)."""
    _knowledge_mod.PROFILE_DIR = PROFILE_DIR
    _knowledge_mod.PRIVATE_PATH = PRIVATE_PATH
    return _knowledge_mod.load_private_info()
KNOWLEDGE = load_knowledge()
PRIVATE_INFO = load_private_info()


# --------------------------------------------------------------------------
from pa_core.security import (
    URL_RE,
    check_link,
    password_strength,
)
# Peter PIN lock — a simple PIN for sensitive actions (call / SMS).
# The PIN itself is never stored: only its salted scrypt/Argon2id
# hash lives in peter_config.json on the phone (gitignored, never in
# the repo). Legacy unsalted SHA-256 hashes still verify, and are
# re-hashed on the next successful unlock (see peter/pin.py).
# --------------------------------------------------------------------------

from pa_core.pin import PIN_ATTEMPTS_FILENAME, PinSession, hash_pin, needs_rehash
from pa_core.pin import verify_pin as _verify_pin_new






def load_pin_hash() -> str:
    """The stored PIN hash: ``pin_hash`` (new) or ``pin_sha256`` (legacy)."""
    config = load_knowledge_file(PIN_CONFIG_PATH)
    for key in ("pin_hash", "pin_sha256"):
        value = config.get(key, "")
        if isinstance(value, str) and value:
            return value
    return ""


# Malware scan lives in pa_core.apk_scan (moved verbatim, P6 item 129).
from pa_core.apk_scan import (
    DANGEROUS_COMBOS,
    SUSPICIOUS_PACKAGE_WORDS,
    _apk_strings,
    _guess_package,
    _manifest_tokens,
    default_downloads_folder,
    scan_apk_file,
    scan_apks_in_folder,
)


# --------------------------------------------------------------------------
# Phone security status — only what can be checked without root.
# Anything that cannot be read says so honestly; there is no faked
# overall secure/insecure verdict.
# --------------------------------------------------------------------------

def get_phone_security_status() -> list:
    """Facts that can be checked without root. Returns [(label, value)]."""
    facts = []
    ok, out = run_cmd(["getprop", "ro.crypto.state"], timeout=10)
    if ok and out.strip():
        state = out.strip().lower()
        if state == "encrypted":
            facts.append(("Encryption", "On (encrypted)"))
        else:
            facts.append(("Encryption", f"State: {state}"))
    else:
        facts.append(("Encryption", "Could not determine (getprop not available)"))
    if on_termux():
        facts.append(("Termux:API", "Available"))
    else:
        facts.append(
            ("Termux:API", "Not installed — install Termux:API from F-Droid for voice and device features")
        )
    facts.append(
        ("Screen lock", "Could not determine without root — check Settings > Security > Screen lock yourself")
    )
    facts.append(
        ("Google Play Protect", "Could not determine from Termux — check Play Store > Profile > Play Protect yourself")
    )
    return facts


# --------------------------------------------------------------------------
# Extra features — pure helpers (timer, news, currency, dictionary, units,
# quotes, Hindi words, greetings, file search, UPI). Mirrors
# peter/features.py on the laptop; kept dependency-free so they are testable.
# --------------------------------------------------------------------------




































# --------------------------------------------------------------------------
# Bhojpuri command words (v3.3.0) — Roman Bhojpuri -> the English words
# Peter understands. Same table as the laptop side (peter/features.py).
# There is no native Bhojpuri TTS engine, so Bhojpuri replies are written
# in Roman script and read by the Hindi TTS voice: intelligible, but not
# a native Bhojpuri voice.
# --------------------------------------------------------------------------








# Devanagari spellings of the Roman-Hindi command words Peter understands.
# Google's hi-IN recognition returns Devanagari ("समय क्या है"); mapping
# those words back to Roman keeps the existing command matching working.
# Words not in this table pass through unchanged.







# --------------------------------------------------------------------------
# UPI payments — the ONLY safe and real way.
#
# Peter NEVER asks for, stores, types or handles the UPI PIN, and NEVER
# auto-sends money. Peter only builds a prefilled UPI payment link
# (upi://pay?pa=...&pn=...&am=...&cu=INR) and opens it with termux-open,
# so the user's own UPI app (Google Pay / PhonePe / Paytm) opens with the
# amount and recipient already filled in. The USER then completes the
# payment inside that app with his own UPI PIN. No app or script can
# submit a UPI PIN or authorise a transaction — the PIN only works inside
# the UPI app's own secure screen — and a spoken PIN could be overheard
# or recorded, so Peter must never ask for it.
# --------------------------------------------------------------------------

from pa_core.upi import (
    MAX_UPI_AMOUNT,
    build_upi_link,
    confirmations_needed,
    is_valid_upi_id,
    parse_payment_command,
    resolve_payee,
)


def load_payees() -> dict:
    """Saved payees from the phone-only payees.json ({} when absent)."""
    try:
        with open(PAYEES_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_payee(name: str, upi_id: str) -> bool:
    """Save a payee name -> UPI ID on this phone only. False when invalid."""
    if not is_valid_upi_id(upi_id):
        return False
    payees = load_payees()
    payees[name.strip().lower()] = upi_id.strip()
    try:
        with open(PAYEES_PATH, "w", encoding="utf-8") as f:
            json.dump(payees, f, indent=2)
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------
# v3.0.0 (JARVIS-analysis batch) — teach-me memory, history, scheduler,
# web Q&A, directions, translate, cricket, Wi-Fi, notes search, wallpaper.
# Mirrors peter/features.py on the laptop.
# --------------------------------------------------------------------------






# Local JSON stores live in pa_core.local_stores (moved verbatim, P6 item 129).
from pa_core.local_stores import load_json_file, save_json_file



















































# --------------------------------------------------------------------------
# v3.2.0 — alarm clock, timetable, sync, Gemini, offline recognition
# --------------------------------------------------------------------------

# Optional Gemini key file (phone only, gitignored, never in the repo).







def load_timetable(path: str = TIMETABLE_PATH) -> dict:
    """College timetable JSON: {"monday": [{"time": "09:00", "subject": ...}]}."""
    data = load_json_file(path)
    return data if isinstance(data, dict) else {}




# --- laptop <-> phone sync (nothing is uploaded anywhere) -------------------
# Same file format as peter/sync.py on the laptop: the user moves the file
# himself (USB, cable, or sending the file) and runs sync import there.











def export_sync_file(out_path: str) -> str | None:
    """Write a sync file from the local memory + schedules. Path or None."""
    memory = load_json_file(MEMORY_PATH)
    if not isinstance(memory, dict):
        memory = {}
    schedules = load_json_file(SCHEDULES_PATH)
    if not isinstance(schedules, list):
        schedules = []
    reminders = []
    if os.path.exists(REMINDERS_PATH):
        try:
            with open(REMINDERS_PATH, encoding="utf-8") as f:
                reminders = [line.strip() for line in f if line.strip()]
        except OSError:
            reminders = []
    habits_raw = load_json_file(HABITS_PATH)
    habits = habits_raw.get("habits", {}) if isinstance(habits_raw, dict) else {}
    alarms = load_json_file(ALARMS_PATH)
    if not isinstance(alarms, list):
        alarms = []
    payload = build_sync_data(memory, schedules, reminders, habits, alarms)
    if save_json_file(out_path, payload):
        return out_path
    return None


def import_sync_file(in_path: str) -> dict | None:
    """Merge a sync file into the local memory + schedules. Counts or None."""
    try:
        with open(in_path, encoding="utf-8") as f:
            incoming = json.load(f)
    except (OSError, ValueError):
        return None
    memory = load_json_file(MEMORY_PATH)
    if not isinstance(memory, dict):
        memory = {}
    schedules = load_json_file(SCHEDULES_PATH)
    if not isinstance(schedules, list):
        schedules = []
    memory, schedules, new_reminders, counts = merge_sync_data(
        memory, schedules, incoming
    )
    if not save_json_file(MEMORY_PATH, memory) or not save_json_file(SCHEDULES_PATH, schedules):
        return None
    local_raw = load_json_file(HABITS_PATH)
    local_habits = local_raw.get("habits", {}) if isinstance(local_raw, dict) else {}
    incoming_habits = incoming.get("habits") or {}
    if isinstance(incoming_habits, dict) and "habits" in incoming_habits:
        incoming_habits = incoming_habits.get("habits") or {}
    merged_habits, added_habits = merge_habit_data(local_habits, incoming_habits)
    counts["habits"] = added_habits
    # Only write the file when something merged in or it already
    # exists — importing an old sync file must not create empty
    # habits/alarms files on the device.
    if added_habits or os.path.exists(HABITS_PATH):
        save_json_file(HABITS_PATH, {"habits": merged_habits})
    local_alarms = load_json_file(ALARMS_PATH)
    if not isinstance(local_alarms, list):
        local_alarms = []
    merged_alarms, added_alarms = merge_alarm_lists(
        local_alarms, incoming.get("alarms") or []
    )
    counts["alarms"] = added_alarms
    if added_alarms or os.path.exists(ALARMS_PATH):
        save_json_file(ALARMS_PATH, merged_alarms)
    if new_reminders:
        try:
            with open(REMINDERS_PATH, "a", encoding="utf-8") as f:
                for line in new_reminders:
                    f.write(line + "\n")
        except OSError:
            pass
    return counts


# ------------------------------------------------------------- v3.4.0
# Train status, quiz mode, photo OCR, emergency SOS, snooze +
# recurring alarms, habits + diary, proactive nudges, Telegram,
# YouTube stats, Gmail, fast startup (lazy heavy imports) and
# multi-turn conversation. Mirrors the laptop modules in peter/
# (train.py, quiz.py, ocr.py, sos.py, alarms.py, habits.py,
# diary.py, nudges.py, telegram_bot.py, youtube_stats.py,
# gmail.py, conversation.py, sync.py) — same file formats and
# matching rules — only the phone parts differ (Termux:API,
# notifications, run_cmd). Everything here is stdlib-only at
# import time: no new heavy top-level imports (fast startup).
#
# Local-only files (phone only, gitignored, never in the repo):
# habits.json, alarms.json, emergency_contact.json, my_train.json,
# train_key.txt, telegram_token.txt, youtube_key.txt,
# gmail_creds.json. Tokens/keys/passwords are never logged.

# v3.4.0 local-only files (phone only, gitignored, never in the repo).
# Same formats as the laptop side so sync can move them (see peter/sync.py).
# Question banks ship in the repo root (quiz/*.json), one level up.
# the user's public smg channel — a public identifier, not a secret.






# ------------------------------------------------------------- train
# RailwayAPI v2 (free tier) endpoints, same as peter/train.py.
# Honest position: the free no-key sources were tested live on
# 30 Nov 2026 and all fail (etrain.info 404, confirmtkt 404,
# railwayapi no-key unreachable, ixigo 403), so a key is required.
# Live data depends on the provider and may be delayed.



def load_train_key(base_dir: str | None = None) -> str | None:
    """Train API key from the environment or the local key file.

    The key value is never logged.
    """
    base_dir = BASE_DIR if base_dir is None else base_dir
    key = os.environ.get("PETER_TRAIN_API_KEY", "").strip()
    if key:
        return key
    try:
        with open(os.path.join(base_dir, "train_key.txt"), encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        return None
    return key or None


def load_my_train(path: str | None = None) -> dict:
    """Saved train ({"pnr": ..., "train_no": ...}) or {} when unset."""
    path = MY_TRAIN_PATH if path is None else path
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    pnr = str(data.get("pnr") or "").strip()
    if PNR_RE.fullmatch(pnr):
        out["pnr"] = pnr
    train_no = str(data.get("train_no") or "").strip()
    if TRAIN_NO_RE.fullmatch(train_no):
        out["train_no"] = train_no
    return out


def save_my_train(path: str | None = None, pnr: str | None = None,
                  train_no: str | None = None) -> dict:
    """Save the PNR / train number. Returns the saved dict."""
    path = MY_TRAIN_PATH if path is None else path
    current = load_my_train(path)
    if pnr and PNR_RE.fullmatch(pnr):
        current["pnr"] = pnr
    if train_no and TRAIN_NO_RE.fullmatch(train_no):
        current["train_no"] = train_no
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=2)
    except OSError:
        return {}
    return current














# ------------------------------------------------------------- quiz
# Same banks and matching rules as peter/quiz.py.













# ------------------------------------------------------------- photo OCR
# Tesseract via run_cmd (same as peter/ocr.py). Needs one install:
# `pkg install tesseract` on Termux — Peter says so plainly when it
# is missing instead of pretending to have read the photo.



def tesseract_available() -> bool:
    """True when the `tesseract` binary is on this device."""
    return shutil.which("tesseract") is not None


def ocr_image(path: str, lang: str = "eng+hin", runner=None) -> str | None:
    """Text in an image, or None when it cannot be read.

    ``runner`` is a ``(args, timeout) -> (ok, stdout)`` callable like
    :func:`run_cmd` (tests pass a fake). Returns None when Tesseract
    is missing, the file is missing, or nothing readable is found.
    """
    if not path or not os.path.isfile(path):
        return None
    if runner is None and not tesseract_available():
        return None
    run = runner or run_cmd
    ok, out = run(
        ["tesseract", path, "stdout", "--psm", "6", "-l", lang], timeout=60
    )
    if not ok:
        return None
    text = " ".join((out or "").split())
    return text or None






# ------------------------------------------------------------- emergency SOS
# Same shapes as peter/sos.py. SOS is deliberately NOT PIN-gated and
# NOT voice-checked: asking for a PIN in an emergency would defeat
# its purpose. That tradeoff is stated plainly in the README.
# The SMS text is never logged (it is only passed to termux-sms-send).



def load_emergency_contact(path: str | None = None) -> dict | None:
    """Saved {"name", "number"} or None when unset."""
    path = SOS_PATH if path is None else path
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    name = str(data.get("name") or "").strip()
    number = re.sub(r"[\s\-]", "", str(data.get("number") or ""))
    if not name or not number:
        return None
    return {"name": name, "number": number}








def get_live_location_text() -> str | None:
    """Live location as a Google Maps link, or None when GPS fails."""
    ok, out = run_cmd(["termux-location", "-p", "gps", "-r", "once"], timeout=30)
    if not ok:
        return None
    try:
        data = json.loads(out)
        lat, lon = data["latitude"], data["longitude"]
    except (ValueError, KeyError, TypeError):
        return None
    return f"https://maps.google.com/?q={lat},{lon}"


# ------------------------------------------------------------- recurring alarms
# Same {"time", "label", "last_fired"} shape as peter/alarms.py.

















# ------------------------------------------------------------- habits
# Same {"habits": {name: {"done": [dates]}}} shape as peter/habits.py.















# ------------------------------------------------------------- daily diary
# Same shape as peter/diary.py: today from local files only.

def build_diary(today: datetime.date | None = None) -> dict:
    """Today's diary numbers, ready to be spoken.

    Returns {"date", "expenses_today", "expense_count", "pomodoros",
    "reminders_fired", "habits_done", "habits_total",
    "deadlines_soon": [{"subject", "date"}]}.
    """
    today = today or datetime.date.today()
    today_expenses = expenses_on(EXPENSES_PATH, today)
    schedules = load_json_file(SCHEDULES_PATH)
    fired = 0
    if isinstance(schedules, list):
        fired = sum(
            1
            for entry in schedules
            if isinstance(entry, dict)
            and entry.get("last_fired") == today.isoformat()
        )
    habits_path = HABITS_PATH
    return {
        "date": today.isoformat(),
        "expenses_today": total_expenses(today_expenses),
        "expense_count": len(today_expenses),
        "pomodoros": pomodoros_today(STUDY_PATH, today),
        "reminders_fired": fired,
        "habits_done": done_on(habits_path, today),
        "habits_total": len(list_habits(habits_path)),
        "deadlines_soon": upcoming_deadlines(
            DEADLINES_PATH, days=3, today=today
        ),
    }


# ------------------------------------------------------------- proactive nudges
# Same rules as peter/nudges.py: exam tomorrow/today, class within
# 30 minutes, deadline today / in 2 days. Cheap date arithmetic only.



# ------------------------------------------------------------- Telegram
# Same long-polling bridge as peter/telegram_bot.py (stdlib only).
# The token must NOT be his existing @example_bot token — that bot
# is a different assistant (n8n + Gemini); Peter on Telegram needs
# its own bot from BotFather. Voice notes are not supported yet.



def load_telegram_token(base_dir: str | None = None) -> str | None:
    """Bot token from the environment or the local token file.

    The token value is never logged.
    """
    base_dir = BASE_DIR if base_dir is None else base_dir
    token = os.environ.get("PETER_TELEGRAM_TOKEN", "").strip()
    if token:
        return token
    try:
        with open(os.path.join(base_dir, "telegram_token.txt"), encoding="utf-8") as f:
            token = f.read().strip()
    except OSError:
        return None
    return token or None


class TelegramBridge:
    """Long-polling Telegram bot that talks to Peter's command handler.

    ``handler`` is ``text -> reply | None``. ``opener`` is an
    injectable ``urlopen`` (tests pass a fake). ``send`` is injectable
    too (tests capture outgoing messages without HTTP).
    """

    def __init__(self, token: str, handler, api_base: str = TELEGRAM_API_BASE,
                 opener=None, send=None):
        self.token = token
        self.handler = handler
        self.api_base = api_base
        self.opener = opener or urllib.request.urlopen
        self._send = send
        self.offset = 0
        self._stop = threading.Event()

    def _url(self, method: str) -> str:
        return self.api_base.format(token=self.token, method=method)

    def _post_json(self, method: str, payload: dict) -> dict | None:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._url(method),
            data=data,
            headers={"Content-Type": "application/json"},
        )
        try:
            with self.opener(req, timeout=35) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
            log.warning("Telegram request failed: %s", method)
            return None

    def send_message(self, chat_id: int, text: str) -> bool:
        """Send one text message. Returns False on failure."""
        if self._send is not None:
            return bool(self._send(chat_id, text))
        result = self._post_json(
            "sendMessage", {"chat_id": chat_id, "text": text}
        )
        return bool(result and result.get("ok"))

    def poll_once(self, timeout: int = 30) -> int:
        """Fetch updates once and answer them. Returns messages handled."""
        result = self._post_json(
            "getUpdates",
            {"offset": self.offset, "timeout": timeout,
             "allowed_updates": ["message"]},
        )
        if not result or not result.get("ok"):
            return 0
        handled = 0
        for update in result.get("result") or []:
            self.offset = int(update.get("update_id", 0)) + 1
            message = update.get("message") or {}
            chat = message.get("chat") or {}
            chat_id = chat.get("id")
            if chat_id is None:
                continue
            if "voice" in message or "audio" in message:
                self.send_message(
                    chat_id,
                    "Voice notes abhi supported nahi hain — text likh ke bhejo.",
                )
                handled += 1
                continue
            text = (message.get("text") or "").strip()
            if not text:
                continue
            try:
                reply = self.handler(text)
            except Exception:  # noqa: BLE001 - the handler is injected; any failure means "no reply", never a dropped update
                log.exception("Telegram handler failed.")
                reply = None
            if reply:
                self.send_message(chat_id, reply)
            handled += 1
        return handled

    def run(self) -> None:
        """Poll until :meth:`stop` is called."""
        while not self._stop.is_set():
            self.poll_once()

    def stop(self) -> None:
        """Stop the polling loop."""
        self._stop.set()


# ------------------------------------------------------------- YouTube stats
# Same as peter/youtube_stats.py. The channel ID is the user's public
# smg channel — a public identifier, not a secret.

def load_youtube_key(base_dir: str | None = None) -> str | None:
    """YouTube Data API key from the environment or the local key file.

    The key value is never logged.
    """
    base_dir = BASE_DIR if base_dir is None else base_dir
    key = os.environ.get("PETER_YOUTUBE_API_KEY", "").strip()
    if key:
        return key
    try:
        with open(os.path.join(base_dir, "youtube_key.txt"), encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        return None
    return key or None








# ------------------------------------------------------------- Gmail by voice
# Same as peter/gmail.py: unread count + latest 3 (sender + subject)
# over IMAP. Only headers are read, never bodies. The app password
# is sent only to imap.gmail.com over TLS, and never logged.



def load_gmail_creds(base_dir: str | None = None) -> dict | None:
    """{"email", "app_password"} from env or the local creds file.

    The password value is never logged.
    """
    base_dir = BASE_DIR if base_dir is None else base_dir
    address = os.environ.get("PETER_GMAIL_EMAIL", "").strip()
    password = os.environ.get("PETER_GMAIL_APP_PASSWORD", "").strip()
    if address and password:
        return {"email": address, "app_password": password}
    try:
        with open(os.path.join(base_dir, "gmail_creds.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    address = str(data.get("email") or "").strip()
    password = str(data.get("app_password") or data.get("password") or "").strip()
    if not address or not password:
        return None
    return {"email": address, "app_password": password}








# ------------------------------------------------------------- multi-turn
# Same exact-phrase rules as peter/conversation.py. Exact match only:
# "remember that my favourite colour is blue" stays a taught-memory
# command and is NOT swallowed as a follow-up. Session memory only,
# never persisted.







# --- optional Gemini AI fallback (off by default) ---------------------------
# Key from PETER_GEMINI_API_KEY or gemini_key.txt (gitignored, never in
# the repo, never logged). Only used when the user turned Gemini on.

def load_gemini_key() -> str | None:
    """API key from the environment or the local key file. None if absent."""
    key = os.environ.get("PETER_GEMINI_API_KEY", "").strip()
    if key:
        return key
    try:
        with open(GEMINI_KEY_FILE, encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        return None
    return key or None




# --- offline recognition with Vosk (on-device, free, no key) ----------------
# One-time setup on the phone:  pip install vosk
# then unzip a small model (vosk-model-small-hi-0.22, ~40 MB) to
# ~/.peter/vosk-model-small-hi-0.22 — see android/README.md. Without the
# model, offline mode says so and falls back to Google recognition.



def find_vosk_model(model_dir: str | None = None) -> str | None:
    """Path of a usable Vosk model directory, or None."""
    candidates = []
    if model_dir:
        candidates.append(model_dir)
    base = os.path.join(os.path.expanduser("~"), ".peter")
    candidates.extend(os.path.join(base, name) for name in VOSK_MODEL_DIR_NAMES)
    for path in candidates:
        if os.path.isdir(path) and (
            os.path.exists(os.path.join(path, "conf"))
            or os.path.exists(os.path.join(path, "am"))
            or os.path.exists(os.path.join(path, "model.conf"))
        ):
            return path
    return None


class OfflineRecognizer:
    """Speech-to-text with Vosk. ``available()`` is False until a model loads."""

    def __init__(self, model_dir: str | None = None, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self.model_dir = find_vosk_model(model_dir)
        self._recognizer = None
        self._error: str | None = None
        if self.model_dir is None:
            self._error = "no-model"
            return
        try:
            import vosk

            model = vosk.Model(self.model_dir)
            self._recognizer = vosk.KaldiRecognizer(model, sample_rate)
        except ImportError:
            self._error = "no-vosk"
        except Exception as exc:  # noqa: BLE001 - model unreadable, report it
            self._error = f"model-error: {exc}"

    def available(self) -> bool:
        return self._recognizer is not None

    @property
    def error(self) -> str | None:
        return self._error

    def recognize_wav(self, wav_path: str) -> str:
        """Recognise a WAV file (16-bit mono). Returns lowercase text or ""."""
        if not self.available():
            return ""
        import wave

        try:
            with wave.open(wav_path, "rb") as wav:
                while True:
                    data = wav.readframes(4000)
                    if not data:
                        break
                    self._recognizer.AcceptWaveform(data)
            result = json.loads(self._recognizer.FinalResult() or "{}")
            return str(result.get("text", "")).strip().lower()
        except (RuntimeError, OSError, ValueError, AttributeError, TypeError):
            log.exception("Offline recognition failed.")
            return ""


# --------------------------------------------------------------------------
# Termux helpers
# --------------------------------------------------------------------------

def termux_cmd_available(name: str) -> bool:
    return shutil.which(name) is not None


def on_termux() -> bool:
    """True when the Termux:API commands are installed."""
    return termux_cmd_available("termux-tts-speak")


def run_cmd(args, timeout: int = 15):
    """Run a command. Returns (ok, stdout-or-error-message). Never raises."""
    try:
        result = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout
        )
    except FileNotFoundError:
        return False, f"Command not found: {args[0]}"
    except subprocess.TimeoutExpired:
        return False, f"Command timed out: {args[0]}"
    except Exception as exc:  # noqa: BLE001 - report anything, don't crash
        return False, str(exc)
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "unknown error").strip()
        return False, message
    return True, result.stdout.strip()


def toast(text: str) -> None:
    if termux_cmd_available("termux-toast"):
        run_cmd(["termux-toast", text])


def vibrate(milliseconds: int = 200) -> None:
    if termux_cmd_available("termux-vibrate"):
        run_cmd(["termux-vibrate", "-d", str(milliseconds)])


# --------------------------------------------------------------------------
# v3.3.0 — vendored from the laptop side (peter/*.py), same file formats
# and string keys so laptop/phone sync works. This file is standalone:
# it does not import from the peter/ package.
#
#   suggest.py     -> suggest_command          (did-you-mean)
#   contacts.py    -> load/find/parse_contact_call
#   expenses.py    -> parse/add/delete/summary (expenses.json)
#   deadlines.py   -> parse_date/parse_deadline (deadlines.json)
#   study.py       -> Pomodoro                  (study.json)
#   hotword.py     -> HotwordDetector          (OpenWakeWord model)
#   piper_tts.py   -> PiperSpeaker             (Piper voice)
#   voiceprint.py  -> Voiceprint               (speaker check, EXPERIMENTAL)
#   dashboard.py   -> render/collect/start     (127.0.0.1 read-only page)
# --------------------------------------------------------------------------

# --- did-you-mean (mirror peter/suggest.py) --------------------------------

#: Word-level matches need a stricter bar than whole phrases: difflib
#: rewards substring containment, so "unknown" scores 0.73 against
#: "know" and "fizzle" 0.80 against "file" — any three-word gibberish
#: then "suggests" a real command, including destructive ones
#: ("delete everything you know about me"). A real typo changes
#: one or two letters, so the lengths stay within one: that guard
#: plus ratio >= 0.75 keeps "tine" -> "time" (0.75) and "wether" ->
#: "weather" (0.92) while gibberish suggests nothing.








# --- contacts by name (mirror peter/contacts.py) ----------------------------





def load_termux_contacts() -> list[dict]:
    """Contacts from Termux:API ``termux-contact-list`` (same format).

    Returns [] when Termux:API is missing or the list cannot be read.
    The caller falls back to contacts.json then.
    """
    ok, out = run_cmd(["termux-contact-list"], timeout=15)
    if not ok or not out.strip():
        return []
    try:
        data = json.loads(out)
    except ValueError:
        return []
    contacts = []
    if isinstance(data, list):
        for entry in data:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name", "")).strip()
            number = str(entry.get("number", "")).strip()
            if name and number:
                contacts.append({"name": name, "number": number})
    return contacts










# --- expenses (mirror peter/expenses.py) ------------------------------------

# Expenses / deadlines / study stores live in pa_core.local_stores
# (moved verbatim, P6 item 129).
from pa_core.local_stores import (
    STUDY_BREAK_SECONDS,
    STUDY_FOCUS_SECONDS,
    _DEADLINE_DATE_RE,
    _DEADLINE_DMY_RE,
    _DEADLINE_ISO_RE,
    _DEADLINE_MONTHS,
    _DEADLINE_WEEKDAYS,
    _EXPENSE_AMOUNT_RE,
    _RUPEE_WORDS,
    Pomodoro,
    _load_deadlines,
    _load_expenses,
    _load_study,
    add_deadline,
    add_expense,
    days_until,
    delete_expense,
    exam_countdown,
    expense_summary,
    expenses_month,
    expenses_on,
    list_deadlines,
    parse_date,
    parse_deadline,
    parse_expense,
    pomodoros_today,
    record_pomodoro,
    set_exam,
    total_expenses,
    totals_by_note,
    upcoming_deadlines,
)


# --- real hotword model (mirror peter/hotword.py) ---------------------------
# Model search order: PETER_HOTWORD_MODEL, then ~/.peter/hey-peter.onnx,
# then models/hey-peter.onnx in the repo. The model ships as BASE64 TEXT
# (models/hey-peter.onnx.b64) because the snapshot push rejects binary
# files — decode it once on the phone (see README) before first use:
#   base64 -d models/hey-peter.onnx.b64 > ~/.peter/hey-peter.onnx
# The shipped model was trained on TTS voices (held-out TPR 1.00,
# FAR 0.08 at threshold 0.7; known false trigger: "peter pan" scores
# 0.99). Retrain on your own voice with android/scripts/
# record_hotword_samples.sh + scripts/train_hotword.py for a better one.



def find_hotword_model(model_path: str | None = None, project_root: str | None = None) -> str | None:
    """Path of a usable "hey peter" ONNX model, or None.

    Checks the explicit path first, then ``PETER_HOTWORD_MODEL``, then
    ``~/.peter/hey-peter.onnx``, then ``models/hey-peter.onnx`` in the
    project. On the phone ``project_root`` defaults to the repo root.
    """
    if project_root is None:
        project_root = os.path.normpath(os.path.join(BASE_DIR, ".."))
    candidates: list[str] = []
    if model_path:
        candidates.append(model_path)
    env_path = os.environ.get("PETER_HOTWORD_MODEL", "").strip()
    if env_path:
        candidates.append(env_path)
    candidates.extend(os.path.join(PETER_HOME, name) for name in HOTWORD_MODEL_NAMES)
    candidates.append(os.path.join(project_root, "models", "hey-peter.onnx"))
    candidates.append(os.path.join(project_root, "models", "hey_peter.onnx"))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


class HotwordDetector:
    """Score 16 kHz mono PCM for "Hey Peter" with a real model.

    ``available()`` is True only when OpenWakeWord is installed AND a
    model file was found. ``score(pcm)`` takes int16 PCM bytes (any
    length, fed in 1280-sample / 80 ms chunks like the streaming loop)
    and returns the highest model score seen (0..1), or 0.0 when the
    model is unavailable.
    """

    def __init__(self, model_path: str | None = None, project_root: str | None = None,
                 threshold: float = HOTWORD_DEFAULT_THRESHOLD):
        env_threshold = os.environ.get("PETER_HOTWORD_THRESHOLD", "").strip()
        if env_threshold:
            try:
                threshold = float(env_threshold)
            except ValueError:
                pass
        self.threshold = threshold
        self.model_path = find_hotword_model(model_path, project_root)
        self._model = None
        self._np = None
        self.backend = "none"
        if self.model_path is None:
            log.info("No 'hey peter' hotword model found — hotword is unavailable.")
            return
        try:
            import numpy as np

            from openwakeword.model import Model as _OWWModel

            self._np = np
            self._model = _OWWModel(wakeword_model_paths=[self.model_path])
            self.backend = "openwakeword"
        except Exception as exc:  # noqa: BLE001 - missing package or bad model
            log.warning("Could not load the hotword model (%s).", exc)
            self._model = None
            self.backend = "none"

    def available(self) -> bool:
        """True when a real model is loaded and can score audio."""
        return self._model is not None

    def score(self, pcm: bytes) -> float:
        """Highest "Hey Peter" score in ``pcm`` (16-bit mono, 16 kHz)."""
        if self._model is None or not pcm:
            return 0.0
        np = self._np
        samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16)
        if len(samples) < 1280:
            return 0.0
        pad = np.zeros(16000, dtype=np.int16)
        samples = np.concatenate([pad, samples, pad])
        best = 0.0
        try:
            for start in range(0, len(samples) - 1279, 1280):
                chunk = samples[start:start + 1280]
                result = self._model.predict(chunk)
                for value in result.values():
                    try:
                        best = max(best, float(value))
                    except (TypeError, ValueError):
                        continue
        except Exception:  # noqa: BLE001 - predict() runs an onnxruntime session whose errors have no common typed base
            log.exception("Hotword scoring failed.")
            return 0.0
        return best

    def is_wake_word(self, pcm: bytes) -> bool:
        """True when the audio scores at or above the threshold."""
        return self.score(pcm) >= self.threshold


# --- Piper TTS (mirror peter/piper_tts.py) ----------------------------------
# Optional natural Hindi voice. The voice model (~63 MB, one-time
# download to ~/.peter/piper/) is NOT in the repo. ``available()`` is
# False until both the ``piper`` package and a voice model are present,
# so the caller falls back plainly instead of pretending Piper spoke.

def find_piper_voice_model(lang: str = "hi", voice_path: str | None = None,
                           project_root: str | None = None) -> str | None:
    """Path of a Piper voice model for ``lang``, or None."""
    if project_root is None:
        project_root = os.path.normpath(os.path.join(BASE_DIR, ".."))
    candidates: list[str] = []
    if voice_path:
        candidates.append(voice_path)
    env_path = os.environ.get("PETER_PIPER_VOICE", "").strip()
    if env_path:
        candidates.append(env_path)
    for name in PIPER_VOICE_NAMES.get(lang, PIPER_VOICE_NAMES["hi"]):
        candidates.append(os.path.join(PIPER_VOICE_DIR, name))
    for name in PIPER_VOICE_NAMES.get(lang, PIPER_VOICE_NAMES["hi"]):
        candidates.append(os.path.join(project_root, "models", "piper", name))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


class PiperSpeaker:
    """Speak with Piper. ``available()`` is False without package+model."""

    def __init__(self, lang: str = "hi", voice_path: str | None = None,
                 project_root: str | None = None):
        self.lang = lang
        self.voice_path = find_piper_voice_model(lang, voice_path, project_root)
        self._voice = None
        if self.voice_path is None:
            return
        try:
            from piper import PiperVoice

            self._voice = PiperVoice.load(self.voice_path)
        except (ImportError, OSError, RuntimeError, ValueError, AttributeError, TypeError) as exc:
            log.warning("Could not load the Piper voice (%s).", exc)
            self._voice = None

    def available(self) -> bool:
        """True when Piper and a voice model are both ready."""
        return self._voice is not None

    def synthesize_wav(self, text: str) -> bytes | None:
        """Synthesise ``text`` to 16-bit mono WAV bytes. None on failure.

        piper-tts's ``synthesize`` returns an iterable of audio chunks
        (it does not take a WAV file argument), so the chunks are
        written out here.
        """
        if self._voice is None or not (text or "").strip():
            return None
        try:
            import io
            import wave

            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(self._voice.config.sample_rate)
                for chunk in self._voice.synthesize(text):
                    wav.writeframes(chunk.audio_int16_bytes)
            return buffer.getvalue()
        except Exception:  # noqa: BLE001 - Piper synthesis runs onnxruntime; its errors have no common typed base
            log.exception("Piper synthesis failed.")
            return None

    def speak_to_file(self, text: str, out_path: str) -> bool:
        """Synthesise ``text`` straight to a WAV file. False on failure."""
        data = self.synthesize_wav(text)
        if data is None:
            return False
        try:
            with open(out_path, "wb") as f:
                f.write(data)
            return True
        except OSError:
            return False


# --- speaker verification (mirror peter/voiceprint.py, EXPERIMENTAL) --------
# UPI payments, calls, SMS sending and expense deletion are sensitive.
# This adds a voice check — "is the person speaking actually the user?" —
# with a real on-device speaker-embedding model (WeSpeaker ResNet34,
# ONNX, ~26 MB one-time download to ~/.peter/, never in the repo).
# Enrollment stores ONLY the 256-number embedding in a local-only
# voiceprint.json (gitignored). No audio is kept.
#
# FAIL CLOSED: when a voiceprint is enrolled but the model is missing,
# or the voice cannot be recorded, the sensitive action is REFUSED —
# never auto-allowed. EXPERIMENTAL: validated mechanically in the VM
# (enroll + verify run end-to-end; same-voice 3 s clips scored 0.948,
# but synthetic Google TTS voices from different locales scored up to
# 0.824 — the margin on synthetic voices is small, real-voice accuracy
# is unvalidated, the PIN remains the real protection).

# Cosine similarity at or above this counts as the same speaker.


def find_voiceprint_model(model_path: str | None = None, project_root: str | None = None) -> str | None:
    """Path of a WeSpeaker ONNX model, or None."""
    if project_root is None:
        project_root = os.path.normpath(os.path.join(BASE_DIR, ".."))
    candidates: list[str] = []
    if model_path:
        candidates.append(model_path)
    env_path = os.environ.get("PETER_VOICEPRINT_MODEL", "").strip()
    if env_path:
        candidates.append(env_path)
    candidates.extend(os.path.join(PETER_HOME, name) for name in VOICEPRINT_MODEL_NAMES)
    for name in VOICEPRINT_MODEL_NAMES:
        candidates.append(os.path.join(project_root, "models", name))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None












class Voiceprint:
    """Enroll + verify a speaker with a WeSpeaker ONNX embedding model.

    ``embed_fn`` is an injectable ``pcm-bytes -> embedding`` used by
    tests; when None the real ONNX model is used. ``available()`` is
    True only when an embedding backend exists.
    """

    def __init__(self, model_path: str | None = None, project_root: str | None = None,
                 embed_fn=None):
        self.model_path = find_voiceprint_model(model_path, project_root)
        self._session = None
        self._embed_fn = embed_fn
        self.backend = "none"
        if embed_fn is not None:
            self.backend = "stub"
            return
        if self.model_path is None:
            return
        try:
            import onnxruntime as ort

            self._session = ort.InferenceSession(
                self.model_path, providers=["CPUExecutionProvider"]
            )
            self.backend = "wespeaker"
        except Exception as exc:  # noqa: BLE001 - missing package or bad model
            log.warning("Could not load the speaker model (%s).", exc)
            self._session = None

    def available(self) -> bool:
        """True when an embedding backend is ready."""
        return self._session is not None or self._embed_fn is not None

    def embed(self, pcm: bytes) -> list[float] | None:
        """256-dim L2-normalised embedding for 16-bit mono PCM, or None."""
        if self._embed_fn is not None:
            try:
                result = self._embed_fn(pcm)
                return [float(v) for v in result] if result is not None else None
            except Exception:  # noqa: BLE001 - the embed fn is injected; any stub failure means "no embedding"
                log.exception("Stub embedding failed.")
                return None
        if self._session is None or not pcm:
            return None
        try:
            import numpy as np

            feats = compute_fbank(pcm)
            if feats.shape[0] == 0:
                return None
            outputs = self._session.run(
                None, {"feats": feats[np.newaxis, :, :].astype(np.float32)}
            )
            embedding = np.asarray(outputs[0][0], dtype=np.float64)
            norm = float(np.linalg.norm(embedding))
            if norm == 0:
                return None
            return (embedding / norm).tolist()
        except Exception:  # noqa: BLE001 - session.run raises onnxruntime pybind11 errors with no common typed base
            log.exception("Speaker embedding failed.")
            return None

    def enroll(self, samples: list[bytes]) -> list[float] | None:
        """Average the embeddings of ``samples`` into one voiceprint."""
        import numpy as np

        embeddings = []
        for sample in samples:
            embedding = self.embed(sample)
            if embedding is not None:
                embeddings.append(np.asarray(embedding, dtype=np.float64))
        if not embeddings:
            return None
        mean = np.mean(embeddings, axis=0)
        norm = float(np.linalg.norm(mean))
        if norm == 0:
            return None
        return (mean / norm).tolist()

    def verify(self, pcm: bytes, stored_embedding, threshold: float = VOICEPRINT_VERIFY_THRESHOLD) -> tuple[bool, float]:
        """(matched, score) for a fresh sample against the enrollment."""
        embedding = self.embed(pcm)
        if embedding is None or not stored_embedding:
            return False, 0.0
        score = cosine_similarity(embedding, stored_embedding)
        return score >= threshold, score


# --- SMS inbox parsing (termux-sms-inbox, phone only) -----------------------
# SMS content is private: message bodies are NEVER written to the log or
# to history.json. The read handler speaks the message with a private
# say (no logging) and only the sender's name/number is ever recorded.







# --- battery (termux-battery-status) ----------------------------------------

def read_battery_percent() -> int | None:
    """Battery percentage from Termux:API, or None when unavailable."""
    ok, out = run_cmd(["termux-battery-status"], timeout=10)
    if not ok:
        return None
    try:
        return json.loads(out).get("percentage")
    except (ValueError, AttributeError):
        return None


# --- local web dashboard (mirror peter/dashboard.py) ------------------------
# Read-only page on 127.0.0.1 only — nothing leaves the device and there
# are no control buttons, just status: version, language, today's
# reminders, expenses, upcoming deadlines, battery and recent commands.
# Plain stdlib http.server, so it works on the phone too.
#
# Since v3.5.0 the same server also answers POST /command with a
# {"text": "..."} JSON body: the text is routed through Peter's normal
# command handler (telegram_reply — say() captured, follow-up
# questions short-circuited) and the reply comes back as
# {"reply": "..."}. This is what the Peter APK talks to. It stays
# localhost-only (127.0.0.1): only an app on the same device can
# reach it.









# POST /command caps (v3.5.0): a spoken command is short; anything
# bigger is a mistake (or abuse) and is rejected rather than routed
# to the handler.

#: Per-install dashboard token (v3.6.0, A8 — mirrors peter/dashboard.py):
#: a random secret the APK must send as an ``X-Peter-Token`` header on
#: POST /command. Local-only file in ~/.peter/, mode 0600, never in
#: the repo. The phone and the laptop each have their own token file
#: (same path on each device: ~/.peter/dashboard_token).
#: Rate limit: voice use is ~1 request per few seconds; anything over
#: 10 requests/second from one client is abuse, not a user.
















# --------------------------------------------------------------------------
# Command registry (same pattern as the laptop version)
# --------------------------------------------------------------------------

from pa_registry import COMMANDS, command, find_handler, StopAssistant, reorder_commands  # noqa: E402,F401  (7.1 re-export)
from pa_commands import decide_listening_stop, random_quote, greeting_for_hour, append_history, read_history, due_schedules, build_directions_url, search_notes, _note, QuizSession, _load_habits, list_habits, add_habit, mark_done, streak, done_on, streaks_all, introduce, thanks, set_timer, news, convert, dictionary, quote, help_command, rebuild_second_brain, search_second_brain, battery_announcements_on, battery_announcements_off, tell_time, tell_date, wiki, weather, joke, public_ip, check_link_command, password_check, malware_scan, translate, cricket, lock_explainer, power_off_explainer, gemini_off, llm_on, llm_off, llm_status, offline_on, offline_off, switch_bhojpuri, switch_hindi, switch_english, hotword_off, study_stop, piper_off, web_dashboard, hello, nudges_toggle, telegram_toggle, stop, palindrome_cmd, word_count_cmd, ascii_cmd  # noqa: E402,F401  (7.1 re-export)
from pa_services import GmailClient, _contact_score, _fetch_train_json, _sms_is_unread, build_sync_data, fetch_channel_stats, fetch_live_status, fetch_pnr_status, find_contact, find_contacts, find_image_file, find_phone_file, latest_photo, latest_unread_sms, load_contacts, merge_alarm_lists, merge_habit_data, merge_sync_data, pick_wallpaper, wallpaper_folders  # noqa: E402,F401  (7.1 re-export)
from pa_notify import collect_dashboard, make_dashboard_handler, serve_dashboard_in_background, start_dashboard  # noqa: E402,F401  (7.1 re-export)
from pa_notify import _DashboardServer, _battery_saver_command, _dashboard_esc, _load_alarms, _nudges_toggle, _save_alarms, add_daily_alarm, battery_announcement_text, cancel_alarm, due_alarms, due_nudges, list_alarms, next_alarm_time, render_dashboard, seconds_until_alarm  # noqa: E402,F401  (7.1 re-export)
from pa_security import build_sos_message, pin_sha256, save_emergency_contact, verify_pin  # noqa: E402,F401  (7.1 re-export)
from pa_memory import ConversationContext, _phone_brain, answer_from_memory, recall_memory  # noqa: E402,F401  (7.1 re-export)
from pa_voice import _check_speaker, load_voiceprint, next_voice_index, save_voiceprint  # noqa: E402,F401  (7.1 re-export)
from pa_stt import _ensure_vad, compute_fbank, cosine_similarity, resample_pcm_16k, reset_vad, rms_int16, rms_of_pcm, vad_backend, vad_is_speech, wav_header_info, wav_pcm_params  # noqa: E402,F401  (7.1 re-export)
from pa_stt import (_VAD_INSTANCE, _VAD_BACKEND)  # noqa: E402,F401  (7.1 re-export)
from pa_parsers import _parse_habit_done_name, _parse_habit_name, _parse_yt_int, _timer_fired, format_currency, format_help, format_question, format_speed, ocr_translate, parse_alarm_time, parse_channel_stats, parse_command_body, parse_contact_call, parse_currency_command, parse_dictionary_response, parse_duckduckgo_response, parse_emergency_contact, parse_live_status, parse_message_headers, parse_mymemory_response, parse_news_rss, parse_ping_output, parse_pnr_status, parse_remember, parse_schedule, parse_sms_inbox, parse_timer, parse_translate_command, parse_unit_command, parse_wifi_connectioninfo, translate_bhojpuri, translate_hindi, transliterate_devanagari  # noqa: E402,F401  (7.1 re-export)
from pa_utils import _clean_brain_topic, _decode_header, _extract_image_path, _first_number, _mel_filterbank, _phone_llm, _phone_repo_root, _quiz_normalise, _set_language, _shorten_reply, _suggest_normalise, _token_matches, ask_gemini, check_answer, classes_today, is_question, list_subjects, load_bank, load_or_create_token, mark_fired, msg, pnr_reply_lines, recognition_languages, setup_logging, suggest_command  # noqa: E402,F401  (7.1 re-export)








# --------------------------------------------------------------------------
# The assistant
# --------------------------------------------------------------------------

class AndroidAssistant:
    """Runs Peter on the phone. In ``text_mode`` commands are typed."""

    def __init__(
        self,
        text_mode: bool = False,
        record_seconds: int = RECORD_SECONDS,
        max_seconds: int = MAX_RECORD_SECONDS,
        lang: str | None = None,
        offline: bool = False,
        gemini_enabled: bool = False,
        wake_word: bool = False,
        tts: str = "auto",
        dashboard: bool = False,
        telegram: bool = False,
        battery_saver: bool = False,
    ):
        self.text_mode = text_mode
        self.record_seconds = record_seconds
        self.max_seconds = max_seconds
        # Hindi by default; --lang en/bho (or "lang" in peter_config.json).
        # Bhojpuri replies are Roman script read by the Hindi TTS voice.
        self.lang = lang or load_lang_preference()
        self.tts_lang = "hi-IN" if self.lang in ("hi", "bho") else "en-IN"
        self.knowledge = KNOWLEDGE
        self.private_info = PRIVATE_INFO
        self.last_command = ""
        self.stop_requested = False
        self.tts_engine = None  # chosen by "change your voice"
        self.announce_battery = False
        # v3.2.0 modes: offline recognition, Gemini fallback, wake word.
        # All three default OFF; see the flags in build_parser().
        self.offline = offline
        self.gemini_enabled = gemini_enabled
        self.wake_word = wake_word
        # v3.3.0 modes: Piper TTS ("piper" or "auto") and the web
        # dashboard. Both default OFF.
        self.tts_choice = tts
        self.dashboard = dashboard
        # v3.4.0: multi-turn session context (last few turns, never
        # persisted), proactive nudges, battery saver, Telegram bridge,
        # and the last fired reminder/alarm (for "snooze").
        self.context = ConversationContext()
        self.nudges_enabled = True
        self.battery_saver = battery_saver
        self.telegram = telegram
        self._telegram_bridge: TelegramBridge | None = None
        self._telegram_thread: threading.Thread | None = None
        self._telegram_mode = False
        self._nudges_fired_today: set[str] = set()
        self._nudges_day = ""
        self._last_fired: dict | None = None
        self._last_ocr_text: str | None = None
        self._quiz: QuizSession | None = None
        self._offline_recognizer: OfflineRecognizer | None = None
        self._offline_warned = False
        # v3.5.0: on-device LLM brain + second brain. Both lazy — the
        # model file is only opened on the first question that needs it,
        # and the notes index is only built on first use.
        self.llm_enabled = True
        self._llm = None
        self._second_brain = None
        self._schedule_thread = None
        self._announce_thread = None
        # v3.3.0 lazy singletons: hotword model, speaker model, Piper.
        self._hotword: HotwordDetector | None = None
        self._voiceprint: Voiceprint | None = None
        self._piper_speaker: PiperSpeaker | None = None
        self._pomodoro: Pomodoro | None = None
        self._dashboard_server = None
        self._dashboard_url = ""
        # v3.6.0 (A8): per-install dashboard token for POST /command.
        self._dashboard_token = None
        # Last SMS read (in memory only, never logged or saved): "reply
        # <text>" answers this sender.
        self._last_sms_number = ""
        self._last_sms_sender = ""
        # TTS runs in a background thread and never blocks say(). Once every
        # engine has failed, it stays off for the session (logged once)
        # instead of making the user wait on every reply.
        self._tts_disabled = False
        self._tts_lock = threading.Lock()
        self._tts_engine_used = "termux-tts-speak"
        self._vad_warned = False
        self.voice_mode = not text_mode and on_termux()
        if not text_mode and not on_termux():
            print(
                "Note: Termux:API commands were not found, so I will run in "
                "text mode. Install Termux:API from F-Droid for voice."
            )
            self.text_mode = True

    def _msg(self, key: str, **kwargs) -> str:
        """A core reply in this assistant's language."""
        return msg(key, self.lang, **kwargs)

    # -- input / output -------------------------------------------------
    def say(self, text: str) -> None:
        """Print a reply at once; speak it in a background thread.

        say() never waits for text-to-speech: the greeting prints instantly
        and the voice plays (or fails) behind the main loop.
        """
        # v3.4.0: battery saver keeps replies to the first sentence.
        if getattr(self, "battery_saver", False):
            text = _shorten_reply(text)
        log.info("%s: %s", ASSISTANT_NAME, text)
        print(f"{ASSISTANT_NAME}: {text}", flush=True)
        context = getattr(self, "context", None)
        if context is not None and isinstance(text, str):
            context.add("peter", text)
        if self.text_mode or self._tts_disabled:
            return
        threading.Thread(
            target=self._speak_in_background, args=(text,), daemon=True
        ).start()

    def say_private(self, text: str) -> None:
        """Say ``text`` without writing it to the log (SMS bodies).

        Prints and speaks like :meth:`say`, but the text never reaches
        ``peter_android.log`` or the history file. Used only for SMS
        message bodies, which are private.
        """
        print(f"{ASSISTANT_NAME}: {text}", flush=True)
        if self.text_mode or self._tts_disabled:
            return
        threading.Thread(
            target=self._speak_in_background, args=(text,), daemon=True
        ).start()

    def _speak_in_background(self, text) -> None:
        """Speak ``text``; fall back instead of going silent.

        Fallback chain: Piper (only when ``--tts piper`` / "piper voice"
        and its voice model is present) -> termux-tts-speak -> espeak-ng
        (``pkg install espeak-ng``) -> gTTS mp3 via termux-media-player.
        Only when every engine fails is TTS disabled for the session.
        A failed engine never blocks more than ~10 seconds.
        """
        if isinstance(text, (list, tuple)):
            text = text[-1]
        if self._speak_with_piper(text):
            self._tts_engine_used = "piper"
            return
        if termux_cmd_available("termux-tts-speak"):
            args = ["termux-tts-speak", "-l", self.tts_lang]
            if self.tts_engine:
                args += ["-e", self.tts_engine]
            args.append(text)
            ok, _ = run_cmd(args, timeout=TTS_TIMEOUT)
            if ok:
                self._tts_engine_used = "termux-tts-speak"
                return
        if self._speak_with_espeak(text):
            self._tts_engine_used = "espeak-ng"
            return
        if self._speak_with_gtts(text):
            self._tts_engine_used = "gtts"
            return
        with self._tts_lock:
            if not self._tts_disabled:
                self._tts_disabled = True
                log.warning(
                    "All TTS engines failed; TTS disabled for this "
                    "session — continuing in text."
                )

    def _speak_with_piper(self, text: str) -> bool:
        """Speak with Piper when it is the chosen engine. False otherwise.

        Synthesises a WAV and plays it with termux-media-player. Only
        runs when ``self.tts_choice`` is "piper" and a voice model is
        present — otherwise the normal voice chain runs instead.
        """
        if self.tts_choice != "piper":
            return False
        speaker = self.piper_speaker()
        if speaker is None or not speaker.available():
            return False
        if not termux_cmd_available("termux-media-player"):
            return False
        import tempfile

        path = None
        try:
            data = speaker.synthesize_wav(text)
            if data is None:
                return False
            with tempfile.NamedTemporaryFile(
                suffix=".wav", delete=False, dir="/tmp"
            ) as tmp:
                tmp.write(data)
                path = tmp.name
            ok, _ = run_cmd(
                ["termux-media-player", "play", path], timeout=TTS_TIMEOUT + 20
            )
            return ok
        except OSError:
            return False
        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def _speak_with_espeak(self, text: str) -> bool:
        """Speak with espeak-ng when it is installed. False otherwise."""
        if not termux_cmd_available("espeak-ng"):
            return False
        ok, _ = run_cmd(["espeak-ng", text], timeout=TTS_TIMEOUT)
        return ok

    def _speak_with_gtts(self, text: str) -> bool:
        """gTTS -> temporary mp3 -> termux-media-player. False on failure."""
        if not termux_cmd_available("termux-media-player"):
            return False
        try:
            from gtts import gTTS
        except ImportError:
            return False
        import tempfile

        path = None
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".mp3", delete=False, dir="/tmp"
            ) as tmp:
                path = tmp.name
            lang = "hi" if self.lang in ("hi", "bho") else "en"
            gTTS(text=text, lang=lang).save(path)
            ok, _ = run_cmd(
                ["termux-media-player", "play", path], timeout=TTS_TIMEOUT
            )
            return ok
        except Exception:  # noqa: BLE001 - gTTS raises gtts.gTTSError (no stdlib base) plus network errors; any failure means "no speech"
            return False
        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def listen(self) -> str:
        if self.text_mode:
            return input("You: ").strip().lower()
        return self.listen_voice()

    def ask(self, question: str) -> str:
        self.say(question)
        if self._telegram_mode:
            return ""
        return self.listen()

    def check_pin(self) -> bool:
        """Ask for the PIN before a sensitive action. True when allowed.

        Phase 5.0 item 6.2 — FAIL CLOSED: when no PIN is configured
        (no ``pin_hash`` / ``pin_sha256`` in peter_config.json) this
        REFUSES and tells the user to set a PIN in setup. It used to
        return True in that case, which let UPI payments, SMS and
        calls through with no authentication at all. The PIN is
        never logged: ask() reads it directly, not through
        handle(). A successful unlock stays valid for 5 minutes
        (PinSession); a legacy SHA-256 hash is re-hashed to salted
        scrypt/Argon2id on the next successful unlock.
        """
        expected = load_pin_hash()
        if not expected:
            self.say(self._msg("pin_not_set"))
            return False
        session = getattr(self, "_pin_session", None)
        if session is None:
            # PETER 6.0 (G3): brute-force state persists next to the
            # PIN config, so a restart does not clear a lockout.
            # The state file holds counts/timestamps only — never
            # the PIN or its hash (see pa_core/pin.py).
            session = PinSession(
                timeout_s=300,
                state_path=os.path.join(
                    os.path.dirname(PIN_CONFIG_PATH),
                    PIN_ATTEMPTS_FILENAME),
            )
            self._pin_session = session
        if session.is_unlocked():
            return True
        if session.is_locked_out():
            # Even the correct PIN is refused until the lockout
            # expires; the message names the wait.
            self.say(self._msg(
                "pin_locked_out",
                seconds=int(session.lockout_remaining_s())))
            return False
        for attempt in range(3):
            pin = self.ask(self._msg("pin_ask")).strip()
            if session.unlock(pin, expected):
                if needs_rehash(expected):
                    config = load_json_file(PIN_CONFIG_PATH)
                    if isinstance(config, dict):
                        config["pin_hash"] = hash_pin(pin)
                        config.pop("pin_sha256", None)
                        save_json_file(PIN_CONFIG_PATH, config)
                return True
            if attempt < 2:
                self.say(self._msg("pin_wrong"))
        self.say(self._msg("pin_wrong_3x"))
        return False

    # -- v3.3.0: hotword model, speaker check, Piper, dashboard -----------
    def hotword_detector(self) -> HotwordDetector | None:
        """Lazily built OpenWakeWord detector (None when no model)."""
        if self._hotword is None:
            self._hotword = HotwordDetector()
        return self._hotword if self._hotword.available() else None

    def piper_speaker(self) -> PiperSpeaker | None:
        """Lazily built Piper speaker (None when no voice model)."""
        if self._piper_speaker is None:
            lang = "hi" if self.lang in ("hi", "bho") else "en"
            self._piper_speaker = PiperSpeaker(lang=lang)
        return (
            self._piper_speaker
            if self._piper_speaker.available()
            else None
        )

    def voiceprint(self) -> Voiceprint | None:
        """Lazily built speaker-verification model (None when missing)."""
        if self._voiceprint is None:
            self._voiceprint = Voiceprint()
        return self._voiceprint if self._voiceprint.available() else None

    def check_speaker(self) -> bool:
        """True when the speaker is the user — or no voice check is set up.

        FAIL CLOSED: when a voiceprint is enrolled but the model is
        missing, or the voice cannot be recorded (text mode), the
        sensitive action is refused — never auto-allowed. The PIN gate
        stays as the real protection; this is an extra layer only.
        """
        stored = load_voiceprint(VOICEPRINT_PATH)
        if not stored:
            return True
        vp = self.voiceprint()
        if vp is None:
            self.say(self._msg("voice_no_model"))
            return False
        if self.text_mode or not self.voice_mode:
            self.say(self._msg("voice_check_failed"))
            return False
        pcm = self._record_pcm_16k(seconds=3)
        if not pcm:
            self.say(self._msg("voice_check_failed"))
            return False
        matched, _score = vp.verify(pcm, stored["embedding"])
        if not matched:
            self.say(self._msg("voice_not_you"))
            return False
        return True

    def _record_pcm_16k(self, seconds: int = 3) -> bytes | None:
        """Record ``seconds`` of audio, returned as 16 kHz mono PCM.

        Uses ``termux-microphone-record`` and resamples with the same
        pure-Python resampler as continuous listening. None when the
        recorder is missing or the recording cannot be read. Used for
        hotword scoring and voice enrollment/verification.
        """
        if not termux_cmd_available("termux-microphone-record"):
            return None
        try:
            os.remove(REC_PATH)
        except OSError:
            pass
        ok, _ = run_cmd(
            ["termux-microphone-record", "-f", REC_PATH, "-l", str(seconds)],
            timeout=seconds + 10,
        )
        if not ok or not os.path.exists(REC_PATH):
            return None
        try:
            with open(REC_PATH, "rb") as f:
                data = f.read()
        except OSError:
            return None
        info = wav_header_info(data)
        if info is None:
            # No readable WAV header — try the ffmpeg conversion.
            converted = self._convert_to_16k(REC_PATH)
            if not converted:
                return None
            try:
                with open(converted, "rb") as f:
                    data = f.read()
            except OSError:
                return None
            info = wav_header_info(data)
            if info is None:
                return None
            try:
                os.remove(converted)
            except OSError:
                pass
        # v3.6.0 (A13): the transient recording is deleted as soon as
        # it is read — enrolment/verification audio must not linger
        # on disk after the embedding is computed.
        try:
            os.remove(REC_PATH)
        except OSError:
            pass
        sample_rate, sample_width, channels = info
        pcm = data[44:]
        return resample_pcm_16k(pcm, sample_rate, channels, sample_width)

    def record_voice_samples(self, count: int = 3) -> list[bytes]:
        """Record ``count`` short voice samples for enrollment."""
        samples: list[bytes] = []
        for _ in range(count):
            pcm = self._record_pcm_16k(seconds=3)
            if pcm:
                samples.append(pcm)
        return samples

    # -- local web dashboard (v3.3.0) --------------------------------------
    def _dashboard_getter(self, key: str):
        """Values for the local dashboard (see render_dashboard)."""
        if key == "language":
            return self.lang
        if key == "battery":
            percent = read_battery_percent()
            return f"{percent}%" if percent is not None else None
        if key == "reminders":
            schedules = load_json_file(SCHEDULES_PATH)
            if isinstance(schedules, list):
                return [
                    {"time": e.get("time"), "task": e.get("task")}
                    for e in schedules
                    if e.get("task")
                ]
            return []
        if key == "expenses":
            return expenses_month(EXPENSES_PATH)
        if key == "month_total":
            return total_expenses(expenses_month(EXPENSES_PATH))
        if key == "deadlines":
            return upcoming_deadlines(DEADLINES_PATH)
        if key == "history":
            return read_history(HISTORY_PATH)[-10:]
        return None

    def start_web_dashboard(self) -> str:
        """Start the read-only localhost dashboard; return its URL.

        v3.6.0 (A8): POST /command now needs the per-install token
        (``~/.peter/dashboard_token``, mode 0600). The token is
        created on first run and printed ONCE to the console so the user
        can paste it into the Peter app — it is never written to the
        log. ``self._dashboard_token`` holds it for the session.
        """
        if self._dashboard_server is not None:
            return self._dashboard_url
        token, created = load_or_create_token()
        self._dashboard_token = token
        if created:
            print(
                "Dashboard token (paste it once into the Peter app's "
                f"server settings): {token}"
            )
        try:
            server, url = serve_dashboard_in_background(
                self._dashboard_getter,
                port=DASHBOARD_PORT,
                # v3.5.0: POST /command routes through telegram_reply —
                # the normal handler with say() captured and follow-up
                # questions short-circuited (no microphone over HTTP).
                # This is the entry point the Peter APK talks to.
                command_handler=self.telegram_reply,
                token=token,
            )
        except OSError:
            # Port busy — take any free port instead.
            server, url = serve_dashboard_in_background(
                self._dashboard_getter,
                port=0,
                command_handler=self.telegram_reply,
                token=token,
            )
        self._dashboard_server = server
        self._dashboard_url = url
        return url

    # -- voice ------------------------------------------------------------
    def listen_voice(self) -> str:
        """Record with Termux:API and recognise the speech.

        Continuous listening: records until ~1.5s of silence after speech
        (max --max-seconds). Falls back to a fixed-length recording if the
        live monitor cannot run.
        """
        if not termux_cmd_available("termux-microphone-record"):
            self.say(self._msg("voice_needs_api"))
            return ""
        # Drop any stale recording first: the monitor reads the file as it
        # grows, and old audio would look like fresh speech.
        try:
            os.remove(REC_PATH)
        except OSError:
            pass
        text = self._listen_continuous()
        if text is None:
            text = self._listen_fixed()
        if text:
            print(f"You said: {text}")
        return text

    def _listen_continuous(self) -> str | None:
        """Record without a time limit; stop after speech + silence.

        Returns the recognised text, "" when nothing was said, or None when
        the live monitor could not run at all (caller falls back).
        """
        try:
            proc = subprocess.Popen(
                ["termux-microphone-record", "-f", REC_PATH],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except (OSError, ValueError) as exc:
            log.warning("Could not start continuous recording: %s", exc)
            return None
        print(self._msg("listening"), flush=True)
        started = time.monotonic()
        offset = 0
        sample_width = 2
        sample_rate = 16000
        header_seen = False
        speech_started = False
        last_speech_at = started
        reason = "recorder-stopped"
        # VAD works on 20 ms frames of 16 kHz mono PCM; new audio is
        # resampled into that shape as it arrives. Without webrtcvad the
        # old RMS check runs instead (and the user is told once).
        pcm_buffer = b""
        use_vad = vad_backend() == "webrtcvad"
        if not use_vad and not self._vad_warned:
            self._vad_warned = True
            log.warning(
                "webrtcvad is not installed — continuous listening uses "
                "the RMS fallback (pip install webrtcvad-wheels for real VAD)."
            )
        try:
            while True:
                if proc.poll() is not None:
                    reason = "recorder-stopped"
                    break
                now = time.monotonic()
                elapsed = now - started
                silence_for = now - last_speech_at if speech_started else 0.0
                if decide_listening_stop(
                    elapsed, speech_started, silence_for, self.max_seconds
                ):
                    reason = (
                        "silence"
                        if speech_started
                        else ("max" if elapsed >= self.max_seconds else "no-speech")
                    )
                    break
                try:
                    chunk, offset, sample_width, header_seen, sample_rate = (
                        self._read_new_audio_full(
                            offset, sample_width, header_seen, sample_rate
                        )
                    )
                except Exception as exc:  # noqa: BLE001 - monitor broke, fall back
                    log.warning("Audio monitor failed: %s", exc)
                    return None
                if chunk:
                    if use_vad:
                        pcm_buffer += resample_pcm_16k(
                            chunk, sample_rate, 1, sample_width
                        )
                        frame_bytes = 640  # 20 ms at 16 kHz, 16-bit mono
                        while len(pcm_buffer) >= frame_bytes:
                            frame, pcm_buffer = (
                                pcm_buffer[:frame_bytes],
                                pcm_buffer[frame_bytes:],
                            )
                            if vad_is_speech(frame):
                                speech_started = True
                                last_speech_at = time.monotonic()
                    elif rms_of_pcm(chunk, sample_width) >= SPEECH_RMS_THRESHOLD:
                        speech_started = True
                        last_speech_at = time.monotonic()
                time.sleep(0.1)
        finally:
            self._stop_recorder(proc)
        log.info(
            "Continuous listen stopped: %s after %.1fs",
            reason,
            time.monotonic() - started,
        )
        if not speech_started:
            return ""
        if not os.path.exists(REC_PATH) or os.path.getsize(REC_PATH) <= 44:
            return None
        return self._recognise(REC_PATH)

    @staticmethod
    def _read_new_audio(offset: int, sample_width: int, header_seen: bool):
        """Bytes appended to REC_PATH since ``offset``.

        Returns (chunk, new_offset, sample_width, header_seen). The 44-byte
        WAV header is skipped once; the sample width comes from it when it
        can be parsed (16-bit mono otherwise).
        """
        if not os.path.exists(REC_PATH):
            return b"", offset, sample_width, header_seen
        size = os.path.getsize(REC_PATH)
        if size <= offset:
            return b"", offset, sample_width, header_seen
        with open(REC_PATH, "rb") as f:
            f.seek(offset)
            data = f.read()
        if not header_seen:
            if len(data) < 44:
                return b"", offset, sample_width, header_seen
            params = wav_pcm_params(data[:44])
            if params is not None:
                sample_width = params[0]
            return data[44:], offset + len(data), sample_width, True
        return data, offset + len(data), sample_width, header_seen

    @staticmethod
    def _read_new_audio_full(
        offset: int, sample_width: int, header_seen: bool, sample_rate: int
    ):
        """Like _read_new_audio, but also returns the WAV sample rate.

        Returns (chunk, new_offset, sample_width, header_seen, sample_rate).
        The VAD resampler needs the rate; 16 kHz is assumed when the
        header cannot be parsed.
        """
        if not os.path.exists(REC_PATH):
            return b"", offset, sample_width, header_seen, sample_rate
        size = os.path.getsize(REC_PATH)
        if size <= offset:
            return b"", offset, sample_width, header_seen, sample_rate
        with open(REC_PATH, "rb") as f:
            f.seek(offset)
            data = f.read()
        if not header_seen:
            if len(data) < 44:
                return b"", offset, sample_width, header_seen, sample_rate
            info = wav_header_info(data[:44])
            if info is not None:
                sample_rate, sample_width, _channels = info
            return data[44:], offset + len(data), sample_width, True, sample_rate
        return data, offset + len(data), sample_width, header_seen, sample_rate

    @staticmethod
    def _stop_recorder(proc) -> None:
        """Stop a running termux-microphone-record process, best effort."""
        if proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            try:
                proc.kill()
                proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def _listen_fixed(self) -> str:
        """Fixed-length recording (fallback). Returns recognised text or ""."""
        print(
            self._msg("listening_fixed", seconds=self.record_seconds), flush=True
        )
        ok, error = run_cmd(
            ["termux-microphone-record", "-f", REC_PATH, "-l", str(self.record_seconds)],
            timeout=self.record_seconds + 10,
        )
        if not ok:
            log.warning("Recording failed: %s", error)
            self.say(self._msg("could_not_record"))
            return ""
        return self._recognise(REC_PATH)

    def offline_recognizer(self) -> OfflineRecognizer | None:
        """Lazily built Vosk recogniser (None when unavailable)."""
        if self._offline_recognizer is None:
            self._offline_recognizer = OfflineRecognizer()
        return self._offline_recognizer

    def _recognise(self, audio_path: str) -> str:
        """Recognise speech in a wav file. Returns lowercase text or ''.

        Offline mode (Vosk, on-device) runs first when enabled; without a
        model it says so once and falls back to Google. Otherwise tries
        Hindi first, then English, on each audio file (raw, then the
        ffmpeg 16 kHz conversion). A missing `flac` binary is reported
        plainly instead of looking like a hearing failure.
        """
        if self.offline:
            recognizer = self.offline_recognizer()
            if recognizer is not None and recognizer.available():
                # Vosk models expect 16 kHz mono; prefer the converted file.
                offline_path = self._convert_to_16k(audio_path) or audio_path
                text = recognizer.recognize_wav(offline_path)
                if text:
                    return text
            elif not self._offline_warned:
                self._offline_warned = True
                self.say(self._msg("offline_no_model"))
        try:
            import speech_recognition as sr
        except ImportError:
            self.say(self._msg("speech_not_installed"))
            return ""
        recogniser = sr.Recognizer()
        for path in (audio_path, self._convert_to_16k(audio_path)):
            if not path or not os.path.exists(path):
                continue
            for language in recognition_languages(self.lang):
                try:
                    with sr.AudioFile(path) as source:
                        audio = recogniser.record(source)
                    text = recogniser.recognize_google(
                        audio, language=language
                    ).lower()
                    if text.strip():
                        return text
                except sr.UnknownValueError:
                    continue
                except sr.RequestError:
                    self.say(self._msg("no_internet"))
                    return ""
                except Exception as exc:  # noqa: BLE001 - unreadable file, try fallback
                    if "flac" in str(exc).lower():
                        self.say(self._msg("flac_missing"))
                        return ""
                    log.warning("Could not read %s: %s", path, exc)
                    break
        self.say(self._msg("could_not_understand"))
        return ""

    @staticmethod
    def _convert_to_16k(audio_path: str):
        """Fallback: convert the recording to 16 kHz mono wav with ffmpeg."""
        if not termux_cmd_available("ffmpeg"):
            return None
        ok, _ = run_cmd(
            ["ffmpeg", "-y", "-i", audio_path, "-ar", "16000", "-ac", "1", REC_PATH_16K],
            timeout=30,
        )
        return REC_PATH_16K if ok else None

    # -- greeting ---------------------------------------------------------
    def greet(self) -> None:
        part = greeting_for_hour(datetime.datetime.now().hour, self.lang)
        self.say(self._msg("greeting", part=part, name=USER_NAME))

    # -- routing ------------------------------------------------------------
    # -- v3.4.0: battery saver, Telegram, alarms, nudges --------------

    def set_battery_saver(self, on: bool) -> None:
        """Enable/disable battery saver: wake word off, nudges off."""
        self.battery_saver = bool(on)
        if on:
            self.wake_word = False
            self.nudges_enabled = False

    def maybe_suggest_battery_saver(self) -> None:
        """If the battery is under 20%, suggest battery saver (voice only).

        Never blocks the run loop; a missing battery reading just
        means no suggestion.
        """
        if self.text_mode or self.battery_saver:
            return
        percent = read_battery_percent()
        if percent is not None and percent < 20:
            self.say(self._msg("battery_saver_low", percent=int(percent)))

    # -- Telegram (v3.4.0) ---------------------------------------------
    def start_telegram(self) -> bool:
        """Start the Telegram bridge (polling thread). Returns success."""
        if self._telegram_bridge is not None:
            return True
        token = load_telegram_token()
        if not token:
            self.say(self._msg("telegram_no_token"))
            return False
        bridge = TelegramBridge(token, self.telegram_reply)
        thread = threading.Thread(target=bridge.run, daemon=True)
        thread.start()
        self._telegram_bridge = bridge
        self._telegram_thread = thread
        self.say(self._msg("telegram_started"))
        return True

    def stop_telegram(self) -> None:
        """Stop the Telegram bridge."""
        if self._telegram_bridge is None:
            return
        self._telegram_bridge.stop()
        self._telegram_bridge = None
        self.say(self._msg("telegram_stopped"))

    def telegram_reply(self, text: str) -> str | None:
        """Handle one Telegram message and return Peter's reply.

        Runs the normal command handler with say() captured, and with
        ask() short-circuited (no microphone on Telegram — follow-up
        questions are skipped instead of blocking on the console).
        """
        collected: list[str] = []
        original_say = self.say

        def _collect(msg: str) -> None:
            collected.append(msg)
            print(f"{ASSISTANT_NAME}: {msg}")

        self.say = _collect  # type: ignore[method-assign]
        self._telegram_mode = True
        try:
            self.handle(text)
        except StopAssistant:
            pass
        except Exception:  # noqa: BLE001 - handle() dispatches arbitrary command handlers; any failure is logged, never drops the update
            log.exception("Telegram message failed: %s", text)
        finally:
            self.say = original_say  # type: ignore[method-assign]
            self._telegram_mode = False
        if not collected:
            return None
        return " ".join(collected)

    def _fire_due_alarms(self) -> None:
        """Fire daily recurring alarms whose minute has arrived (v3.4.0)."""
        alarms = list_alarms(ALARMS_PATH)
        if not alarms:
            return
        now = datetime.datetime.now()
        due = due_alarms(alarms, now)
        if not due:
            return
        for alarm in due:
            self._last_fired = {"kind": "alarm", "text": alarm.get("label", "")}
            toast(f"Alarm — {alarm.get('time', '')}")
            vibrate(500)
            self.say(self._msg("alarm_fired", time=alarm.get("time", "")))
            mark_fired(alarms, alarm)
        save_json_file(ALARMS_PATH, alarms)

    def _fire_nudges(self) -> None:
        """Speak timetable/deadline nudges at the right moment (v3.4.0).

        Voice mode only, while Peter is running, once a minute at
        most, cheap date arithmetic over local files. "nudges band
        karo" turns this off. Each nudge fires once per day.
        """
        if self.text_mode or not self.nudges_enabled or self.battery_saver:
            return
        now = datetime.datetime.now()
        today = now.strftime("%Y-%m-%d")
        if self._nudges_day != today:
            self._nudges_day = today
            self._nudges_fired_today = set()
        timetable = load_timetable()
        deadlines = upcoming_deadlines(DEADLINES_PATH, days=3)
        exam = exam_countdown(DEADLINES_PATH)
        for nudge in due_nudges(now, timetable, deadlines, exam):
            nid = nudge.get("id")
            if nid in self._nudges_fired_today:
                continue
            self._nudges_fired_today.add(nid)
            key = nudge.get("key")
            if key:
                params = {k: v for k, v in nudge.items() if k not in ("id", "key")}
                self.say(self._msg(key, **params))

    def handle(self, query: str) -> None:
        query = query.strip().lower()
        if not query:
            return
        # SMS text is private: a "reply <text>" or "send sms ..." command
        # carries the message itself, so it is never logged and never
        # written to the history file (same rule as passwords).
        sms_private = query.startswith("reply ") or "send sms" in query or "send a sms" in query
        if "password" in query:
            # Never write a password to the log.
            log.info("Heard: [password check — password hidden]")
        elif sms_private:
            log.info("Heard: [sms — content hidden]")
        else:
            log.info("Heard: %s", query)
        # Roman-Hindi words ("samay", "mausam", "kholo") map to the English
        # words the skills understand. Devanagari from hi-IN recognition
        # ("समय क्या है") is mapped to Roman first, then to English.
        if "password" not in query and not sms_private:
            # Never record a password check in the history. Record what the
            # user actually said, before the Hindi translation.
            append_history(HISTORY_PATH, query)
        # v3.4.0: multi-turn — resolve follow-ups against the turns so
        # far (before adding this one, so "aur batao" repeats the
        # previous command, not itself). Works on the raw query:
        # Roman-Hindi follow-ups only match pre-translation.
        resolved = self.context.resolve(query)
        self.context.add("user", query)
        if resolved is not None:
            kind, value = resolved
            if kind == "remember":
                if value:
                    memory = load_json_file(MEMORY_PATH)
                    if not isinstance(memory, dict):
                        memory = {}
                    memory[f"my {value}"] = value
                    save_json_file(MEMORY_PATH, memory)
                    self.say(self._msg("followup_remembered", topic=value))
                else:
                    self.say(self._msg("followup_no_last"))
                return
            if kind == "repeat":
                if value:
                    query = value
                else:
                    self.say(self._msg("followup_no_last"))
                    return
            elif kind == "weather":
                if value:
                    query = f"weather in {value}"
                else:
                    self.say(self._msg("followup_no_last"))
                    return
        query = translate_hindi(transliterate_devanagari(query))
        if self.lang == "bho":
            # Roman Bhojpuri words ("ka ba" -> "what is") map the same way.
            query = translate_bhojpuri(query)
        self.last_command = query
        if "calculate" in query or self._is_arithmetic(query):
            # v3.8.0 (Worker E): "calculate <thing>" that belongs to an
            # extras skill (tip, EMI, BMI, ...) is routed there first —
            # the arithmetic branch below would try to eval it and fail.
            extras_handler = find_extras_handler(query)
            if extras_handler is not None:
                try:
                    extras_handler(self, query)
                except StopAssistant:
                    raise
                except Exception:  # noqa: BLE001 - extras handlers are arbitrary callables; any failure is logged, never crashes the loop
                    log.exception("Handler failed for query: %s", query)
                    self.say(self._msg("went_wrong"))
                return
            self._calculate(query)
            return
        # Taught memory answers before the skill registry ("what is my
        # favourite colour" would otherwise go to Wikipedia).
        memory = load_json_file(MEMORY_PATH)
        if isinstance(memory, dict):
            taught = answer_from_memory(query, memory)
            if taught:
                self.say(taught)
                return
        handler = find_handler(query)
        if handler is None:
            if is_question(query) and self._ask_web(query):
                return
            # Did you mean? Suggest the closest known command instead of
            # just saying "I didn't understand".
            suggestion = suggest_command(query, COMMANDS)
            if suggestion:
                self.say(self._msg("did_you_mean", suggestion=suggestion))
                return
            self.say(self._msg("unknown"))
            return
        try:
            handler(self, query)
        except StopAssistant:
            raise
        except Exception:  # noqa: BLE001 - handle() dispatches arbitrary skill handlers; any failure is logged, never crashes the loop
            if sms_private:
                log.exception("Handler failed for query: [sms — content hidden]")
            else:
                log.exception("Handler failed for query: %s", query)
            self.say(self._msg("went_wrong"))

    @staticmethod
    def _is_arithmetic(query: str) -> bool:
        expr = query.replace("calculate", "").replace("what is", "").strip()
        return bool(expr) and bool(_ARITHMETIC.fullmatch(expr))

    def _calculate(self, query: str) -> None:
        expr = extract_topic(query, "calculate", "what is")
        if not expr:
            expr = self.ask(self._msg("calculate_what"))
        try:
            self.say(self._msg("answer_is", answer=safe_calculate(expr)))
        except (ValueError, ZeroDivisionError, OverflowError):
            # safe_calculate normalises these to ValueError, but this
            # runs outside the skill-handler try/except, so the catch
            # stays wide on purpose (mirrors the laptop side).
            self.say(self._msg("cannot_calculate"))

    def _ask_web(self, query: str) -> bool:
        """DuckDuckGo instant answer for an unmatched question.

        Returns True when an answer was spoken. Free, no key. When
        DuckDuckGo has nothing, the on-device LLM is asked next (no
        cloud, no key — only when a model is downloaded), and only then
        Gemini, when enabled (opt-in, key on this device only).
        Gemini stays last so the local model is always preferred.
        """
        try:
            url = (
                "https://api.duckduckgo.com/?q="
                f"{quote_plus(query)}&format=json&no_html=1"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            answer = parse_duckduckgo_response(data)
        except (OSError, ValueError, AttributeError, KeyError, TypeError, http.client.HTTPException):
            answer = None
        if answer:
            self.say(self._msg("from_web", answer=answer))
            return True
        if self._ask_llm(query):
            return True
        if not self.gemini_enabled:
            return False
        api_key = load_gemini_key()
        if not api_key:
            log.warning("Gemini is on but no API key is on this device.")
            return False
        gemini_answer = ask_gemini(query, api_key)
        if not gemini_answer:
            return False
        self.say(self._msg("from_gemini", answer=gemini_answer))
        return True

    # -- on-device LLM brain + second brain (v3.5.0) --------------------
    def _repo_root(self) -> str:
        """Repo root (parent of android/) — where peter/ lives.

        The phone update copies the whole repo to
        ~/peter-voice-assistant, so the shared LLM/second-brain modules
        are one folder up. When only the android/ folder was copied,
        the import below just fails and the LLM stays unavailable.
        """
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def llm(self):
        """Lazily built on-device LLM (None when no model/backend).

        Also None when the LLM is off (``llm_enabled`` False), for the
        same reason as the laptop ``Assistant.llm``: callers that ask
        for the LLM object directly must not bypass the flag.

        Imports the shared peter.llm module from the repo root; the
        model file (~/.peter/models/) is only opened on first use, so
        starting Peter stays fast.
        """
        if not getattr(self, "llm_enabled", True):
            return None
        if self._llm is None:
            try:
                root = self._repo_root()
                if root not in sys.path:
                    sys.path.insert(0, root)
                from peter.llm import LocalLLM

                self._llm = LocalLLM()
            except (ImportError, OSError):
                log.warning("On-device LLM unavailable on this phone.")
                self._llm = False
        if not self._llm:
            return None
        return self._llm if self._llm.available() else None

    def second_brain(self):
        """Lazily built local notes index (built on first use)."""
        if self._second_brain is None:
            try:
                root = self._repo_root()
                if root not in sys.path:
                    sys.path.insert(0, root)
                from peter.secondbrain import SecondBrain

                self._second_brain = SecondBrain(project_root=root)
            except (ImportError, OSError):
                log.warning("Second brain unavailable on this phone.")
                self._second_brain = False
        return self._second_brain if self._second_brain else None

    def _ask_llm(self, query: str) -> bool:
        """Ask the on-device LLM. Returns True when an answer was spoken.

        Skipped (False) when the LLM is off, or when no model file or
        backend is on this phone — the caller then tries Gemini or
        says it does not know. A missing model is never faked.
        """
        if not self.llm_enabled:
            return False
        llm = self.llm()
        if llm is None:
            return False
        answer = llm.ask(query)
        if not answer:
            return False
        # Remember the topic so "aur batao" / "usko yaad rakhna" can
        # refer back to this question (v3.4.0 multi-turn).
        self.context.note_topic(query)
        self.say(self._msg("from_llm", answer=answer))
        return True

    def wait_for_wake_word(self) -> None:
        """Sleep until someone says "Hey Peter" (voice mode only, off by default).

        When a real OpenWakeWord model is on this device it scores the
        microphone directly; otherwise the v3.2.0 spotter (listen for the
        phrase in recognised speech) runs instead — a loud TV can wake
        that one, and it uses more battery than idle, so keep the phone
        charging for long sessions.
        """
        if self.text_mode or not self.voice_mode:
            return
        print("Waiting for 'Hey Peter'... (say 'stop' to exit)")
        if self._wake_with_openwakeword():
            return
        while not self.stop_requested:
            try:
                ok, _ = run_cmd(
                    ["termux-microphone-record", "-f", REC_PATH, "-l", "2"],
                    timeout=10,
                )
                if not ok or not os.path.exists(REC_PATH):
                    time.sleep(1)
                    continue
                with open(REC_PATH, "rb") as f:
                    data = f.read()
                if rms_of_pcm(data[44:], 2) < SPEECH_RMS_THRESHOLD:
                    # Quiet: sleep instead of recognising (saves battery).
                    time.sleep(0.5)
                    continue
                text = self._recognise(REC_PATH)
                if not text:
                    continue
                if "stop" in text and "peter" not in text:
                    self.stop_requested = True
                    return
                if "peter" in text:
                    return
            except (KeyboardInterrupt, EOFError):
                return
            except Exception:  # noqa: BLE001 - listen loop: file IO, PCM math and the recogniser can fail in varied ways; any failure sleeps and retries, never kills the loop
                log.exception("Wake-word listen failed.")
                time.sleep(1)

    def _wake_with_openwakeword(self) -> bool:
        """Wake-word loop with the real OpenWakeWord model. False when absent.

        Needs ``pip install openwakeword`` plus a decoded "hey peter"
        model (see android/README.md). Scores 2-second microphone
        bursts with the model; returns True only when it actually
        waited and heard the wake word. False means "no model" and the
        caller falls back to the energy-gated spotter.
        """
        detector = self.hotword_detector()
        if detector is None:
            return False
        print("Hotword model loaded — listening for 'Hey Peter'.")
        while not self.stop_requested:
            try:
                pcm = self._record_pcm_16k(seconds=2)
                if pcm is None:
                    time.sleep(1)
                    continue
                if detector.is_wake_word(pcm):
                    return True
            except (KeyboardInterrupt, EOFError):
                return False
            except Exception:  # noqa: BLE001 - recorder plus onnxruntime hotword scoring; errors have no common typed base
                log.exception("Hotword listen failed.")
                time.sleep(1)
        return False

    # -- scheduler + battery announcements -----------------------------------

    def _start_schedule_thread(self) -> None:
        if self._schedule_thread is not None:
            return

        def _loop() -> None:
            while not self.stop_requested:
                try:
                    self._fire_due_schedules()
                    self._fire_due_alarms()
                    self._fire_nudges()
                except Exception:  # noqa: BLE001 - the scheduler thread fires arbitrary jobs/alarms/nudges; any failure is logged, never kills the thread
                    log.exception("Scheduler check failed.")
                for _ in range(60):
                    if self.stop_requested:
                        return
                    time.sleep(0.5)

        self._schedule_thread = threading.Thread(target=_loop, daemon=True)
        self._schedule_thread.start()

    def _fire_due_schedules(self) -> None:
        schedules = load_json_file(SCHEDULES_PATH)
        if not isinstance(schedules, list) or not schedules:
            return
        now = datetime.datetime.now()
        due = due_schedules(schedules, now)
        if not due:
            return
        today = now.strftime("%Y-%m-%d")
        for entry in due:
            entry["last_fired"] = today
            self._last_fired = {"kind": "reminder", "text": entry.get("task", "")}
            self.say(f"Reminder: {entry.get('task')}.")
        save_json_file(SCHEDULES_PATH, schedules)

    def start_announcement_thread(self) -> None:
        """Hourly time + battery announcements while Peter runs."""
        if self._announce_thread is not None and self._announce_thread.is_alive():
            return

        def _loop() -> None:
            while self.announce_battery and not self.stop_requested:
                for _ in range(120):  # wait ~1 hour in 30s slices
                    if not self.announce_battery or self.stop_requested:
                        return
                    time.sleep(30)
                if not self.announce_battery or self.stop_requested:
                    return
                percent = None
                ok, out = run_cmd(["termux-battery-status"], timeout=10)
                if ok:
                    try:
                        percent = json.loads(out).get("percentage")
                    except ValueError:
                        percent = None
                now = datetime.datetime.now().strftime("%I:%M %p")
                self.say(battery_announcement_text(percent, now, self.lang))

        self._announce_thread = threading.Thread(target=_loop, daemon=True)
        self._announce_thread.start()

    # -- main loop ------------------------------------------------------------
    def _startup_checks(self) -> None:
        """Plain-language notes about missing voice pieces (voice mode only).

        Speech recognition shells out to the `flac` binary; without it
        every recording fails with a confusing error, so say so up front.
        """
        if self.text_mode:
            return
        if not flac_available():
            print(
                "Note: `flac` is not installed, so voice recognition cannot "
                "work yet. Run `pkg install flac` in Termux, then restart Peter."
            )

    def run(self) -> None:
        print(f"{ASSISTANT_NAME} starting on Android... (say 'stop' to exit)")
        self._startup_checks()
        if self.offline:
            recognizer = self.offline_recognizer()
            if recognizer is None or not recognizer.available():
                self.say(self._msg("offline_no_model"))
                self.offline = False
        self._start_schedule_thread()
        if self.dashboard:
            url = self.start_web_dashboard()
            print(f"Dashboard: {url} (read-only, this device only)")
        if self.telegram:
            self.start_telegram()
        if self.wake_word and not self.text_mode:
            self.wait_for_wake_word()
            if self.stop_requested:
                return
        self.greet()
        self.maybe_suggest_battery_saver()
        while not self.stop_requested:
            try:
                query = self.listen()
            except (KeyboardInterrupt, EOFError):
                self.say(self._msg("goodbye_short", name=USER_NAME))
                break
            if not query:
                continue
            try:
                self.handle(query)
            except StopAssistant:
                break
            except (KeyboardInterrupt, EOFError):
                self.say(self._msg("goodbye_short", name=USER_NAME))
                break
            if self.stop_requested:
                break


# --------------------------------------------------------------------------
# Skills
# --------------------------------------------------------------------------

# ------------------------------------------------------------- small talk





# ------------------------------------------------------------- about the user

@command(
    ["mera naam", "my name", "who am i", "tell me about me", "about me",
     "mera college", "my college", "kahan padhta",
     "mera youtube", "my youtube", "mera channel", "my channel",
     "mera goal", "my goal", "mere bots", "my bots", "mera telegram",
     "kahan se", "mera interest", "my interests",
     "mera repo", "my repo",
     "phone number", "mera number", "my number", "mobile number",
     "date of birth", "dob", "mera birthday", "my birthday",
     "mera email", "my email", "meri email", "email id", "mail id"],
    "Answer questions about the user from their profile",
)
def about_user(ctx, query):
    answer = answer_about_user(query, ctx.knowledge, ctx.private_info)
    if answer:
        ctx.say(answer)
        return
    # Fall back to things the user taught Peter ("remember that ...").
    memory = load_json_file(MEMORY_PATH)
    if isinstance(memory, dict):
        taught = answer_from_memory(query, memory, _lang_of(ctx))
        if taught:
            ctx.say(taught)
            return
    ctx.say(ctx._msg("dont_know_about_user"))


# ------------------------------------------------------------- timers, news, converters
# Registered BEFORE the time & date section on purpose: "set a timer"
# contains the word "time", so the timer handler must win over tell_time.









def _alarm_fired(ctx, time_label: str) -> None:
    ctx._last_fired = {"kind": "alarm", "text": time_label}
    toast(f"Alarm — {time_label}")
    vibrate(500)
    ctx.say(ctx._msg("alarm_fired", time=time_label))


@command(["set an alarm", "set alarm", "alarm for", "alarm"], "Set an alarm for a clock time (notification + voice when it fires)")
def set_alarm(ctx, query):
    # v3.4.0: recurring / list / cancel all live here, because every
    # one of those phrases contains "alarm".
    if any(w in query for w in ("roz", "every day", "daily", "har roz", "pratidin")):
        return _alarm_add_daily(ctx, query)
    if any(w in query for w in ("dikhao", "show", "list", "mere alarm", "my alarms")):
        return _alarm_list(ctx, query)
    if any(w in query for w in ("stop", "cancel", "band", "hatao", "delete", "remove")):
        return _alarm_cancel(ctx, query)
    parsed = parse_alarm_time(query)
    if not parsed:
        ctx.say(ctx._msg("alarm_how"))
        return
    hour, minute = parsed
    delay = seconds_until_alarm(hour, minute)
    label = f"{hour:02d}:{minute:02d}"
    timer = threading.Timer(delay, _alarm_fired, args=(ctx, label))
    timer.daemon = True  # never block exiting the program
    timer.start()
    ACTIVE_ALARMS.append({"time": label, "seconds": delay})
    ctx.say(ctx._msg("alarm_set", time=label))










@command(["open file", "open folder", "find file"], "Open a file by name (Downloads, Documents, DCIM)")
def open_file_by_name(ctx, query):
    name = extract_topic(query, "open file", "open folder", "find file").strip()
    if not name:
        name = ctx.ask(ctx._msg("file_ask")).strip()
    if not name:
        return
    path = find_phone_file(name)
    if not path:
        ctx.say(ctx._msg("open_file_not_found", name=name))
        return
    ok, error = run_cmd(["termux-open", path], timeout=10)
    if ok:
        ctx.say(ctx._msg("opening", name=os.path.basename(path)))
    else:
        ctx.say(ctx._msg("open_file_failed", path=path, error=error))


# ------------------------------------------------------------- clipboard
# Registered BEFORE the web section on purpose: "what is in my clipboard"
# contains "what is", so the clipboard handler must win over Wikipedia.

@command(["copy to clipboard", "copy"], "Copy text to the clipboard")
def clipboard_set(ctx, query):
    text = query
    for word in ("copy to clipboard", "copy"):
        text = text.replace(word, "", 1)
    text = text.replace("to clipboard", "").strip()
    if not text:
        text = ctx.ask(ctx._msg("copy_ask")).strip()
    if not text:
        return
    ok, error = run_cmd(["termux-clipboard-set", text], timeout=10)
    if ok:
        ctx.say(ctx._msg("clipboard_copied"))
    else:
        ctx.say(ctx._msg("clipboard_copy_failed", error=error))


@command(["what is in my clipboard", "read clipboard", "paste", "clipboard"], "Read the clipboard")
def clipboard_get(ctx, query):
    ok, out = run_cmd(["termux-clipboard-get"], timeout=10)
    if not ok:
        ctx.say(ctx._msg("clipboard_read_failed", error=out))
        return
    if out:
        ctx.say(ctx._msg("clipboard_is", text=out))
    else:
        ctx.say(ctx._msg("clipboard_empty"))


# ------------------------------------------------------------- memory, help, history, schedules
# Registered BEFORE the time & date and reminders sections on purpose:
# "find in my notes" contains "note" (take_note) and "remind me every day"
# contains "remind me" (remind) — the specific handlers must win.

@command(["remember that", "remember my", "remember the"], "Teach Peter a fact about you")
def remember(ctx, query):
    parsed = parse_remember(query)
    if not parsed:
        ctx.say(ctx._msg("remember_how"))
        return
    key, value = parsed
    memory = load_json_file(MEMORY_PATH)
    if not isinstance(memory, dict):
        memory = {}
    memory[key] = value
    if save_json_file(MEMORY_PATH, memory):
        label = key[3:] if key.startswith("my ") else key
        ctx.say(ctx._msg("remember_saved", label=label, value=value))
    else:
        ctx.say(ctx._msg("remember_failed"))


@command(["what do you remember", "what did i tell you", "recall"], "Recall what Peter was taught")
def recall(ctx, query):
    memory = load_json_file(MEMORY_PATH)
    if not isinstance(memory, dict):
        memory = {}
    ctx.say(recall_memory(memory, _lang_of(ctx)))




@command(["show my history", "my history", "show history"], "Show recent commands")
def show_history(ctx, query):
    entries = read_history(HISTORY_PATH)
    if not entries:
        ctx.say(ctx._msg("history_empty"))
        return
    lines = [f"{entry['time']}: {entry['command']}" for entry in entries]
    ctx.say(ctx._msg("history_list", items="; ".join(lines)))


@command(["remind me every day"], "Set a daily reminder (fires while Peter runs)")
def schedule_reminder(ctx, query):
    parsed = parse_schedule(query)
    if not parsed:
        ctx.say(ctx._msg("reminder_how"))
        return
    when, task = parsed
    schedules = load_json_file(SCHEDULES_PATH)
    if not isinstance(schedules, list):
        schedules = []
    schedules.append({"time": when, "task": task, "last_fired": ""})
    if save_json_file(SCHEDULES_PATH, schedules):
        ctx.say(ctx._msg("reminder_saved", when=when, task=task))
    else:
        ctx.say(ctx._msg("reminder_save_failed"))


@command(["show my reminders", "list my reminders", "my reminders"], "List daily reminders")
def list_reminders(ctx, query):
    schedules = load_json_file(SCHEDULES_PATH)
    if not isinstance(schedules, list) or not schedules:
        ctx.say(ctx._msg("reminders_empty"))
        return
    lines = [f"{entry.get('time')} — {entry.get('task')}" for entry in schedules]
    ctx.say(ctx._msg("reminders_list", items="; ".join(lines)))


@command(["find in my notes", "search my notes", "search notes"], "Search your notes")
def search_my_notes(ctx, query):
    word = extract_topic(query, "find in my notes", "search my notes", "search notes").strip()
    if not word:
        word = ctx.ask("What should I search for in your notes?").strip()
    if not word:
        return
    matches = search_notes(NOTES_PATH, word)
    if not matches:
        ctx.say(ctx._msg("notes_not_found", word=word))
        return
    shown = matches[-5:]
    ctx.say(ctx._msg("notes_found", count=len(matches), word=word, items=" ".join(shown)))


# ------------------------------------------------------------- second brain (v3.5.0)
# Registered BEFORE take_note on purpose: "mere notes me ..." contains
# "note", so the specific second-brain handler must win.













# ------------------------------------------------------------- battery announcements
# Registered BEFORE the phone section on purpose: "battery announcements on"
# contains "battery", so this handler must win over the battery status one.





# ------------------------------------------------------------- time & date





# ------------------------------------------------------------- reminders

@command(["remind me"], "Set a reminder (works while Peter is running)")
def remind(ctx, query):
    parsed = parse_reminder(query)
    if not parsed:
        ctx.say(ctx._msg("remind_how"))
        return
    minutes, text = parsed
    fire_at = datetime.datetime.now() + datetime.timedelta(minutes=minutes)
    with open(REMINDERS_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{fire_at.strftime('%Y-%m-%d %H:%M')}] {text}\n")
    thread = threading.Thread(
        target=_fire_reminder, args=(ctx, minutes * 60, text), daemon=True
    )
    thread.start()
    ctx.say(ctx._msg("remind_set", minutes=minutes, text=text))


def _fire_reminder(ctx, delay_seconds: int, text: str) -> None:
    time.sleep(delay_seconds)
    toast(f"Reminder: {text}")
    vibrate(300)
    ctx._last_fired = {"kind": "reminder", "text": text}
    ctx.say(ctx._msg("reminder_fired", text=text))


# ------------------------------------------------------------- web


# Apps opened with a real Android intent (no root needed).


@command(["open"], "Open a website or app")
def open_something(ctx, query):
    for name, url in SITES.items():
        if name in query:
            _open_url(ctx, url, name)
            return
    for name, intent in APP_INTENTS.items():
        if name in query:
            ok, error = run_cmd(intent, timeout=10)
            if ok:
                ctx.say(ctx._msg("opening", name=name))
            else:
                ctx.say(ctx._msg("open_failed", name=name, error=error))
            return
    ctx.say(ctx._msg("open_unknown"))


def _open_url(ctx, url: str, name: str) -> None:
    ok, error = run_cmd(["termux-open-url", url], timeout=10)
    if ok:
        ctx.say(ctx._msg("opening", name=name))
    else:
        ctx.say(ctx._msg("open_api_missing", name=name))
        log.warning("termux-open-url failed: %s", error)


@command(["search"], "Google search")
def search_web(ctx, query):
    topic = extract_topic(query, "search", "for")
    if not topic:
        topic = ctx.ask(ctx._msg("search_ask"))
    if topic:
        _open_url(
            ctx,
            f"https://www.google.com/search?q={quote_plus(topic)}",
            "Google search",
        )


@command(["play"], "Play something on YouTube")
def play(ctx, query):
    song = extract_topic(query, "play")
    if not song:
        song = ctx.ask(ctx._msg("play_ask"))
    if song:
        _open_url(
            ctx,
            f"https://www.youtube.com/results?search_query={quote_plus(song)}",
            "YouTube",
        )






# ------------------------------------------------------------- fun & notes



@command(["take a note", "note"], "Save a note with date and time")
def take_note(ctx, query):
    # v3.4.0: "5 minute baad phir yaad dilana" becomes "phir note
    # dilana" after translation, so it lands here — it is a snooze,
    # not a note.
    if "snooze" in query or "phir note" in query or "baad phir" in query:
        return _snooze(ctx, query)
    text = extract_topic(query, "take a note", "note")
    if not text:
        text = ctx.ask(ctx._msg("note_ask"))
    if not text:
        return
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(NOTES_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {text}\n")
    vibrate(100)
    ctx.say(ctx._msg("note_saved"))


# ------------------------------------------------------------- phone



def _dial_number(ctx, number: str) -> None:
    """Open the dialler for ``number`` (the user presses Call)."""
    ok, error = run_cmd(
        ["am", "start", "-a", "android.intent.action.DIAL", "-d", f"tel:{number}"],
        timeout=10,
    )
    if ok:
        ctx.say(ctx._msg("call_opening", number=number))
    else:
        ctx.say(ctx._msg("call_failed", error=error))


def call_contact_by_name(ctx, name: str) -> None:
    """Call a contact by name: Termux contacts first, contacts.json fallback.

    No match / multiple matches asks which one. A single match opens
    the dialler (the user presses Call), after the voice check and the
    PIN gate. Numbers are never logged.
    """
    contacts = load_termux_contacts()
    if not contacts:
        contacts = load_contacts(CONTACTS_PATH)
    if not contacts:
        ctx.say(ctx._msg("contacts_empty"))
        return
    if not name:
        ctx.say(ctx._msg("contacts_how"))
        return
    matches = find_contacts(name, contacts)
    if not matches:
        ctx.say(ctx._msg("contact_no_contact", name=name))
        return
    if len(matches) > 1:
        names = ", ".join(str(m.get("name")) for m in matches)
        ctx.say(ctx._msg("contact_which", names=names))
        return
    contact = matches[0]
    if not _check_speaker(ctx):
        return
    if not ctx.check_pin():
        return
    _dial_number(ctx, str(contact.get("number")))


@command(["call"], "Call a number or a contact by name (opens the dialler, you press Call)")
def call_number(ctx, query):
    number = parse_phone_number(query)
    if number:
        if not ctx.check_pin():
            return
        if not _check_speaker(ctx):
            return
        _dial_number(ctx, number)
        return
    name = parse_contact_call(query)
    if name:
        # Contact path does its own voice check + PIN (once each).
        call_contact_by_name(ctx, name)
        return
    asked = ctx.ask(ctx._msg("call_ask"))
    number = parse_phone_number(asked)
    if number:
        if not ctx.check_pin():
            return
        if not _check_speaker(ctx):
            return
        _dial_number(ctx, number)
        return
    name = parse_contact_call(asked)
    if name:
        call_contact_by_name(ctx, name)
        return
    ctx.say(ctx._msg("call_no_number"))


@command(["send sms", "send a sms", "text"], "Text someone (opens Messages, you press Send)")
def send_sms(ctx, query):
    if not ctx.check_pin():
        return
    if not _check_speaker(ctx):
        return
    number = parse_phone_number(query)
    if not number:
        number = parse_phone_number(ctx.ask(ctx._msg("sms_ask_number")))
    if not number:
        ctx.say(ctx._msg("sms_no_number"))
        return
    message = extract_topic(query, "send sms", "send a sms", "text", number)
    if not message:
        message = ctx.ask(ctx._msg("sms_ask_text"))
    if not message:
        return
    ok, error = run_cmd(
        [
            "am", "start", "-a", "android.intent.action.SENDTO",
            "-d", f"sms:{number}", "--es", "sms_body", message,
        ],
        timeout=10,
    )
    if ok:
        ctx.say(ctx._msg("sms_opening", number=number))
    else:
        ctx.say(ctx._msg("sms_failed", error=error))


@command(["flashlight", "torch"], "Turn the flashlight on or off")
def flashlight(ctx, query):
    if "off" in query:
        action = "off"
    elif "on" in query:
        action = "on"
    else:
        action = ctx.ask(ctx._msg("flashlight_ask")).lower().strip()
        if action not in ("on", "off"):
            ctx.say(ctx._msg("flashlight_same"))
            return
    ok, error = run_cmd(["termux-torch", action], timeout=10)
    if ok:
        ctx.say(ctx._msg("flashlight_set", action=action))
    else:
        ctx.say(ctx._msg("flashlight_fail", error=error))


@command(["volume"], "Change the media volume (up / down / mute)")
def volume(ctx, query):
    ok, out = run_cmd(["termux-volume"], timeout=10)
    if not ok:
        ctx.say(ctx._msg("volume_read_fail"))
        return
    try:
        volumes = json.loads(out)
        music = volumes.get("music", {})
        current = int(music.get("volume", 7))
        maximum = int(music.get("max_volume", 15))
    except (ValueError, TypeError, AttributeError):
        ctx.say(ctx._msg("volume_parse_fail"))
        return
    if "mute" in query:
        new_level = 0
    elif "up" in query:
        new_level = min(maximum, current + 3)
    elif "down" in query:
        new_level = max(0, current - 3)
    else:
        ctx.say(ctx._msg("volume_how"))
        return
    ok, error = run_cmd(["termux-volume", "music", str(new_level)], timeout=10)
    if ok:
        ctx.say(ctx._msg("volume_set", level=new_level, maximum=maximum))
    else:
        ctx.say(ctx._msg("volume_set_fail", error=error))


@command(["battery"], "Battery level and charging status")
def battery(ctx, query):
    # v3.4.0: "battery saver ..." lives here — "battery" is this
    # skill's keyword, so it wins the routing for that phrase.
    if "saver" in query:
        return _battery_saver_command(ctx, query)
    ok, out = run_cmd(["termux-battery-status"], timeout=10)
    if not ok:
        ctx.say(ctx._msg("battery_read_fail"))
        return
    try:
        data = json.loads(out)
    except ValueError:
        ctx.say(ctx._msg("battery_parse_fail"))
        return
    percent = data.get("percentage")
    status = str(data.get("status", "")).lower()
    plugged = str(data.get("plugged", ""))
    if percent is None:
        ctx.say(ctx._msg("battery_no_level"))
        return
    extra = ""
    if status == "charging":
        extra = " and charging" if _lang_of(ctx) == "en" else " और चार्ज हो रही है"
    elif plugged and plugged.upper() != "UNPLUGGED":
        extra = " and plugged in" if _lang_of(ctx) == "en" else " और चार्जर लगा है"
    ctx.say(ctx._msg("battery_is", percent=percent, extra=extra))


@command(["system status"], "Battery and free storage")
def system_status(ctx, query):
    ok, out = run_cmd(["termux-battery-status"], timeout=10)
    battery_part = "battery unknown"
    if ok:
        try:
            battery_part = f"battery {json.loads(out).get('percentage')} percent"
        except ValueError:
            pass
    free_gb = shutil.disk_usage(BASE_DIR).free / (1024 ** 3)
    ctx.say(ctx._msg("system_status", parts=f"{battery_part}, free storage {free_gb:.1f} GB"))




# ------------------------------------------------------------- social media

@command(["draft a post", "write a post", "post on"], "Draft a social media post (you press Post)")
def draft_post(ctx, query):
    topic = extract_topic(query, "draft a post", "write a post", "post on")
    if not topic:
        topic = ctx.ask(ctx._msg("draft_topic_ask"))
    if not topic:
        return
    app = ctx.ask(
        ctx._msg("draft_app_ask")
    ).lower().strip()
    app = app if app in ("instagram", "facebook", "whatsapp") else "instagram"
    caption = topic.strip().capitalize()
    hashtags = " ".join("#" + word for word in topic.split() if word.isalpha())
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(DRAFTS_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] ({app}) {caption}\n{hashtags}\n\n")
    _open_url(ctx, SITES[app], app)
    ctx.say(ctx._msg("draft_saved", app=app))


# ------------------------------------------------------------- security



@command(["phone security check", "is my phone safe", "security check"], "Phone security status (only what can be checked without root)")
def phone_security(ctx, query):
    facts = get_phone_security_status()
    lines = [ctx._msg("phone_security_intro")]
    lines.extend(f"{label}: {value}." for label, value in facts)
    lines.append(ctx._msg("phone_security_note"))
    ctx.say(" ".join(lines))






# ------------------------------------------------------------- phone hardware

@command(["take a photo", "take photo", "take a picture", "camera"], "Take a photo (needs camera permission)")
def take_photo(ctx, query):
    folder = os.path.join(os.path.expanduser("~"), "storage", "dcim", "Peter")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        pass
    path = os.path.join(
        folder, datetime.datetime.now().strftime("photo-%Y%m%d-%H%M%S.jpg")
    )
    ok, error = run_cmd(["termux-camera-photo", path], timeout=30)
    if ok and os.path.isfile(path):
        ctx.say(ctx._msg("photo_saved", path=path))
    else:
        ctx.say(ctx._msg("photo_failed", error=error))


@command(["where am i", "my location", "location"], "Current location (needs GPS permission)")
def my_location(ctx, query):
    ok, out = run_cmd(["termux-location", "-p", "gps", "-r", "once"], timeout=30)
    if not ok:
        ctx.say(ctx._msg("location_failed", error=out))
        return
    try:
        data = json.loads(out)
        ctx.say(
            ctx._msg(
                "location_is",
                latitude=data["latitude"],
                longitude=data["longitude"],
            )
        )
    except (ValueError, KeyError):
        ctx.say(ctx._msg("location_parse_fail"))


@command(["vibrate"], "Vibrate the phone")
def vibrate_command(ctx, query):
    if not termux_cmd_available("termux-vibrate"):
        ctx.say(ctx._msg("vibrate_needs_api"))
        return
    vibrate(500)
    ctx.say(ctx._msg("vibrating"))


@command(["whatsapp"], "Open a WhatsApp chat (you type and send, no auto-sending)")
def whatsapp_message(ctx, query):
    number = parse_phone_number(query)
    if not number:
        ctx.say(ctx._msg("whatsapp_no_number"))
        return
    message = extract_topic(query, "whatsapp", number).strip()
    url = "https://wa.me/" + number
    if message:
        url += "?text=" + quote_plus(message)
    ok, error = run_cmd(["termux-open-url", url], timeout=10)
    if ok:
        ctx.say(ctx._msg("whatsapp_opened", number=number))
    else:
        ctx.say(ctx._msg("whatsapp_failed", error=error))


# ------------------------------------------------------------- UPI payments
# Peter NEVER asks for, stores, types or handles the UPI PIN, and NEVER
# auto-sends money. Peter only opens a prefilled UPI payment link in the
# user's own UPI app; the user completes the payment there with his own
# UPI PIN. See the helpers block above for the full explanation.

@command(["pay ", "upi payment", "payment karo", "upi se pay"], "Pay by UPI (opens your UPI app, you pay with your own PIN)")
def upi_pay(ctx, query):
    amount, recipient = parse_payment_command(query)
    if amount is None or not recipient:
        ctx.say(ctx._msg("upi_how"))
        return
    # Phase 5.0 item 6.2: refuse a zero / negative / over-cap amount
    # before resolving the payee or asking anything — a misheard
    # amount must never open a payment link, and the confirmation
    # that follows always shows the exact amount + payee + UPI ID.
    if amount <= 0 or amount > MAX_UPI_AMOUNT:
        ctx.say(ctx._msg("upi_bad_amount"))
        return
    upi_id = resolve_payee(recipient, load_payees())
    if not upi_id:
        ctx.say(ctx._msg("upi_no_payee", recipient=recipient))
        return
    # Peter PIN lock (if set) guards the payment link, not the UPI PIN.
    if not ctx.check_pin():
        return
    # Voice check when a voiceprint is enrolled (fails closed).
    if not _check_speaker(ctx):
        return
    name = upi_id.split("@")[0] if "@" in recipient else recipient
    link = build_upi_link(upi_id, name, amount)
    yes = ("yes", "confirm", "sure", "yes sure", "haan", "ha")
    answer = ctx.ask(
        ctx._msg("upi_confirm", amount=f"{amount:g}", recipient=recipient, upi_id=upi_id)
    ).strip().lower()
    if answer not in yes:
        ctx.say(ctx._msg("upi_cancelled"))
        return
    if confirmations_needed(amount) == 2:
        second = ctx.ask(
            ctx._msg("upi_confirm_big", amount=f"{amount:g}", recipient=recipient)
        ).strip().lower()
        if second not in yes:
            ctx.say(ctx._msg("upi_cancelled"))
            return
    ok, error = run_cmd(["termux-open", link], timeout=10)
    if ok:
        ctx.say(ctx._msg("upi_opened", amount=f"{amount:g}", recipient=recipient))
    else:
        ctx.say(ctx._msg("upi_open_failed", error=error, link=link))


@command(["save payee"], "Save a payee name with a UPI ID (phone only, never uploaded)")
def save_payee_command(ctx, query):
    parts = extract_topic(query, "save payee").strip().split()
    if len(parts) < 2:
        ctx.say(ctx._msg("payee_how"))
        return
    name, upi_id = parts[0], parts[-1]
    if not is_valid_upi_id(upi_id):
        ctx.say(ctx._msg("payee_bad_id", upi_id=upi_id))
        return
    if save_payee(name, upi_id):
        ctx.say(ctx._msg("payee_saved", name=name, upi_id=upi_id))
    else:
        ctx.say(ctx._msg("payee_failed"))


# ------------------------------------------------------------- directions, translate, cricket, wifi, speed

@command(["directions to", "directions"], "Google Maps directions to a place")
def directions(ctx, query):
    place = extract_topic(query, "directions to", "directions").strip()
    if not place:
        place = ctx.ask(ctx._msg("directions_ask")).strip()
    if not place:
        return
    ok, error = run_cmd(["termux-open-url", build_directions_url(place)], timeout=10)
    if ok:
        ctx.say(ctx._msg("directions_opening", place=place))
    else:
        ctx.say(ctx._msg("directions_failed", error=error))






@command(["which wifi", "wifi am i on", "wifi status"], "Which Wi-Fi network you are on")
def wifi_status(ctx, query):
    ok, out = run_cmd(["termux-wifi-connectioninfo"], timeout=10)
    if not ok:
        ctx.say(ctx._msg("wifi_fail", error=out))
        return
    try:
        ssid = parse_wifi_connectioninfo(json.loads(out))
    except ValueError:
        ssid = None
    if not ssid:
        ctx.say(ctx._msg("wifi_not_connected"))
        return
    ctx.say(ctx._msg("wifi_on", ssid=ssid))


@command(["check my internet speed", "internet speed", "speed test"], "Measure download speed + ping (no key)")
def speed_test(ctx, query):
    import time

    try:
        url = "https://speed.cloudflare.com/__down?bytes=1000000"
        req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.0"})
        start = time.monotonic()
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read()
        seconds = time.monotonic() - start
        speed = format_speed(len(data), seconds)
    except (OSError, ValueError, http.client.HTTPException):
        ctx.say(ctx._msg("speed_fail"))
        return
    if speed is None:
        ctx.say(ctx._msg("speed_fail"))
        return
    text = ctx._msg("speed_result", speed=speed)
    ok, out = run_cmd(["ping", "-c", "1", "8.8.8.8"], timeout=10)
    ping = parse_ping_output(out) if ok else None
    if ping is not None:
        text += ctx._msg("speed_ping", ping=f"{ping:g}")
    ctx.say(text)


# ------------------------------------------------------------- wallpaper, battery announcements, voice

@command(["change my wallpaper", "change wallpaper", "wallpaper"], "Set a random wallpaper from your Wallpapers folder")
def change_wallpaper(ctx, query):
    for folder in wallpaper_folders():
        path = pick_wallpaper(folder)
        if path:
            ok, error = run_cmd(["termux-wallpaper", "-f", path], timeout=15)
            if ok:
                ctx.say(ctx._msg("wallpaper_changed", name=os.path.basename(path)))
            else:
                ctx.say(ctx._msg("wallpaper_failed", error=error))
            return
    ctx.say(ctx._msg("wallpaper_none"))


@command(["change your voice", "change voice", "next voice"], "Switch to another TTS engine voice")
def change_voice(ctx, query):
    ok, out = run_cmd(["termux-tts-engines"], timeout=10)
    if not ok or not out.strip():
        ctx.say(ctx._msg("voice_change_unavailable"))
        return
    engines = [line.strip() for line in out.splitlines() if line.strip()]
    current = ctx.tts_engine
    index = engines.index(current) if current in engines else -1
    nxt = next_voice_index(index, len(engines))
    engine = engines[nxt]
    test_ok, _ = run_cmd(
        ["termux-tts-speak", "-e", engine, "Hello, this is my new voice."],
        timeout=15,
    )
    if not test_ok:
        ctx.say(ctx._msg("voice_change_failed", engine=engine))
        return
    ctx.tts_engine = engine
    ctx.say(ctx._msg("voice_changed", engine=engine))


# ------------------------------------------------------------- honest limits





# ------------------------------------------------------------- v3.2.0
# Good-morning routine + briefing, Gemini opt-in, offline mode, sync.

def _fetch_news_titles(limit: int = 3) -> list[str]:
    """Top news headlines, or [] when the feed is unreachable."""
    try:
        req = urllib.request.Request(
            "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return parse_news_rss(resp.read().decode("utf-8", "replace"), limit=limit)
    except (OSError, ValueError, http.client.HTTPException):
        return []


def _fetch_weather_text(city: str) -> str | None:
    """Short weather line ("Sunny +28°C") or None when unreachable."""
    try:
        import requests

        resp = requests.get(
            f"https://wttr.in/{quote_plus(city)}?format=%C+%t", timeout=10
        )
        if resp.ok and resp.text.strip():
            return resp.text.strip()
    except (ImportError, OSError, ValueError):
        return None
    return None


def _briefing_parts(ctx) -> dict:
    """Time, weather, news, reminders and classes for a briefing."""
    lang = _lang_of(ctx)
    now = datetime.datetime.now()
    if lang == "hi":
        time_str = format_time_hindi(now)
        date_str = format_date_hindi(now)
    else:
        time_str = now.strftime("%I:%M %p")
        date_str = now.strftime("%A, %d %B %Y")
    city = "Noida"
    weather = _fetch_weather_text(city)
    weather_part = (
        ctx._msg("briefing_weather", city=city, condition=weather)
        if weather
        else ctx._msg("briefing_weather_fail")
    )
    titles = _fetch_news_titles(limit=3)
    news_part = (
        ctx._msg("briefing_news", titles=" ".join(titles))
        if titles
        else ctx._msg("briefing_news_fail")
    )
    schedules = load_json_file(SCHEDULES_PATH)
    if isinstance(schedules, list) and schedules:
        items = "; ".join(
            f"{entry.get('time')} — {entry.get('task')}" for entry in schedules
        )
        reminders_part = ctx._msg("briefing_reminders", items=items)
    else:
        reminders_part = ctx._msg("briefing_no_reminders")
    timetable = load_timetable()
    if not timetable:
        classes_part = ctx._msg("briefing_timetable_empty")
    else:
        classes = classes_today(timetable)
        if classes:
            classes_part = ctx._msg(
                "briefing_classes",
                items=", ".join(
                    f"{entry['time']} {entry['subject']}" for entry in classes
                ),
            )
        else:
            classes_part = ctx._msg("briefing_no_classes")
    upcoming = upcoming_deadlines(DEADLINES_PATH)
    if upcoming:
        deadlines_part = ctx._msg(
            "briefing_deadlines",
            items="; ".join(
                f"{entry['subject']} ({entry['date']})" for entry in upcoming
            ),
        )
    else:
        deadlines_part = ctx._msg("briefing_no_deadlines")
    return {
        "time": time_str,
        "date": date_str,
        "weather": weather_part,
        "news": news_part,
        "reminders": reminders_part,
        "classes": classes_part,
        "deadlines": deadlines_part,
    }


@command(["good morning", "suprabhat", "shubh prabhat"], "Good-morning routine: time, weather, news, reminders, classes")
def good_morning(ctx, query):
    parts = _briefing_parts(ctx)
    ctx.say(ctx._msg("good_morning", name=USER_NAME, **parts))


@command(["morning briefing", "briefing", "my briefing", "aaj ka plan"], "Morning briefing: time, weather, news, reminders, classes")
def morning_briefing(ctx, query):
    parts = _briefing_parts(ctx)
    ctx.say(ctx._msg("briefing", name=USER_NAME, **parts))


@command(["gemini on", "turn gemini on", "enable gemini"], "Turn the optional Gemini AI fallback on (key stays on this device)")
def gemini_on(ctx, query):
    ctx.gemini_enabled = True
    if load_gemini_key() is None:
        ctx.say(ctx._msg("gemini_no_key"))
        return
    ctx.say(ctx._msg("gemini_on"))














@command(["sync export", "export sync"], "Save a sync file to move memory + reminders to your laptop (nothing uploaded)")
def sync_export(ctx, query):
    out_path = os.path.join(BASE_DIR, SYNC_DEFAULT_FILE)
    result = export_sync_file(out_path)
    if result:
        ctx.say(ctx._msg("sync_exported", path=result))
    else:
        ctx.say(ctx._msg("sync_failed"))


@command(["sync import", "import sync"], "Import a sync file moved from your laptop (nothing uploaded)")
def sync_import(ctx, query):
    in_path = extract_topic(query, "sync import", "import sync").strip()
    if not in_path:
        in_path = os.path.join(BASE_DIR, SYNC_DEFAULT_FILE)
    counts = import_sync_file(in_path)
    if counts is None:
        ctx.say(ctx._msg("sync_failed"))
        return
    ctx.say(
        ctx._msg(
            "sync_imported",
            path=in_path,
            memory=counts["memory"],
            schedules=counts["schedules"],
        )
    )


# ------------------------------------------------------------- v3.3.0
# Language switch, real hotword, SMS read+reply, expenses, study mode
# + deadlines, Piper voice, web dashboard, voice enrollment.
# Mirrors the laptop skills in peter/skills.py (same commands, same
# file formats) — only the phone parts differ (Termux:API, notifications).











# ------------------------------------------------------------- hotword


@command(["hotword on", "wake word on"], "Turn the Hey Peter wake word on")
def hotword_on(ctx, query):
    detector = None
    getter = getattr(ctx, "hotword_detector", None)
    if callable(getter):
        detector = getter()
    else:
        candidate = HotwordDetector()
        detector = candidate if candidate.available() else None
    if detector is not None:
        ctx.wake_word = True
        ctx.say(ctx._msg("hotword_on"))
    else:
        ctx.say(ctx._msg("hotword_no_model"))




# ------------------------------------------------------------- SMS (phone only)
# SMS bodies are private: they are spoken with say_private (never
# logged) and the "reply <text>" command never reaches history.json
# (see AndroidAssistant.handle).

@command(["read my messages", "read my sms", "mere message", "my sms", "sms padho"], "Read your latest unread SMS (phone only)")
def read_sms(ctx, query):
    ok, out = run_cmd(["termux-sms-inbox"], timeout=15)
    if not ok:
        ctx.say(ctx._msg("sms_read_fail"))
        return
    entry = latest_unread_sms(parse_sms_inbox(out))
    if entry is None:
        ctx.say(ctx._msg("sms_none"))
        return
    sender = entry.get("address") or "unknown"
    ctx._last_sms_number = sender
    ctx._last_sms_sender = sender
    ctx.say(ctx._msg("sms_from", sender=sender))
    body = entry.get("body") or ""
    say_private = getattr(ctx, "say_private", None)
    if callable(say_private):
        say_private(body)
    else:
        ctx.say(body)


@command(["reply "], "Reply to the last SMS you read (PIN + voice checked)")
def reply_sms(ctx, query):
    number = getattr(ctx, "_last_sms_number", "") or ""
    if not number:
        ctx.say(ctx._msg("sms_reply_how"))
        return
    text = extract_topic(query, "reply").strip()
    if not _check_speaker(ctx):
        return
    if not ctx.check_pin():
        return
    if not text:
        text = ctx.ask(ctx._msg("sms_ask_text"))
    if not text:
        return
    ok, error = run_cmd(["termux-sms-send", "-n", number, text], timeout=15)
    if ok:
        ctx.say(ctx._msg("sms_sent"))
    else:
        ctx.say(ctx._msg("sms_send_failed", error=error))


# ------------------------------------------------------------- expenses


@command(["kharcha", "expense", "spent"], "Record or ask about expenses")
def expenses_handler(ctx, query):
    path = EXPENSES_PATH
    if "delete" in query or "hatao" in query or "mitao" in query:
        amount = _first_number(query)
        if amount is None:
            ctx.say(ctx._msg("expense_delete_how"))
            return
        if not _check_speaker(ctx):
            return
        entries = load_json_file(path)
        if not isinstance(entries, list):
            entries = []
        index = None
        for i in range(len(entries) - 1, -1, -1):
            try:
                if float(entries[i].get("amount", 0)) == amount:
                    index = i
                    break
            except (TypeError, ValueError):
                continue
        if index is None:
            ctx.say(ctx._msg("expense_not_found", amount=amount))
            return
        removed = delete_expense(path, index)
        if removed is None:
            ctx.say(ctx._msg("expense_not_found", amount=amount))
        else:
            ctx.say(
                ctx._msg(
                    "expense_deleted",
                    amount=removed.get("amount", amount),
                    note=removed.get("note") or "",
                )
            )
        return
    if "aaj" in query or "today" in query:
        items = expenses_on(path)
        ctx.say(ctx._msg("expense_today", amount=total_expenses(items), count=len(items)))
        return
    if "mahine" in query or "month" in query:
        items = expenses_month(path)
        ctx.say(ctx._msg("expense_month", amount=total_expenses(items), count=len(items)))
        return
    if "summary" in query:
        summary = expense_summary(path)
        by_note = summary.get("by_note") or {}
        if not by_note:
            ctx.say(ctx._msg("expense_empty"))
            return
        parts = ", ".join(
            f"{note}: {amt}"
            for note, amt in sorted(by_note.items(), key=lambda kv: -kv[1])[:5]
        )
        ctx.say(
            ctx._msg(
                "expense_summary",
                amount=summary.get("month"),
                count=summary.get("month_count"),
                breakdown=parts,
            )
        )
        return
    parsed = parse_expense(query)
    if parsed:
        amount, note = parsed
        note = note or ("kharcha" if _lang_of(ctx) in ("hi", "bho") else "expense")
        if add_expense(path, amount, note) is not None:
            ctx.say(ctx._msg("expense_saved", amount=amount, note=note))
        else:
            ctx.say(ctx._msg("expense_how"))
        return
    ctx.say(ctx._msg("expense_how"))


# ------------------------------------------------------------- study mode


def _study_focus_done(ctx) -> None:
    """Focus part ended: voice + notification + vibration."""
    text = ctx._msg("study_focus_done")
    ctx.say(text)
    run_cmd(
        ["termux-notification", "--title", "Peter — study mode", "--content", text],
        timeout=10,
    )
    vibrate(500)


def _study_break_done(ctx) -> None:
    """Break part ended: voice + notification + vibration."""
    text = ctx._msg("study_break_done")
    ctx.say(text)
    run_cmd(
        ["termux-notification", "--title", "Peter — study mode", "--content", text],
        timeout=10,
    )
    vibrate(500)


@command(["study mode", "padhai mode", "focus mode"], "Start a 25-minute Pomodoro focus timer")
def study_mode(ctx, query):
    pomodoro = getattr(ctx, "_pomodoro", None)
    if pomodoro is not None and pomodoro.state in ("focus", "break"):
        ctx.say(ctx._msg("study_already"))
        return
    pomodoro = Pomodoro(
        STUDY_PATH,
        on_focus_done=lambda: _study_focus_done(ctx),
        on_break_done=lambda: _study_break_done(ctx),
    )
    ctx._pomodoro = pomodoro
    pomodoro.start()
    ctx.say(ctx._msg("study_started", minutes=pomodoro.focus_seconds // 60))




@command(["pomodoro", "kitne pomodoro"], "How many focus sessions completed today")
def study_today(ctx, query):
    count = pomodoros_today(STUDY_PATH)
    ctx.say(ctx._msg("study_today", count=count))


# ------------------------------------------------------------- deadlines + exam


@command(["my deadlines", "upcoming deadlines", "deadlines list"], "List upcoming deadlines")
def deadline_list(ctx, query):
    items = upcoming_deadlines(DEADLINES_PATH)
    if not items:
        ctx.say(ctx._msg("deadlines_empty"))
        return
    text = "; ".join(f"{d['subject']} ({d['date']})" for d in items)
    ctx.say(ctx._msg("deadlines_list", items=text))


@command(["assignment", "deadline", "yaad rakhna"], "Remember an assignment deadline")
def deadline_add(ctx, query):
    parsed = parse_deadline(query)
    if not parsed:
        ctx.say(ctx._msg("deadline_how"))
        return
    subject, date = parsed
    if add_deadline(DEADLINES_PATH, subject, date) is None:
        ctx.say(ctx._msg("deadline_how"))
        return
    ctx.say(ctx._msg("deadline_saved", subject=subject, date=date.isoformat()))


@command(["exam countdown", "exam kitne din"], "Days left to the exam")
def exam_countdown_handler(ctx, query):
    result = exam_countdown(DEADLINES_PATH)
    if result is None:
        ctx.say(ctx._msg("exam_none"))
        return
    days = result.get("days_left", 0)
    subject = result.get("subject", "exam")
    date = result.get("date", "")
    if days == 0:
        ctx.say(ctx._msg("exam_countdown_today", subject=subject))
    else:
        ctx.say(ctx._msg("exam_countdown", days=days, subject=subject, date=date))


@command(["exam date", "set exam", "mera exam", "exam on"], "Store the exam date")
def exam_set(ctx, query):
    date = parse_date(query)
    if date is None:
        ctx.say(ctx._msg("deadline_how"))
        return
    if set_exam(DEADLINES_PATH, date) is None:
        ctx.say(ctx._msg("deadline_how"))
        return
    ctx.say(ctx._msg("exam_set", subject="exam", date=date.isoformat()))


# ------------------------------------------------------------- Piper voice


@command(["piper voice", "use piper", "natural voice"], "Switch to the Piper Hindi voice")
def piper_on(ctx, query):
    lang = "hi" if _lang_of(ctx) in ("hi", "bho") else "en"
    speaker = PiperSpeaker(lang=lang)
    if not speaker.available():
        ctx.say(ctx._msg("piper_no_model"))
        return
    ctx.tts_choice = "piper"
    ctx.say(ctx._msg("piper_on"))




# ------------------------------------------------------------- web dashboard




# ------------------------------------------------------------- voice enrollment


@command(["meri awaaz seekho", "learn my voice", "remember my voice"], "Enroll your voice for speaker checks")
def voice_enroll(ctx, query):
    if getattr(ctx, "text_mode", False):
        ctx.say(ctx._msg("voice_enroll_text_mode"))
        return
    recorder = getattr(ctx, "record_voice_samples", None)
    record_one = getattr(ctx, "_record_pcm_16k", None)
    ctx.say(ctx._msg("voice_enroll_start"))
    samples: list[bytes] = []
    if callable(record_one):
        # Prompt per sample so he knows when to speak.
        for n in (1, 2, 3):
            ctx.say(ctx._msg("voice_enroll_say", n=n))
            pcm = record_one(seconds=3)
            if pcm:
                samples.append(pcm)
    elif callable(recorder):
        samples = recorder(3)
    if len(samples) < 3:
        ctx.say(ctx._msg("voice_enroll_failed"))
        return
    vp = Voiceprint()
    if not vp.available():
        ctx.say(ctx._msg("voice_no_model"))
        return
    embedding = vp.enroll(samples)
    if embedding is None:
        ctx.say(ctx._msg("voice_enroll_failed"))
        return
    if save_voiceprint(VOICEPRINT_PATH, embedding):
        ctx.say(ctx._msg("voice_enroll_done"))
    else:
        ctx.say(ctx._msg("voice_enroll_failed"))


# ------------------------------------------------------------- greeting
# Registered last on purpose: "hello" appears inside other commands
# ("whatsapp 9876543210 hello", "copy hello to clipboard"), so specific
# skills must win over the greeting.



# ------------------------------------------------------------- v3.4.0
# Train status, quiz mode, photo OCR, emergency SOS, snooze +
# recurring alarms, habits + diary, proactive nudges, Telegram,
# YouTube stats, Gmail, battery saver and multi-turn conversation.
# Mirrors the laptop skills in peter/skills.py (same commands, same
# file formats) — only the phone parts differ (Termux:API, SMS/GPS,
# notifications, run_cmd).
#
# Keyword-collision notes (checked against the handlers above):
# - "exam prep" is NOT a quiz keyword: the exam-date skill owns
#   "exam " and would win. Quiz uses "quiz" / "sawal poocho".
# - "nudges band karo" -> "nudges stop karo" hits stop(): stop()
#   delegates to _nudges_toggle. "battery saver" hits battery():
#   it delegates to _battery_saver_command. "phir yaad dilana" ->
#   "phir note dilana" hits take_note(): it delegates to _snooze.
#   "roz ... alarm" / "mere alarm dikhao" / "alarm band karo" hit
#   set_alarm(): it delegates.
# - "emergency contact ..." is registered before the bare
#   "emergency" handler below ("emergency" is a substring of it).
# - "habit list" is registered before the bare "habit" add handler.
# - "translate it" / "translate karo" hit the translate handler
#   first ("translate" is its keyword), so translate() delegates to
#   ocr_translate() when a photo was just read.
# - "my email" is an about_user keyword; the Gmail handler uses
#   "unread" / "kitne email" / "mere email" / "email aaye" /
#   "email dikhao" / "inbox", none of which collide with it.


# ------------------------------------------------------------- SOS


@command(["emergency contact"], "Save the emergency contact for SOS")
def sos_set_contact(ctx, query):
    parsed = parse_emergency_contact(query)
    if parsed is None:
        ctx.say(ctx._msg("sos_contact_how"))
        return
    name, number = parsed
    if save_emergency_contact(SOS_PATH, name, number):
        ctx.say(ctx._msg("sos_contact_saved", name=name, number=number))
    else:
        ctx.say(ctx._msg("sos_contact_failed"))


@command(["emergency", "sos", "madad"], "Emergency SOS (sends SMS + live location to your saved contact)")
def sos_emergency(ctx, query):
    contact = load_emergency_contact(SOS_PATH)
    if contact is None:
        ctx.say(ctx._msg("sos_no_contact"))
        return
    # Default: one spoken confirmation, unless he says "abhi bhejo".
    if "abhi" not in query and "now" not in query:
        answer = ctx.ask(ctx._msg("sos_confirm", name=contact["name"]))
        answer = (answer or "").strip().lower()
        if answer not in ("yes", "haan", "ha", "sure", "bhejo", "bhej do"):
            ctx.say(ctx._msg("sos_cancelled"))
            return
    location_text = get_live_location_text()
    if location_text is None:
        ctx.say(ctx._msg("sos_no_location"))
    # The SMS text is never logged and never spoken back — it goes
    # only to termux-sms-send. SOS is NOT PIN-gated (see README).
    text = build_sos_message(USER_NAME, location_text)
    ok, _error = run_cmd(
        ["termux-sms-send", "-n", contact["number"], text], timeout=30
    )
    if ok:
        ctx.say(ctx._msg("sos_sent", name=contact["name"]))
    else:
        ctx.say(ctx._msg("sos_no_sms"))


# ------------------------------------------------------------- habits






@command(["habit list", "meri habit", "my habits"], "List your habits and streaks")
def habits_list(ctx, query):
    names = list_habits(HABITS_PATH)
    if not names:
        ctx.say(ctx._msg("habit_list_empty"))
        return
    streaks = streaks_all(HABITS_PATH)
    items = ", ".join(
        f"{name} ({streaks.get(name, 0)}-day streak)" for name in names
    )
    ctx.say(ctx._msg("habit_list", items=items))


@command(["streak", "meri streak"], "Show habit streaks")
def habits_streaks(ctx, query):
    streaks = streaks_all(HABITS_PATH)
    if not streaks:
        ctx.say(ctx._msg("habit_list_empty"))
        return
    items = ", ".join(f"{name}: {days}" for name, days in streaks.items())
    ctx.say(ctx._msg("habit_streaks", items=items))


@command(["ho gaya", "ho gya"], "Mark a habit done for today")
def habit_done(ctx, query):
    name = _parse_habit_done_name(query)
    if not name:
        name = ctx.ask("Which habit is done?").strip().lower()
    if not name:
        return
    result = mark_done(HABITS_PATH, name)
    if result is None:
        ctx.say(ctx._msg("habit_unknown", name=name))
        return
    ctx.say(ctx._msg("habit_done", name=name, streak=result))


@command(["habit", "aadat"], "Add a habit to track")
def habit_add(ctx, query):
    name = _parse_habit_name(query)
    if not name:
        name = ctx.ask("Which habit should I add?").strip().lower()
    if not name:
        return
    if add_habit(HABITS_PATH, name):
        ctx.say(ctx._msg("habit_added", name=name))
    else:
        ctx.say(ctx._msg("habit_exists", name=name))


# ------------------------------------------------------------- diary


@command(["diary", "din ka summary", "day summary", "aaj ka diary"], "Today's diary / day summary")
def diary_today(ctx, query):
    diary = build_diary()
    parts = []
    if diary["expense_count"]:
        total = diary["expenses_today"]
        total_text = f"{total:g}" if isinstance(total, (int, float)) else str(total)
        parts.append(
            ctx._msg("diary_expenses", total=total_text, count=diary["expense_count"])
        )
    if diary["pomodoros"]:
        parts.append(ctx._msg("diary_study", count=diary["pomodoros"]))
    if diary["habits_done"]:
        parts.append(ctx._msg("diary_habits", items=", ".join(diary["habits_done"])))
    if diary["reminders_fired"]:
        parts.append(ctx._msg("diary_reminders", count=diary["reminders_fired"]))
    if diary["deadlines_soon"]:
        items = ", ".join(
            f"{d.get('subject')} ({d.get('date')})" for d in diary["deadlines_soon"]
        )
        parts.append(ctx._msg("diary_deadlines", items=items))
    if not parts:
        ctx.say(ctx._msg("diary_empty"))
        return
    ctx.say(ctx._msg("diary_summary", parts=" ".join(parts)))


# ------------------------------------------------------------- train


@command(["train", "pnr", "meri train", "my train"], "Train running status / PNR status (needs a provider API key)")
def train_status(ctx, query):
    # Save first: "my train pnr 1234567890" needs no API key.
    pnr_match = PNR_RE.search(query)
    if pnr_match and ("save" in query or "my train" in query or "meri train" in query):
        saved = save_my_train(MY_TRAIN_PATH, pnr=pnr_match.group(1))
        if saved.get("pnr"):
            ctx.say(ctx._msg("train_pnr_saved", pnr=saved["pnr"]))
        else:
            ctx.say(ctx._msg("train_fail"))
        return
    train_match = TRAIN_NO_RE.search(query)
    if train_match and ("save" in query or "my train" in query or "meri train" in query):
        saved = save_my_train(MY_TRAIN_PATH, train_no=train_match.group(1))
        if saved.get("train_no"):
            ctx.say(ctx._msg("train_no_saved", train_no=saved["train_no"]))
        else:
            ctx.say(ctx._msg("train_fail"))
        return
    key = load_train_key()
    if not key:
        ctx.say(ctx._msg("train_no_key"))
        return
    if pnr_match:
        status = fetch_pnr_status(pnr_match.group(1), key)
        if status is None:
            ctx.say(ctx._msg("train_fail"))
            return
        lines = pnr_reply_lines(status)
        ctx.say(
            ctx._msg(
                "train_status",
                pnr=pnr_match.group(1),
                lines=" ".join(lines) if lines else "no details",
            )
        )
        return
    if train_match:
        today = datetime.date.today().strftime("%d-%m-%Y")
        status = fetch_live_status(train_match.group(1), today, key)
        if status is None:
            ctx.say(ctx._msg("train_fail"))
            return
        position = (
            status.get("position")
            or status.get("current_station")
            or "unknown"
        )
        ctx.say(ctx._msg("train_live", lines=position))
        return
    saved = load_my_train(MY_TRAIN_PATH)
    if saved.get("pnr"):
        status = fetch_pnr_status(saved["pnr"], key)
        if status is None:
            ctx.say(ctx._msg("train_fail"))
            return
        lines = pnr_reply_lines(status)
        ctx.say(
            ctx._msg(
                "train_status",
                pnr=saved["pnr"],
                lines=" ".join(lines) if lines else "no details",
            )
        )
        return
    if saved.get("train_no"):
        today = datetime.date.today().strftime("%d-%m-%Y")
        status = fetch_live_status(saved["train_no"], today, key)
        if status is None:
            ctx.say(ctx._msg("train_fail"))
            return
        position = (
            status.get("position")
            or status.get("current_station")
            or "unknown"
        )
        ctx.say(ctx._msg("train_live", lines=position))
        return
    ctx.say(ctx._msg("train_no_pnr"))


# ------------------------------------------------------------- quiz


@command(["quiz", "sawal poocho", "mujhse sawal"], "Quiz mode / exam prep from local question banks")
def quiz_mode(ctx, query):
    if "banao" in query or "make" in query or "create" in query:
        name = query
        for word in ("quiz banao", "quiz", "banao", "make", "create", "karo"):
            name = name.replace(word, " ")
        name = " ".join(name.split()).strip().lower() or "dbms"
        ctx.say(ctx._msg("quiz_make_how", subject=name))
        return
    if "kaun se" in query or "which" in query or "subjects" in query:
        ctx.say(ctx._msg("quiz_subjects", subjects=", ".join(list_subjects(QUIZ_DIR))))
        return
    subject = None
    for name in list_subjects(QUIZ_DIR):
        if name in query:
            subject = name
            break
    if subject is None:
        reply = ctx.ask(ctx._msg("quiz_which_subject")).strip().lower()
        if not reply:
            return
        subject = reply
    bank = load_bank(subject, QUIZ_DIR)
    if not bank:
        ctx.say(
            ctx._msg(
                "quiz_no_bank",
                subject=subject,
                subjects=", ".join(list_subjects(QUIZ_DIR)),
            )
        )
        return
    session = QuizSession(subject, bank)
    ctx._quiz = session
    while not session.finished:
        question = session.current()
        reply = ctx.ask(
            format_question(question, session.index + 1, session.total, _lang_of(ctx))
        )
        reply = (reply or "").strip().lower()
        if reply in ("stop", "quit", "ruk", "band", "exit", "bas"):
            ctx.say(ctx._msg("quiz_stopped", score=session.score))
            return
        correct, answer_text = session.answer(reply)
        if correct:
            ctx.say(ctx._msg("quiz_correct"))
        else:
            ctx.say(ctx._msg("quiz_wrong", answer=answer_text))
    ctx.say(ctx._msg("quiz_done", score=session.score))


# ------------------------------------------------------------- OCR




def _photo_search_folders() -> list[str]:
    home = os.path.expanduser("~")
    return [
        "/sdcard/DCIM/Camera",
        os.path.join(home, "storage", "dcim", "Camera"),
        os.path.join(home, "Pictures"),
        os.path.join(home, "Downloads"),
        os.path.join(BASE_DIR, "screenshots"),
    ]


@command(["read this photo", "is photo me kya", "photo me kya likha", "ocr", "photo padho", "read the photo"], "Read the text in a photo (Tesseract)")
def ocr_photo(ctx, query):
    if not tesseract_available():
        ctx.say(ctx._msg("ocr_no_tesseract"))
        return
    path = _extract_image_path(query)
    if path is None:
        # A file name in the query ("ocr note.jpg")?
        name = query
        for word in ("read this photo", "is photo me kya", "photo me kya likha", "photo padho", "read the photo", "ocr", "photo", "me", "kya", "likha", "hai", "padho", "read", "this"):
            name = name.replace(word, " ")
        name = " ".join(name.split()).strip()
        if name:
            path = find_image_file(name, [BASE_DIR] + _photo_search_folders())
    if path is None:
        path = latest_photo(_photo_search_folders())
    if path is None:
        ctx.say(ctx._msg("ocr_no_photo"))
        return
    result = ocr_image(path)
    if result is None:
        ctx.say(ctx._msg("ocr_failed"))
        return
    text = result.strip()
    if not text:
        ctx.say(ctx._msg("ocr_empty"))
        return
    ctx._last_ocr_text = text
    ctx.say(ctx._msg("ocr_result", text=text))




# ------------------------------------------------------------- snooze


def _snooze(ctx, query):
    """Snooze the reminder/alarm that just fired (v3.4.0)."""
    last = getattr(ctx, "_last_fired", None)
    if not last:
        ctx.say(ctx._msg("snooze_none"))
        return
    seconds = parse_timer(query) or 5 * 60
    label = format_duration(seconds, _lang_of(ctx))
    text = last.get("text") or "reminder"

    def _fire():
        ctx._last_fired = {"kind": "snooze", "text": text}
        toast(f"Reminder: {text}")
        vibrate(300)
        ctx.say(ctx._msg("snooze_fired", text=text))

    timer = threading.Timer(seconds, _fire)
    timer.daemon = True  # never block exiting the program
    timer.start()
    ctx.say(ctx._msg("snooze_set", label=label))


@command(["snooze"], "Snooze the last reminder/alarm (default 5 minutes)")
def snooze(ctx, query):
    _snooze(ctx, query)


# ------------------------------------------------------------- nudges






# ------------------------------------------------------------- Telegram




# ------------------------------------------------------------- YouTube stats


@command(["subscriber", "channel stats"], "YouTube channel stats (needs a YouTube API key)")
def youtube_stats(ctx, query):
    key = load_youtube_key()
    if not key:
        ctx.say(ctx._msg("youtube_no_key"))
        return
    stats = fetch_channel_stats(YOUTUBE_CHANNEL_ID, key)
    if stats is None:
        ctx.say(ctx._msg("youtube_fail"))
        return
    subs = stats.get("subscribers")
    views = stats.get("views")
    videos = stats.get("videos")
    def fmt(value):
        return f"{value:,}" if isinstance(value, int) else "unknown"
    title = stats.get("title") or "smg"
    if subs is None:
        ctx.say(
            ctx._msg(
                "youtube_stats_hidden",
                title=title,
                views=fmt(views),
                videos=fmt(videos),
            )
        )
        return
    ctx.say(
        ctx._msg(
            "youtube_stats",
            title=title,
            subscribers=fmt(subs),
            views=fmt(views),
            videos=fmt(videos),
        )
    )


# ------------------------------------------------------------- Gmail


@command(["unread", "kitne email", "mere email", "email aaye", "email dikhao", "inbox"], "Unread Gmail count (needs app-password setup)")
def gmail_unread(ctx, query):
    creds = load_gmail_creds()
    if creds is None:
        ctx.say(ctx._msg("gmail_no_creds"))
        return
    client = GmailClient(creds["email"], creds["app_password"])
    try:
        count = client.unread_count()
        if count is None:
            ctx.say(ctx._msg("gmail_fail"))
            return
        if count == 0:
            ctx.say(ctx._msg("gmail_none"))
            return
        if "dikhao" in query or "show" in query or "latest" in query:
            latest = client.latest_unread(3) or []
            items = "; ".join(
                f"{m.get('from')} — {m.get('subject')}" for m in latest
            )
            ctx.say(ctx._msg("gmail_latest", count=count, items=items or "none"))
        else:
            ctx.say(ctx._msg("gmail_unread", count=count))
    finally:
        client.close()


# ------------------------------------------------------------- battery saver




# ------------------------------------------------------------- recurring alarms


def _alarm_add_daily(ctx, query):
    """Create a daily recurring alarm (v3.4.0)."""
    parsed = parse_alarm_time(query)
    if not parsed:
        ctx.say(ctx._msg("alarm_how"))
        return
    hour, minute = parsed
    label = query
    for word in ("roz", "every day", "daily", "har roz", "pratidin", "alarm", "set", "baje", "subah", "sham"):
        label = label.replace(word, " ")
    label = " ".join(label.split())
    entry = add_daily_alarm(ALARMS_PATH, hour, minute, label)
    if entry is None:
        ctx.say(ctx._msg("alarm_how"))
        return
    ctx.say(ctx._msg("alarm_daily_set", time=entry["time"]))


def _alarm_list(ctx, query):
    """List daily recurring alarms (v3.4.0)."""
    alarms = list_alarms(ALARMS_PATH)
    if not alarms:
        ctx.say(ctx._msg("alarm_daily_empty"))
        return
    items = ", ".join(
        f"{a.get('time')}" + (f" ({a.get('label')})" if a.get("label") else "")
        for a in alarms
    )
    ctx.say(ctx._msg("alarm_daily_list", items=items))


def _alarm_cancel(ctx, query):
    """Cancel a daily recurring alarm by time (v3.4.0)."""
    parsed = parse_alarm_time(query)
    if not parsed:
        ctx.say(ctx._msg("alarm_how"))
        return
    hour, minute = parsed
    time_label = f"{hour:02d}:{minute:02d}"
    if cancel_alarm(ALARMS_PATH, hour, minute):
        ctx.say(ctx._msg("alarm_daily_cancelled", time=time_label))
    else:
        ctx.say(ctx._msg("alarm_daily_none", time=time_label))

# ------------------------------------------------------------- exit



# Extra commands live in pa_extra (moved verbatim, P6 item 129).
# The three wiki-delegating wrappers stay here: they call wiki().
from pa_extra import (
    CITY_TIMEZONES,
    EXTRA_COMMANDS,
    FACTS,
    Stopwatch,
    _ASCII_MAX,
    _ASCII_MIN,
    _DATE_RE,
    _DEFINITION_PREFIXES,
    _DMY_RE,
    _EXTRA_STOPWATCH,
    _ISO_RE,
    _MAX_PRIME,
    _MONTHS,
    _NUMBER_RE,
    _PASSWORD_SYMBOLS,
    _PERCENT_CHANGE_RE,
    _PERCENT_OF_RE,
    _PRIORITY_COMMANDS,
    _TEMP_NAMES,
    _TEMP_RE,
    _WHAT_PERCENT_RE,
    _find_dates,
    _first_int,
    _fmt,
    _fmt_date,
    _format_city_time,
    _is_definition_question,
    _numbers,
    _parse_bmi,
    _parse_month,
    _say_password,
    _strip_triggers,
    _years_from_query,
    age_cmd,
    age_on,
    ascii_code,
    bmi,
    bmi_category,
    bmi_cmd,
    cbrt,
    char_from_code,
    coin_flip,
    compound_interest,
    convert_temperature,
    count_words,
    cube,
    days_in_month,
    days_in_month_cmd,
    days_until_cmd,
    dice_roll,
    emi,
    emi_cmd,
    even_odd_cmd,
    extra_command,
    extra_command_first,
    find_city,
    find_extras_handler,
    flip_coin,
    generate_password,
    interest_cmd,
    is_even,
    is_leap_year,
    is_palindrome,
    is_prime,
    leap_year_cmd,
    password_generator,
    percent_change,
    percent_of,
    percentage_cmd,
    power_cmd,
    prime_cmd,
    random_choice,
    random_choice_cmd,
    random_fact,
    random_fact_cmd,
    random_number,
    random_number_cmd,
    roll_dice,
    simple_interest,
    sqrt,
    square,
    stopwatch_cmd,
    temperature_cmd,
    time_in_city,
    time_in_city_cmd,
    tip,
    tip_cmd,
    weekday_cmd,
    what_percent,
)








# Register into the skill registry: priority entries first so they win
# over the earlier "stop" / "time" handlers; the rest are appended
# after the core skills. Idempotent: a second import must never
# duplicate handlers in the registry.
if all(e not in COMMANDS for e in _PRIORITY_COMMANDS):
    COMMANDS[0:0] = _PRIORITY_COMMANDS
if all(e not in COMMANDS for e in EXTRA_COMMANDS):
    COMMANDS.extend(EXTRA_COMMANDS)

# 7.1: restore the pristine handler registration order (see
# COMMANDS_ORDER in pa_registry.py). The split registers moved handlers
# as one block before the shim's own handlers; without this, dispatch
# priority changes for queries matching both a moved and an unmoved
# handler (e.g. "find in my notes milk" routed to search_second_brain
# instead of search_my_notes).
reorder_commands(COMMANDS)


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="peter_android",
        description="Peter — a voice-controlled personal assistant for Android (Termux).",
    )
    parser.add_argument(
        "--text",
        action="store_true",
        help="Type commands instead of speaking (no microphone needed).",
    )
    parser.add_argument(
        "--version", action="store_true", help="Print the version and exit."
    )
    parser.add_argument(
        "--seconds",
        type=int,
        default=RECORD_SECONDS,
        help="Seconds of audio for the fixed-length fallback recording "
        "(default: 15). Continuous listening is used first.",
    )
    parser.add_argument(
        "--max-seconds",
        type=int,
        default=MAX_RECORD_SECONDS,
        help="Longest continuous recording per voice command (default: 30).",
    )
    parser.add_argument(
        "--lang",
        choices=["hi", "en", "bho"],
        default=None,
        help="Reply language: Hindi (default), English or Bhojpuri "
        "(Roman script, read by the Hindi voice). Without this, "
        "the \"lang\" key in peter_config.json is used if set.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use on-device Vosk speech recognition (needs a model, see README).",
    )
    parser.add_argument(
        "--gemini",
        action="store_true",
        help="Allow the optional Gemini AI fallback (key stays on this device).",
    )
    parser.add_argument(
        "--llm",
        action="store_true",
        help="Use the on-device LLM brain (default on when a model is "
        "downloaded; see README for the one-time setup).",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Do not use the on-device LLM brain for this run.",
    )
    parser.add_argument(
        "--wake-word",
        action="store_true",
        help="Wait for 'Hey Peter' before listening (off by default; uses "
        "more battery — see README). Uses the real OpenWakeWord model "
        "when one is decoded on the phone, else the simple spotter.",
    )
    parser.add_argument(
        "--tts",
        choices=["auto", "piper"],
        default="auto",
        help="Voice engine: the phone default (auto) or the natural "
        "Hindi Piper voice (needs the one-time voice download, see "
        "README; falls back to the default voice when missing).",
    )
    parser.add_argument(
        "--dashboard",
        action="store_true",
        help="Also start the read-only local web dashboard "
        "(127.0.0.1 only) and print its URL.",
    )
    parser.add_argument(
        "--telegram",
        action="store_true",
        help="Also start Peter on Telegram (needs its own bot token, "
        "see README — NOT the @example_bot token).",
    )
    parser.add_argument(
        "--battery-saver",
        action="store_true",
        help="Battery saver: wake word off, nudges off, short replies.",
    )
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        print(f"Peter Android {__version__}")
        return 0
    setup_logging()
    assistant = AndroidAssistant(
        text_mode=args.text,
        record_seconds=args.seconds,
        max_seconds=args.max_seconds,
        lang=args.lang,
        offline=args.offline,
        gemini_enabled=args.gemini,
        wake_word=args.wake_word,
        tts=args.tts,
        dashboard=args.dashboard,
        telegram=args.telegram,
        battery_saver=args.battery_saver,
    )
    if args.no_llm:
        assistant.llm_enabled = False
    elif args.llm:
        assistant.llm_enabled = True
    assistant.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
