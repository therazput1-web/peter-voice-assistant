"""Moved verbatim from android/peter_android.py (Phase 7.1).

Module-level constants/tables, extracted by AST source
segment. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations

import os
import sys



BASE_DIR = os.path.dirname(os.path.abspath(__file__))


NOTES_PATH = os.path.join(BASE_DIR, "notes.txt")


REMINDERS_PATH = os.path.join(BASE_DIR, "reminders.txt")


DRAFTS_PATH = os.path.join(BASE_DIR, "post-draft.txt")


REC_PATH = os.path.join(BASE_DIR, ".peter_rec.wav")


REC_PATH_16K = os.path.join(BASE_DIR, ".peter_rec_16k.wav")


LOG_PATH = os.path.join(BASE_DIR, "peter_android.log")


PROFILE_DIR = os.environ.get(
    "PETER_PROFILE_DIR",
    os.path.join(os.path.expanduser("~"), ".peter", "profile"),
)


REPO_ROOT = os.path.normpath(os.path.join(BASE_DIR, ".."))


PIN_CONFIG_PATH = os.path.join(BASE_DIR, "peter_config.json")


PAYEES_PATH = os.path.join(BASE_DIR, "payees.json")


EXPENSES_PATH = os.path.join(BASE_DIR, "expenses.json")


DEADLINES_PATH = os.path.join(BASE_DIR, "deadlines.json")


CONTACTS_PATH = os.path.join(BASE_DIR, "contacts.json")


STUDY_PATH = os.path.join(BASE_DIR, "study.json")


VOICEPRINT_PATH = os.path.join(BASE_DIR, "voiceprint.json")


PETER_HOME = os.path.join(os.path.expanduser("~"), ".peter")


HOTWORD_MODEL_NAMES = ("hey-peter.onnx", "hey_peter.onnx")


PIPER_VOICE_DIR = os.path.join(PETER_HOME, "piper")


VOICEPRINT_MODEL_NAMES = ("voxceleb_resnet34_LM.onnx", "wespeaker_resnet34_LM.onnx")


USER_NAME = "the user"


ASSISTANT_NAME = "Peter"


LANGUAGE = "en-IN"


RECORD_SECONDS = 15


MAX_RECORD_SECONDS = 30


SPEECH_WAIT_SECONDS = 5.0


SILENCE_AFTER_SPEECH_SECONDS = 1.5


SPEECH_RMS_THRESHOLD = 500


TTS_TIMEOUT = 10


MEMORY_PATH = os.path.join(BASE_DIR, "memory.json")


HISTORY_PATH = os.path.join(BASE_DIR, "history.json")


SCHEDULES_PATH = os.path.join(BASE_DIR, "schedules.json")


TIMETABLE_PATH = os.path.normpath(os.path.join(BASE_DIR, "..", "timetable.json"))


GEMINI_KEY_FILE = os.path.normpath(os.path.join(BASE_DIR, "..", "gemini_key.txt"))


SYNC_DEFAULT_FILE = "peter-sync.json"


SYNC_APP = "peter-sync"


SYNC_VERSION = 1


HABITS_PATH = os.path.join(BASE_DIR, "habits.json")


ALARMS_PATH = os.path.join(BASE_DIR, "alarms.json")


SOS_PATH = os.path.join(BASE_DIR, "emergency_contact.json")


MY_TRAIN_PATH = os.path.join(BASE_DIR, "my_train.json")


TRAIN_KEY_FILE = os.path.join(BASE_DIR, "train_key.txt")


TELEGRAM_TOKEN_FILE = os.path.join(BASE_DIR, "telegram_token.txt")


YOUTUBE_KEY_FILE = os.path.join(BASE_DIR, "youtube_key.txt")


GMAIL_CREDS_FILE = os.path.join(BASE_DIR, "gmail_creds.json")


QUIZ_DIR = os.path.normpath(os.path.join(BASE_DIR, "..", "quiz"))


YOUTUBE_CHANNEL_ID = "UCWWW-lz2J7V23wwxS_EiXsg"


TRAIN_PNR_URL = "https://api.railwayapi.com/v2/pnr-status/pnr/{pnr}/apikey/{key}/"


TRAIN_LIVE_URL = "https://api.railwayapi.com/v2/live/train/{train}/date/{date}/apikey/{key}/"


IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")


TELEGRAM_API_BASE = "https://api.telegram.org/bot{token}/{method}"


GMAIL_IMAP_HOST = "imap.gmail.com"


GMAIL_IMAP_PORT = 993


MAX_TURNS = 6


VOSK_MODEL_DIR_NAMES = (
    "vosk-model-small-hi-0.22",
    "vosk-model-small-en-us-0.15",
)


#: Phrase-tier bar for the did-you-mean suggester (query-first
#: ratio). PETER 6.0 Phase 2, F1: 0.60 scored phrase-first and fired
#: on legitimate commands; 0.70 query-first keeps real typos
#: ("set a timr" -> "set a timer", 0.727) while excluding longer
#: sentences. Mirrors :mod:`peter.suggest` (MIN_RATIO).
SUGGEST_MIN_RATIO = 0.70


#: Word-tier bar for near-misses only; exact matches are skipped
#: outright by the suggester. 0.88 admits only a one-letter
#: insertion/deletion in a 4+ letter word and excludes 3-letter
#: collisions ("car" -> "char", "pay" -> "play", all 0.857).
#: Mirrors :mod:`peter.suggest` (MIN_WORD_RATIO).
SUGGEST_MIN_WORD_RATIO = 0.88


SUGGEST_MAX_WORD_LEN_DIFF = 1


CONTACT_MIN_RATIO = 0.55


HOTWORD_MODEL_FRAMES = 16


HOTWORD_MODEL_FEATURES = 96


HOTWORD_DEFAULT_THRESHOLD = 0.7


VOICEPRINT_EMBEDDING_DIM = 256


VOICEPRINT_VERIFY_THRESHOLD = 0.70


VOICEPRINT_ENROLL_SAMPLES = 3


DASHBOARD_PORT = 8765


MAX_COMMAND_LENGTH = 1000


MAX_COMMAND_BODY = 64 * 1024


DEFAULT_TOKEN_PATH = os.path.join(
    os.path.expanduser("~"), ".peter", "dashboard_token"
)


TOKEN_HEADER = "X-Peter-Token"


RATE_LIMIT_PER_SECOND = 10


RATE_LIMIT_WINDOW_S = 1.0


__version__ = "3.8.1"


__author__ = "the user Kumar"


def default_city() -> str:
    """Default city for weather, from the laptop config plumbing.

    Single source of truth is ``peter.config``: the profile
    ``config.json`` value, with ``PETER_DEFAULT_CITY`` applied as an
    env override by :meth:`peter.config.Config.load` itself — so the
    env var keeps working exactly as before, through config's own
    mapping, and there are no two competing sources.

    The load deliberately passes no ``project_root``: with one, a
    phone without a real config file would resolve the shipped
    ``config.example.json`` placeholder (``"Your City"``) and start
    fetching weather for a nonsense city. With no project root only
    the user's profile config is read, and an unconfigured phone
    gets "" (the briefing skips weather; the weather command falls
    back to its neutral "Delhi").

    The Android app stays standalone: when ``peter`` is not
    importable (no repo root on ``sys.path``) the env var is
    honoured directly, exactly as before. Any config problem
    (missing/corrupt/invalid file) falls back the same way instead
    of breaking the command.
    """
    try:
        if REPO_ROOT not in sys.path:
            sys.path.insert(0, REPO_ROOT)
        from peter.config import Config

        return Config.load().default_city.strip()
    except Exception:
        # Config unreadable or peter/ unavailable: the env var alone
        # decides, exactly as the pre-wiring code did.
        return os.environ.get("PETER_DEFAULT_CITY", "").strip()
