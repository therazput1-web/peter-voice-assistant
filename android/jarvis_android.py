"""JARVIS for Android (Termux) — voice assistant for your phone.

Runs in Termux on Android. Speak a command, JARVIS listens and acts.

Setup (see android/README.md for the full guide):
    1. Install Termux AND Termux:API from F-Droid (not the Play Store).
    2. In Termux:  pkg install python
                    pip install -r android/requirements.txt
    3. Run:  python android/jarvis_android.py
    4. No microphone handy?  python android/jarvis_android.py --text

How voice works here: the script records a few seconds of audio with
``termux-microphone-record`` (Termux:API), recognises it with Google speech
recognition, and answers out loud with ``termux-tts-speak``.

Honest limits (also in android/README.md):
- No power-off: Android does not let any normal app switch the phone off
  without root. JARVIS tells you so instead of pretending.
- No screen lock: there is no reliable non-root way to lock the screen from
  Termux. Use the power button.
- No auto-posting: JARVIS can open Instagram/Facebook/WhatsApp and save a
  post draft for you, but only you can press Post inside those apps.
- Reminders only fire while this script is running.
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from urllib.parse import quote_plus

__version__ = "2.1.0"
__author__ = "Alex Sharma"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
NOTES_PATH = os.path.join(BASE_DIR, "notes.txt")
REMINDERS_PATH = os.path.join(BASE_DIR, "reminders.txt")
DRAFTS_PATH = os.path.join(BASE_DIR, "post-draft.txt")
REC_PATH = os.path.join(BASE_DIR, ".jarvis_rec.wav")
REC_PATH_16K = os.path.join(BASE_DIR, ".jarvis_rec_16k.wav")
LOG_PATH = os.path.join(BASE_DIR, "jarvis_android.log")

USER_NAME = "Alex"
ASSISTANT_NAME = "JARVIS"
LANGUAGE = "en-IN"
RECORD_SECONDS = 8

log = logging.getLogger(__name__)


def setup_logging() -> None:
    handler = RotatingFileHandler(
        LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    console = logging.StreamHandler()
    logging.basicConfig(
        level=logging.INFO,
        handlers=[handler, console],
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


# --------------------------------------------------------------------------
# Pure helpers (covered by tests/test_android.py)
# --------------------------------------------------------------------------

_ARITHMETIC = re.compile(r"^[\d\s\+\-\*\/\(\)\.\%]+$")


def safe_calculate(expression: str) -> float | int:
    """Evaluate simple arithmetic. Raises ValueError for anything else."""
    expr = expression.strip()
    if not expr or not _ARITHMETIC.fullmatch(expr):
        raise ValueError("Only simple arithmetic is supported.")
    return eval(expr, {"__builtins__": {}}, {})  # noqa: S307 - digits/operators only


def extract_topic(query: str, *words: str) -> str:
    """Remove leading command words from a query, e.g. 'play' from 'play X'."""
    topic = query
    for word in words:
        topic = topic.replace(word, "", 1)
    return topic.strip()


NUMBER_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "sixty": 60,
}

_REMINDER_RE = re.compile(
    r"remind me in\s+(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten"
    r"|fifteen|twenty|thirty|sixty)\s*(minute|minutes|min|mins|hour|hours|hr|hrs)"
    r"\s+to\s+(.+)",
    re.IGNORECASE,
)


def parse_reminder(query: str):
    """Parse 'remind me in 5 minutes to call mom' -> (5, 'call mom').

    Returns (minutes, text) or None when the query is not a reminder.
    """
    match = _REMINDER_RE.search(query.lower())
    if not match:
        return None
    raw_number, unit, text = match.group(1), match.group(2), match.group(3).strip()
    minutes = int(raw_number) if raw_number.isdigit() else NUMBER_WORDS[raw_number]
    if unit.startswith("hour") or unit.startswith("hr"):
        minutes *= 60
    return minutes, text


def parse_phone_number(query: str) -> str:
    """Pull the digits out of a query, e.g. 'call 9876543210' -> '9876543210'."""
    digits = re.sub(r"\D", "", query)
    return digits if len(digits) >= 10 else ""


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
# Command registry (same pattern as the laptop version)
# --------------------------------------------------------------------------

COMMANDS: list[dict] = []


def command(keywords, description=""):
    """Register a handler for the given trigger words."""
    def decorator(fn):
        COMMANDS.append(
            {"keywords": tuple(keywords), "description": description, "handler": fn}
        )
        return fn
    return decorator


def find_handler(query: str):
    """Return the first handler whose trigger words appear in the query."""
    for entry in COMMANDS:
        if any(word in query for word in entry["keywords"]):
            return entry["handler"]
    return None


class StopAssistant(Exception):
    """Raised by a handler when JARVIS should exit."""


# --------------------------------------------------------------------------
# The assistant
# --------------------------------------------------------------------------

class AndroidAssistant:
    """Runs JARVIS on the phone. In ``text_mode`` commands are typed."""

    def __init__(self, text_mode: bool = False, record_seconds: int = RECORD_SECONDS):
        self.text_mode = text_mode
        self.record_seconds = record_seconds
        self.voice_mode = not text_mode and on_termux()
        if not text_mode and not on_termux():
            print(
                "Note: Termux:API commands were not found, so I will run in "
                "text mode. Install Termux:API from F-Droid for voice."
            )
            self.text_mode = True

    # -- input / output -------------------------------------------------
    def say(self, text: str) -> None:
        log.info("JARVIS: %s", text)
        print(f"JARVIS: {text}")
        if not self.text_mode and termux_cmd_available("termux-tts-speak"):
            ok, _ = run_cmd(["termux-tts-speak", text], timeout=60)
            if not ok:
                log.warning("termux-tts-speak failed; continuing in text.")

    def listen(self) -> str:
        if self.text_mode:
            return input("You: ").strip().lower()
        return self.listen_voice()

    def ask(self, question: str) -> str:
        self.say(question)
        return self.listen()

    # -- voice ------------------------------------------------------------
    def listen_voice(self) -> str:
        """Record a few seconds with Termux:API and recognise the speech."""
        if not termux_cmd_available("termux-microphone-record"):
            self.say(
                "Voice needs Termux:API. Please install it from F-Droid and "
                "allow the microphone permission."
            )
            return ""
        print(f"Listening... (speak now, recording {self.record_seconds} seconds)")
        ok, error = run_cmd(
            ["termux-microphone-record", "-f", REC_PATH, "-l", str(self.record_seconds)],
            timeout=self.record_seconds + 10,
        )
        if not ok:
            log.warning("Recording failed: %s", error)
            self.say("Sorry, I could not record. Check the microphone permission.")
            return ""
        text = self._recognise(REC_PATH)
        if text:
            print(f"You said: {text}")
        return text

    def _recognise(self, audio_path: str) -> str:
        """Recognise speech in a wav file. Returns lowercase text or ''."""
        try:
            import speech_recognition as sr
        except ImportError:
            self.say(
                "Speech recognition is not installed. Run "
                "pip install -r android/requirements.txt first."
            )
            return ""
        recogniser = sr.Recognizer()
        for path in (audio_path, self._convert_to_16k(audio_path)):
            if not path or not os.path.exists(path):
                continue
            try:
                with sr.AudioFile(path) as source:
                    audio = recogniser.record(source)
                return recogniser.recognize_google(audio, language=LANGUAGE).lower()
            except sr.UnknownValueError:
                return ""
            except sr.RequestError:
                self.say(
                    "Sorry, I could not reach the internet. "
                    "Voice recognition needs internet."
                )
                return ""
            except Exception as exc:  # noqa: BLE001 - unreadable file, try fallback
                log.warning("Could not read %s: %s", path, exc)
                continue
        self.say("Sorry, I could not understand the recording. Please try again.")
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
        hour = datetime.datetime.now().hour
        if 5 <= hour < 12:
            part = "Good morning"
        elif 12 <= hour < 17:
            part = "Good afternoon"
        else:
            part = "Good evening"
        self.say(
            f"{part}, {USER_NAME}. I am {ASSISTANT_NAME}, your phone assistant. "
            "How can I help you?"
        )

    # -- routing ------------------------------------------------------------
    def handle(self, query: str) -> None:
        query = query.strip().lower()
        if not query:
            return
        log.info("Heard: %s", query)
        if "calculate" in query or self._is_arithmetic(query):
            self._calculate(query)
            return
        handler = find_handler(query)
        if handler is None:
            self.say(
                "Sorry, I did not understand that. "
                "Try asking for the time, or say open YouTube."
            )
            return
        try:
            handler(self, query)
        except StopAssistant:
            raise
        except Exception:
            log.exception("Handler failed for query: %s", query)
            self.say("Sorry, something went wrong. Please try again.")

    @staticmethod
    def _is_arithmetic(query: str) -> bool:
        expr = query.replace("calculate", "").replace("what is", "").strip()
        return bool(expr) and bool(_ARITHMETIC.fullmatch(expr))

    def _calculate(self, query: str) -> None:
        expr = extract_topic(query, "calculate", "what is")
        if not expr:
            expr = self.ask("What should I calculate?")
        try:
            self.say(f"The answer is {safe_calculate(expr)}.")
        except ValueError:
            self.say("Sorry, I could not calculate that.")

    # -- main loop ------------------------------------------------------------
    def run(self) -> None:
        print(f"{ASSISTANT_NAME} starting on Android... (say 'stop' to exit)")
        self.greet()
        while True:
            try:
                query = self.listen()
            except (KeyboardInterrupt, EOFError):
                self.say(f"Goodbye, {USER_NAME}.")
                break
            if not query:
                continue
            try:
                self.handle(query)
            except StopAssistant:
                break
            except (KeyboardInterrupt, EOFError):
                self.say(f"Goodbye, {USER_NAME}.")
                break


# --------------------------------------------------------------------------
# Skills
# --------------------------------------------------------------------------

# ------------------------------------------------------------- small talk

@command(["your name", "who are you"], "Introduce JARVIS")
def introduce(ctx, query):
    ctx.say(
        f"I am {ASSISTANT_NAME}, your personal voice assistant on this phone. "
        f"I was built for {USER_NAME}."
    )


@command(["thank you", "thanks"], "Say you are welcome")
def thanks(ctx, query):
    ctx.say("You are welcome, sir.")


@command(["hello", "hi jarvis"], "Greet JARVIS")
def hello(ctx, query):
    ctx.say(f"Hello, {USER_NAME}. How can I help you?")


# ------------------------------------------------------------- time & date

@command(["time"], "Tell the current time")
def tell_time(ctx, query):
    ctx.say(f"It is {datetime.datetime.now().strftime('%I:%M %p')}.")


@command(["date", "day is it"], "Tell today's date")
def tell_date(ctx, query):
    ctx.say(f"Today is {datetime.datetime.now().strftime('%A, %d %B %Y')}.")


# ------------------------------------------------------------- reminders

@command(["remind me"], "Set a reminder (works while JARVIS is running)")
def remind(ctx, query):
    parsed = parse_reminder(query)
    if not parsed:
        ctx.say(
            "Say it like this: remind me in 5 minutes to call mom. "
            "How long, and what should I remind you about?"
        )
        return
    minutes, text = parsed
    fire_at = datetime.datetime.now() + datetime.timedelta(minutes=minutes)
    with open(REMINDERS_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{fire_at.strftime('%Y-%m-%d %H:%M')}] {text}\n")
    thread = threading.Thread(
        target=_fire_reminder, args=(ctx, minutes * 60, text), daemon=True
    )
    thread.start()
    ctx.say(
        f"Okay, I will remind you in {minutes} minutes to {text}. "
        "Keep JARVIS running — reminders only work while I am open."
    )


def _fire_reminder(ctx, delay_seconds: int, text: str) -> None:
    time.sleep(delay_seconds)
    toast(f"Reminder: {text}")
    vibrate(300)
    ctx.say(f"Reminder: {text}")


# ------------------------------------------------------------- web

SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "whatsapp": "https://web.whatsapp.com",
    "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "linkedin": "https://www.linkedin.com",
    "github": "https://github.com",
    "chatgpt": "https://chat.openai.com",
    "gemini": "https://gemini.google.com",
    "maps": "https://maps.google.com",
    "play store": "https://play.google.com",
}

# Apps opened with a real Android intent (no root needed).
APP_INTENTS = {
    "camera": ["am", "start", "-a", "android.media.action.STILL_IMAGE_CAMERA"],
    "settings": ["am", "start", "-a", "android.settings.SETTINGS"],
}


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
                ctx.say(f"Opening {name}.")
            else:
                ctx.say(f"Sorry, I could not open {name}: {error}")
            return
    ctx.say("Sorry, I do not know how to open that yet.")


def _open_url(ctx, url: str, name: str) -> None:
    ok, error = run_cmd(["termux-open-url", url], timeout=10)
    if ok:
        ctx.say(f"Opening {name}.")
    else:
        ctx.say(
            f"Sorry, I could not open {name}. "
            "Termux:API may not be installed — it comes from F-Droid."
        )
        log.warning("termux-open-url failed: %s", error)


@command(["search"], "Google search")
def search_web(ctx, query):
    topic = extract_topic(query, "search", "for")
    if not topic:
        topic = ctx.ask("What should I search for?")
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
        song = ctx.ask("What should I play?")
    if song:
        _open_url(
            ctx,
            f"https://www.youtube.com/results?search_query={quote_plus(song)}",
            "YouTube",
        )


@command(["wikipedia", "who is", "what is"], "Look something up on Wikipedia")
def wiki(ctx, query):
    topic = extract_topic(query, "wikipedia", "who is", "what is")
    if not topic:
        topic = ctx.ask("What should I look up on Wikipedia?")
    if not topic:
        return
    try:
        import wikipedia

        ctx.say(wikipedia.summary(topic, sentences=2))
    except ImportError:
        ctx.say("The Wikipedia feature is not installed.")
    except Exception:
        ctx.say(f"Sorry, I could not find anything about {topic} on Wikipedia.")


@command(["weather"], "Current weather for a city (no API key needed)")
def weather(ctx, query):
    city = extract_topic(query, "weather in", "weather", "of") or "Example City"
    try:
        import requests

        resp = requests.get(
            f"https://wttr.in/{quote_plus(city)}?format=%C+%t", timeout=10
        )
        if resp.ok and resp.text.strip():
            ctx.say(f"In {city}, the weather is {resp.text.strip()}.")
        else:
            ctx.say(f"Sorry, I could not get the weather for {city}.")
    except Exception:
        ctx.say("Sorry, I could not reach the weather service.")


# ------------------------------------------------------------- fun & notes

@command(["joke"], "Tell a joke")
def joke(ctx, query):
    try:
        import pyjokes

        ctx.say(pyjokes.get_joke())
    except ImportError:
        ctx.say("The jokes feature is not installed.")


@command(["take a note", "note"], "Save a note with date and time")
def take_note(ctx, query):
    text = extract_topic(query, "take a note", "note")
    if not text:
        text = ctx.ask("What should I write down?")
    if not text:
        return
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(NOTES_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {text}\n")
    vibrate(100)
    ctx.say("Note saved.")


# ------------------------------------------------------------- phone

@command(["call"], "Call a number (opens the dialler, you press Call)")
def call_number(ctx, query):
    number = parse_phone_number(query)
    if not number:
        number = parse_phone_number(ctx.ask("What number should I call?"))
    if not number:
        ctx.say("Sorry, I did not get a valid number.")
        return
    ok, error = run_cmd(
        ["am", "start", "-a", "android.intent.action.DIAL", "-d", f"tel:{number}"],
        timeout=10,
    )
    if ok:
        ctx.say(f"Opening the dialler for {number}. Press Call when ready.")
    else:
        ctx.say(f"Sorry, I could not open the dialler: {error}")


@command(["send sms", "send a sms", "text"], "Text someone (opens Messages, you press Send)")
def send_sms(ctx, query):
    number = parse_phone_number(query)
    if not number:
        number = parse_phone_number(ctx.ask("What number should I text?"))
    if not number:
        ctx.say("Sorry, I did not get a valid number.")
        return
    message = extract_topic(query, "send sms", "send a sms", "text", number)
    if not message:
        message = ctx.ask("What should the message say?")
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
        ctx.say(f"Message ready for {number}. Press Send in the Messages app.")
    else:
        ctx.say(f"Sorry, I could not open Messages: {error}")


@command(["flashlight", "torch"], "Turn the flashlight on or off")
def flashlight(ctx, query):
    if "off" in query:
        action = "off"
    elif "on" in query:
        action = "on"
    else:
        action = ctx.ask("Should the flashlight be on or off?").lower().strip()
        if action not in ("on", "off"):
            ctx.say("Okay, leaving the flashlight as it is.")
            return
    ok, error = run_cmd(["termux-torch", action], timeout=10)
    if ok:
        ctx.say(f"Flashlight {action}.")
    else:
        ctx.say(
            "Sorry, the flashlight did not work. Termux:API may not be "
            f"installed or allowed: {error}"
        )


@command(["volume"], "Change the media volume (up / down / mute)")
def volume(ctx, query):
    ok, out = run_cmd(["termux-volume"], timeout=10)
    if not ok:
        ctx.say(
            "Sorry, I could not read the volume. Termux:API may not be "
            "installed or allowed."
        )
        return
    try:
        volumes = json.loads(out)
        music = volumes.get("music", {})
        current = int(music.get("volume", 7))
        maximum = int(music.get("max_volume", 15))
    except (ValueError, TypeError, AttributeError):
        ctx.say("Sorry, I could not understand the volume levels.")
        return
    if "mute" in query:
        new_level = 0
    elif "up" in query:
        new_level = min(maximum, current + 3)
    elif "down" in query:
        new_level = max(0, current - 3)
    else:
        ctx.say("Say volume up, volume down, or mute.")
        return
    ok, error = run_cmd(["termux-volume", "music", str(new_level)], timeout=10)
    if ok:
        ctx.say(f"Volume set to {new_level} out of {maximum}.")
    else:
        ctx.say(f"Sorry, I could not set the volume: {error}")


@command(["battery"], "Battery level and charging status")
def battery(ctx, query):
    ok, out = run_cmd(["termux-battery-status"], timeout=10)
    if not ok:
        ctx.say(
            "Sorry, I could not read the battery. Termux:API may not be "
            "installed or allowed."
        )
        return
    try:
        data = json.loads(out)
    except ValueError:
        ctx.say("Sorry, I could not understand the battery information.")
        return
    percent = data.get("percentage")
    status = str(data.get("status", "")).lower()
    plugged = str(data.get("plugged", ""))
    if percent is None:
        ctx.say("Sorry, I could not read the battery level.")
        return
    message = f"Battery is at {percent} percent"
    if status == "charging":
        message += " and charging"
    elif plugged and plugged.upper() != "UNPLUGGED":
        message += " and plugged in"
    ctx.say(message + ".")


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
    ctx.say(f"System status: {battery_part}, free storage {free_gb:.1f} GB.")


@command(["my ip", "ip address"], "Speak the public IP address")
def public_ip(ctx, query):
    try:
        import requests

        ip = requests.get("https://api.ipify.org", timeout=5).text.strip()
        ctx.say(f"Your public IP address is {ip}.")
    except Exception:
        ctx.say("Sorry, I could not find your IP address.")


# ------------------------------------------------------------- social media

@command(["draft a post", "write a post", "post on"], "Draft a social media post (you press Post)")
def draft_post(ctx, query):
    topic = extract_topic(query, "draft a post", "write a post", "post on")
    if not topic:
        topic = ctx.ask("What is the post about?")
    if not topic:
        return
    app = ctx.ask(
        "Which app — Instagram, Facebook or WhatsApp?"
    ).lower().strip()
    app = app if app in ("instagram", "facebook", "whatsapp") else "instagram"
    caption = topic.strip().capitalize()
    hashtags = " ".join("#" + word for word in topic.split() if word.isalpha())
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(DRAFTS_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] ({app}) {caption}\n{hashtags}\n\n")
    _open_url(ctx, SITES[app], app)
    ctx.say(
        f"Draft saved for {app}. I opened {app} — copy the draft from "
        "post-draft.txt and post it yourself. I cannot press Post for you."
    )


# ------------------------------------------------------------- honest limits

@command(["lock", "lock screen"], "Explain why screen lock is not available")
def lock_explainer(ctx, query):
    ctx.say(
        "I cannot lock the screen from Termux — Android only allows the "
        "power button or a device-admin app to do that. Please press the "
        "power button."
    )


@command(
    ["power off", "switch off", "shutdown", "shut down"],
    "Explain why power-off is not available",
)
def power_off_explainer(ctx, query):
    ctx.say(
        "I cannot switch the phone off — Android does not let any normal "
        "app do that without root. Please hold the power button."
    )


# ------------------------------------------------------------- exit

@command(["stop", "bye", "good night", "goodnight", "exit", "quit"], "Exit JARVIS")
def stop(ctx, query):
    ctx.say(f"Goodbye, {USER_NAME}. Have a great day.")
    raise StopAssistant()


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jarvis_android",
        description="JARVIS — a voice-controlled personal assistant for Android (Termux).",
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
        help="Seconds of audio to record per voice command (default: 8).",
    )
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        print(f"JARVIS Android {__version__}")
        return 0
    setup_logging()
    assistant = AndroidAssistant(
        text_mode=args.text, record_seconds=args.seconds
    )
    assistant.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
