"""Moved verbatim from android/peter_android.py (Phase 7.1).

Extracted with extract.py (AST source segments); behaviour
unchanged. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations

from pa_config import SILENCE_AFTER_SPEECH_SECONDS, SPEECH_WAIT_SECONDS, USER_NAME, default_city
from pa_data import ACTIVE_TIMERS, BHOJPURI_QUOTES, HINDI_JOKES, HINDI_QUOTES, LANG_CODES, QUOTES
from pa_registry import COMMANDS, StopAssistant, command
from pa_extra import _first_int, _is_definition_question, _lang_of, _strip_triggers, ascii_code, char_from_code, convert_units, count_words, extra_command_first, format_date_bhojpuri, format_date_hindi, format_duration, format_time_bhojpuri, format_time_hindi, is_palindrome
from pa_core.security import URL_RE, check_link, password_strength
from pa_core.apk_scan import default_downloads_folder, scan_apk_file, scan_apks_in_folder
from pa_core.core import extract_topic
from pa_core.knowledge import short_bio
from pa_core.local_stores import load_json_file, save_json_file
from pa_utils import _clean_brain_topic, _phone_llm, _phone_repo_root, _set_language, check_answer, msg
from pa_parsers import _timer_fired, format_currency, format_help, normalize_habit_name, ocr_translate, parse_currency_command, parse_dictionary_response, parse_mymemory_response, parse_news_rss, parse_timer, parse_translate_command, parse_unit_command
from pa_notify import _nudges_toggle
from pa_memory import _phone_brain
import datetime
import http.client
import json
import os
import random
import re
import sys
import threading
import urllib.request
from urllib.parse import quote_plus



def decide_listening_stop(
    elapsed: float,
    speech_started: bool,
    silence_for: float,
    max_seconds: float,
    wait_for_speech: float = SPEECH_WAIT_SECONDS,
    silence_after: float = SILENCE_AFTER_SPEECH_SECONDS,
) -> bool:
    """True when a continuous recording should stop.

    Stops at the time cap, after ``wait_for_speech`` seconds with no speech
    at all, or after ``silence_after`` seconds of silence once speech was
    heard.
    """
    if elapsed >= max_seconds:
        return True
    if not speech_started:
        return elapsed >= wait_for_speech
    return silence_for >= silence_after


def random_quote(lang: str = "en") -> str:
    """A motivational quote in the reply language."""
    if lang == "hi":
        return random.choice(HINDI_QUOTES)
    if lang == "bho":
        return random.choice(BHOJPURI_QUOTES)
    return random.choice(QUOTES)


def greeting_for_hour(hour: int, lang: str = "en") -> str:
    """Good morning / afternoon / evening / night for a 0-23 hour."""
    if lang == "bho":
        if 5 <= hour < 12:
            return "Suprabhat"
        if 12 <= hour < 17:
            return "Namaste"
        if 17 <= hour < 21:
            return "Shubh sandhya"
        return "Shubh ratri"
    if lang == "hi":
        if 5 <= hour < 12:
            return "शुभ प्रभात"
        if 12 <= hour < 17:
            return "शुभ दोपहर"
        if 17 <= hour < 21:
            return "शुभ संध्या"
        return "शुभ रात्रि"
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    if 17 <= hour < 21:
        return "Good evening"
    return "Good night"


def append_history(path: str, command: str, limit: int = 200) -> None:
    """Append one command (with time) to the local history file."""
    history = load_json_file(path)
    if not isinstance(history, list):
        history = []
    history.append(
        {
            "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "command": command,
        }
    )
    save_json_file(path, history[-limit:])


def read_history(path: str, limit: int = 10) -> list[dict]:
    """Last ``limit`` history entries (oldest first)."""
    history = load_json_file(path)
    if not isinstance(history, list):
        return []
    return history[-limit:]


def due_schedules(schedules: list, now) -> list[dict]:
    """Schedules due at ``now`` (a datetime) that have not fired today."""
    today = now.strftime("%Y-%m-%d")
    current = now.strftime("%H:%M")
    return [
        entry
        for entry in schedules
        if entry.get("time") == current and entry.get("last_fired") != today
    ]


def build_directions_url(place: str) -> str:
    """Google Maps directions link for a place. Opens in the browser/app."""
    return f"https://www.google.com/maps/dir/?api=1&destination={quote_plus(place)}"


def search_notes(path: str, word: str) -> list[str]:
    """Lines in notes.txt containing ``word`` (case-insensitive)."""
    needle = word.strip().lower()
    if not needle:
        return []
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    return [line for line in lines if needle in line.lower()]


def _note(ctx, topic: str | None = None, city: str | None = None) -> None:
    """Record the topic/city in the session context (v3.4.0 multi-turn).

    A handler context without a context (e.g. FakeCtx in tests) is
    fine — a missing context must never break a skill.
    """
    context = getattr(ctx, "context", None)
    if context is None:
        return
    if topic:
        context.note_topic(topic)
    if city:
        context.note_city(city)


class QuizSession:
    """One quiz run: asks questions in order, tracks the score."""

    def __init__(self, subject: str, questions: list[dict]):
        self.subject = subject
        self.questions = list(questions)
        self.index = 0
        self.score = 0
        self.answered = 0

    @property
    def total(self) -> int:
        return len(self.questions)

    @property
    def finished(self) -> bool:
        return self.index >= len(self.questions)

    def current(self) -> dict | None:
        """The question being asked, or None when finished."""
        if self.finished:
            return None
        return self.questions[self.index]

    def answer(self, given: str) -> tuple[bool, str]:
        """Check ``given`` for the current question.

        Returns (correct, correct_option_text) and advances.
        """
        question = self.current()
        if question is None:
            return False, ""
        correct = check_answer(question, given)
        self.answered += 1
        if correct:
            self.score += 1
        self.index += 1
        return correct, question["options"][question["answer"]]

    def score_line(self) -> str:
        """E.g. "7 out of 10"."""
        return f"{self.score} out of {self.answered}"


def _load_habits(path: str) -> dict:
    data = load_json_file(path)
    if not isinstance(data, dict):
        return {"habits": {}}
    habits = data.get("habits")
    if not isinstance(habits, dict):
        data["habits"] = {}
    return data


def list_habits(path: str) -> list[str]:
    """Habit names, in the order they were added."""
    return list(_load_habits(path).get("habits", {}).keys())


def add_habit(path: str, name: str) -> bool:
    """Add a habit. False when the name is empty or already exists."""
    name = normalize_habit_name(name)
    if not name:
        return False
    data = _load_habits(path)
    if name in data["habits"]:
        return False
    data["habits"][name] = {"done": []}
    return save_json_file(path, data)


def mark_done(path: str, name: str, day: datetime.date | None = None) -> int | None:
    """Mark a habit done for ``day`` (today by default).

    Returns the new streak, or None when the habit does not exist.
    """
    day = day or datetime.date.today()
    data = _load_habits(path)
    name = normalize_habit_name(name)
    habit = data["habits"].get(name)
    if habit is None:
        return None
    done = habit.get("done")
    if not isinstance(done, list):
        done = []
        habit["done"] = done
    key = day.isoformat()
    if key not in done:
        done.append(key)
        done.sort()
    save_json_file(path, data)
    return streak(path, name, day)


def streak(path: str, name: str, today: datetime.date | None = None) -> int:
    """Consecutive days ending today (or yesterday when today is missed).

    A habit done yesterday but not yet today still counts its streak.
    """
    today = today or datetime.date.today()
    data = _load_habits(path)
    habit = data["habits"].get(normalize_habit_name(name))
    if habit is None:
        return 0
    done = set(habit.get("done") or [])
    count = 0
    day = today
    if day.isoformat() not in done:
        day = day - datetime.timedelta(days=1)
    while day.isoformat() in done:
        count += 1
        day = day - datetime.timedelta(days=1)
    return count


def done_on(path: str, day: datetime.date | None = None) -> list[str]:
    """Habits done on ``day`` (today by default)."""
    day = day or datetime.date.today()
    key = day.isoformat()
    data = _load_habits(path)
    return [
        name
        for name, habit in data["habits"].items()
        if isinstance(habit, dict) and key in (habit.get("done") or [])
    ]


def streaks_all(path: str, today: datetime.date | None = None) -> dict[str, int]:
    """Current streak of every habit."""
    today = today or datetime.date.today()
    return {name: streak(path, name, today) for name in list_habits(path)}


@command(["your name", "who are you", "about yourself"], "Introduce Peter")
def introduce(ctx, query):
    bio = short_bio(ctx.knowledge)
    text = ctx._msg("introduce", name=USER_NAME)
    if bio:
        text += f" {bio}"
    ctx.say(text)


@command(["thank you", "thanks"], "Say you are welcome")
def thanks(ctx, query):
    ctx.say(ctx._msg("thanks"))


@command(["set a timer", "set timer", "timer for", "timer"], "Set a timer (spoken alert when it fires)")
def set_timer(ctx, query):
    seconds = parse_timer(query)
    if not seconds:
        ctx.say(ctx._msg("timer_how_long"))
        return
    label = format_duration(seconds, _lang_of(ctx))
    timer = threading.Timer(seconds, _timer_fired, args=(ctx, label))
    timer.daemon = True  # never block exiting the program
    timer.start()
    ACTIVE_TIMERS.append({"label": label, "seconds": seconds})
    ctx.say(ctx._msg("timer_set", label=label))


@command(["news", "headlines"], "Latest news headlines (Google News RSS, no key)")
def news(ctx, query):
    try:
        req = urllib.request.Request(
            "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            titles = parse_news_rss(resp.read().decode("utf-8", "replace"))
    except (OSError, ValueError, http.client.HTTPException):
        ctx.say(ctx._msg("news_fail"))
        return
    if not titles:
        ctx.say(ctx._msg("news_empty"))
        return
    _note(ctx, topic="news")
    ctx.say(ctx._msg("news_headlines", titles=" ".join(titles)))


@command(["convert"], "Convert units or currency (e.g. convert 5 km to miles, convert 100 usd to inr)")
def convert(ctx, query):
    parsed = parse_unit_command(query)
    if parsed is not None:
        value, src, dst = parsed
        result = convert_units(value, src, dst)
        if result is None:
            ctx.say(ctx._msg("convert_cannot", src=src, dst=dst))
            return
        ctx.say(ctx._msg("convert_result", value=f"{value:g}", src=src, result=f"{result:,.2f}", dst=dst))
        return
    currency = parse_currency_command(query)
    if currency is None:
        ctx.say(ctx._msg("convert_how"))
        return
    amount, src, dst = currency
    try:
        with urllib.request.urlopen(
            f"https://open.er-api.com/v6/latest/{src}", timeout=10
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = format_currency(amount, src, dst, data.get("rates", {}), _lang_of(ctx))
    except (OSError, ValueError, AttributeError, KeyError, TypeError, http.client.HTTPException):
        ctx.say(ctx._msg("convert_unreachable"))
        return
    if text is None:
        ctx.say(ctx._msg("convert_no_rate", dst=dst))
        return
    ctx.say(text)


@command(["meaning of", "define", "dictionary"], "Meaning of a word (dictionaryapi.dev, no key)")
def dictionary(ctx, query):
    words = extract_topic(query, "meaning of", "define", "dictionary").strip().split()
    word = words[0] if words else ""
    if not word:
        asked = ctx.ask("Which word should I look up?").strip().split()
        word = asked[0] if asked else ""
    if not word:
        return
    try:
        with urllib.request.urlopen(
            f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote_plus(word)}",
            timeout=10,
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        definition = parse_dictionary_response(data)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        ctx.say(ctx._msg("dictionary_fail", word=word))
        return
    if not definition:
        ctx.say(ctx._msg("dictionary_none", word=word))
        return
    ctx.say(ctx._msg("dictionary_result", word=word, definition=definition))


@command(["motivate me", "quote", "inspire", "motivation"], "A motivational quote")
def quote(ctx, query):
    ctx.say(random_quote(_lang_of(ctx)))


@command(["what can you do", "help", "show commands", "list commands"], "List everything Peter can do")
def help_command(ctx, query):
    ctx.say(format_help([(entry["keywords"], entry["description"]) for entry in COMMANDS], _lang_of(ctx)))


@command(["rebuild my notes", "reindex my notes", "rebuild notes", "reindex notes"],
         "Rebuild the second-brain index after adding files")
def rebuild_second_brain(ctx, query):
    brain = _phone_brain(ctx)
    if brain is None:
        folder = os.path.join(os.path.expanduser("~"), "peter-files")
        ctx.say(ctx._msg("brain_no_files", folder=folder))
        return
    stats = brain.rebuild()
    if not stats.get("chunks"):
        try:
            root = _phone_repo_root()
            if root not in sys.path:
                sys.path.insert(0, root)
            from peter.secondbrain import DEFAULT_FILES_DIR

            folder = DEFAULT_FILES_DIR
        except (ImportError, OSError):
            folder = os.path.join(os.path.expanduser("~"), "peter-files")
        ctx.say(ctx._msg("brain_no_files", folder=folder))
        return
    ctx.say(
        ctx._msg(
            "brain_indexed",
            chunks=stats["chunks"],
            files=stats["files"],
        )
    )
    if stats.get("scanned_pdf"):
        ctx.say(
            ctx._msg("brain_scanned_pdf", files=", ".join(stats["scanned_pdf"]))
        )


@command(
    ["mere notes me", "my notes me", "in my notes", "mere files me",
     "in my files", "second brain", "mere notes", "my notes"],
    "Answer from your own notes, quiz banks and files (local only)",
)
def search_second_brain(ctx, query):
    topic = _clean_brain_topic(
        extract_topic(
            query,
            "mere notes me", "my notes me", "in my notes",
            "mere files me", "in my files", "second brain",
            "mere notes", "my notes",
        )
    )
    if not topic:
        topic = _clean_brain_topic(ctx.ask(ctx._msg("brain_how")))
    if not topic:
        return
    brain = _phone_brain(ctx)
    if brain is None:
        ctx.say(ctx._msg("brain_empty", topic=topic))
        return
    if not brain.is_indexed():
        brain.build()
    answer, sources = brain.answer(topic, llm=_phone_llm(ctx))
    if answer is None:
        ctx.say(ctx._msg("brain_empty", topic=topic))
        return
    ctx.say(ctx._msg("brain_found", sources=", ".join(sources), answer=answer))


@command(["battery announcements on", "start battery announcements"], "Announce time + battery every hour (while running)")
def battery_announcements_on(ctx, query):
    if ctx.announce_battery:
        ctx.say(ctx._msg("battery_ann_already"))
        return
    ctx.announce_battery = True
    ctx.start_announcement_thread()
    ctx.say(ctx._msg("battery_ann_on"))


@command(["battery announcements off", "stop battery announcements"], "Stop the hourly battery announcements")
def battery_announcements_off(ctx, query):
    ctx.announce_battery = False
    ctx.say(ctx._msg("battery_ann_off"))


@command(["time"], "Tell the current time")
def tell_time(ctx, query):
    lang = _lang_of(ctx)
    now = datetime.datetime.now()
    if lang == "hi":
        ctx.say(msg("time_is", lang, time=format_time_hindi(now)))
    elif lang == "bho":
        ctx.say(msg("time_is", lang, time=format_time_bhojpuri(now)))
    else:
        ctx.say(msg("time_is", lang, time=now.strftime("%I:%M %p")))


@command(["date", "day is it"], "Tell today's date")
def tell_date(ctx, query):
    lang = _lang_of(ctx)
    now = datetime.datetime.now()
    if lang == "hi":
        ctx.say(msg("date_is", lang, date=format_date_hindi(now)))
    elif lang == "bho":
        ctx.say(msg("date_is", lang, date=format_date_bhojpuri(now)))
    else:
        ctx.say(msg("date_is", lang, date=now.strftime("%A, %d %B %Y")))


@command(["wikipedia", "who is", "what is"], "Look something up on Wikipedia")
def wiki(ctx, query):
    topic = extract_topic(query, "wikipedia", "who is", "what is")
    if not topic:
        topic = ctx.ask(ctx._msg("wiki_ask"))
    if not topic:
        return
    try:
        import wikipedia

        _note(ctx, topic=topic)
        ctx.say(wikipedia.summary(topic, sentences=2))
    except Exception:  # noqa: BLE001 - wikipedia.summary raises WikipediaException subclasses (no stdlib base) plus requests errors; any failure falls back to web search
        # Wikipedia is not installed or found nothing — ask the web instead.
        if hasattr(ctx, "_ask_web") and ctx._ask_web(query):
            return
        ctx.say(ctx._msg("wiki_not_found", topic=topic))


@command(["weather"], "Current weather for a city (no API key needed)")
def weather(ctx, query):
    lang = _lang_of(ctx)
    # Fallback city comes from the laptop config plumbing
    # (peter.config: profile config.json, PETER_DEFAULT_CITY env
    # override) via pa_config.default_city(); the Android app stays
    # standalone — when peter/ is not importable the env var is
    # honoured directly. "Delhi" is only the neutral generic
    # fallback when neither the query nor the config names a city.
    city = (
        extract_topic(query, "weather in", "weather", "of")
        or default_city()
        or "Delhi"
    )
    try:
        import requests

        resp = requests.get(
            f"https://wttr.in/{quote_plus(city)}?format=%C+%t", timeout=10
        )
        if resp.ok and resp.text.strip():
            _note(ctx, topic=city, city=city)
            ctx.say(msg("weather_is", lang, city=city, condition=resp.text.strip()))
        else:
            ctx.say(msg("weather_fail", lang, city=city))
    except (ImportError, OSError, ValueError):
        ctx.say(msg("weather_unreachable", lang))


@command(["joke"], "Tell a joke")
def joke(ctx, query):
    lang = _lang_of(ctx)
    if lang == "hi":
        ctx.say(random.choice(HINDI_JOKES))
        return
    try:
        import pyjokes

        ctx.say(pyjokes.get_joke())
    except ImportError:
        ctx.say(ctx._msg("jokes_not_installed"))


@command(["my ip", "ip address"], "Speak the public IP address")
def public_ip(ctx, query):
    try:
        import requests

        ip = requests.get("https://api.ipify.org", timeout=5).text.strip()
        ctx.say(ctx._msg("ip_is", ip=ip))
    except (ImportError, OSError, ValueError):
        ctx.say(ctx._msg("ip_fail"))


@command(["check this link", "is this link safe", "check link", "check this url"], "Check a link (SAFE / SHAK / KHATRA, never opens it)")
def check_link_command(ctx, query):
    urls = URL_RE.findall(query)
    if not urls:
        link = ctx.ask(ctx._msg("link_ask"))
        urls = URL_RE.findall(link)
        text = link
    else:
        text = query
    if not urls:
        ctx.say(ctx._msg("link_no_link"))
        return
    verdict, reasons = check_link(text)
    lines = [ctx._msg("link_verdict", verdict=verdict)]
    if reasons:
        lines.append(ctx._msg("link_reasons", reasons="; ".join(reasons)))
    if verdict == "SAFE":
        lines.append(ctx._msg("link_safe_note"))
    else:
        lines.append(ctx._msg("link_danger_note"))
    ctx.say(" ".join(lines))


@command(["check my password strength", "password strength", "password check"], "Rate a password (never stored or sent)")
def password_check(ctx, query):
    password = extract_topic(query, "check my password strength", "password strength", "password check")
    if not password:
        password = ctx.ask(ctx._msg("password_ask"))
    if not password:
        return
    score, label, tips = password_strength(password)
    lines = [ctx._msg("password_strength", label=label, score=score)]
    if tips:
        lines.append(ctx._msg("password_tips", tips="; ".join(tips)))
    lines.append(ctx._msg("password_private"))
    ctx.say(" ".join(lines))


@command(["scan for malware", "scan downloads", "check this file", "scan this file"], "Scan APK files for malware signs (basic static check)")
def malware_scan(ctx, query):
    target = extract_topic(query, "scan for malware", "scan downloads", "check this file", "scan this file").strip()
    files = []
    if target:
        path = os.path.expanduser(target)
        if os.path.isdir(path):
            files = scan_apks_in_folder(path)
            folder = path
        elif os.path.isfile(path):
            verdict, package, reasons = scan_apk_file(path)
            files = [(path, verdict, package, reasons)]
            folder = os.path.dirname(path)
        else:
            ctx.say(ctx._msg("malware_not_found", target=target))
            return
    else:
        folder = default_downloads_folder()
        files = scan_apks_in_folder(folder)
    if not files:
        ctx.say(ctx._msg("malware_no_apk", folder=folder))
        return
    suspicious = 0
    lines = [ctx._msg("malware_scanned", count=len(files), folder=folder)]
    for path, verdict, package, reasons in files:
        name = os.path.basename(path)
        shown = f"{name} ({package})" if package else name
        if verdict == "SUSPICIOUS":
            suspicious += 1
            lines.append(ctx._msg("malware_suspicious", name=shown, reasons="; ".join(reasons)))
        else:
            lines.append(ctx._msg("malware_safe", name=shown))
    if suspicious:
        lines.append(ctx._msg("malware_suspicious_note", count=suspicious))
    else:
        lines.append(ctx._msg("malware_safe_note"))
    ctx.say(" ".join(lines))


@command(["translate"], "Translate text (MyMemory, no key)")
def translate(ctx, query):
    parsed = parse_translate_command(query)
    if parsed is None:
        # v3.4.0: "translate it" / "translate karo" hit this handler
        # first ("translate" is its keyword) — when a photo was just
        # read, translate that text instead of asking how to translate.
        if getattr(ctx, "_last_ocr_text", None) and any(
            word in query
            for word in ("translate it", "iska translate", "translate karo", "translate this")
        ):
            return ocr_translate(ctx, query)
        ctx.say(ctx._msg("translate_how"))
        return
    text, lang_name = parsed
    code = LANG_CODES.get(lang_name)
    if code is None:
        ctx.say(ctx._msg("translate_unknown_lang", language=lang_name))
        return
    try:
        url = (
            "https://api.mymemory.translated.net/get"
            f"?q={quote_plus(text)}&langpair=en|{code}"
        )
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        translated = parse_mymemory_response(data)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        ctx.say(ctx._msg("translate_unreachable"))
        return
    if translated is None:
        ctx.say(ctx._msg("translate_busy"))
        return
    ctx.say(ctx._msg("translate_result", language=lang_name, text=translated))


@command(["cricket score", "cricket"], "Live cricket scores (Cricinfo RSS, no key)")
def cricket(ctx, query):
    try:
        req = urllib.request.Request(
            "https://static.cricinfo.com/rss/livescores.xml",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            titles = parse_news_rss(resp.read().decode("utf-8", "replace"), limit=3)
    except (OSError, ValueError, http.client.HTTPException):
        ctx.say(ctx._msg("cricket_fail"))
        return
    if not titles:
        ctx.say(ctx._msg("cricket_empty"))
        return
    ctx.say(ctx._msg("cricket_scores", titles=" ".join(titles)))


@command(["lock", "lock screen"], "Explain why screen lock is not available")
def lock_explainer(ctx, query):
    ctx.say(ctx._msg("lock_explain"))


@command(
    ["power off", "switch off", "shutdown", "shut down"],
    "Explain why power-off is not available",
)
def power_off_explainer(ctx, query):
    ctx.say(ctx._msg("poweroff_explain"))


@command(["gemini off", "turn gemini off", "disable gemini"], "Turn the Gemini AI fallback off")
def gemini_off(ctx, query):
    ctx.gemini_enabled = False
    ctx.say(ctx._msg("gemini_off"))


@command(["llm on", "turn llm on", "on-device ai on", "ai brain on"],
         "Turn the on-device LLM brain on (model stays on this device)")
def llm_on(ctx, query):
    ctx.llm_enabled = True
    if _phone_llm(ctx) is None:
        ctx.say(ctx._msg("llm_no_model"))
        return
    ctx.say(ctx._msg("llm_on"))


@command(["llm off", "turn llm off", "on-device ai off", "ai brain off"],
         "Turn the on-device LLM brain off")
def llm_off(ctx, query):
    ctx.llm_enabled = False
    ctx.say(ctx._msg("llm_off"))


@command(["llm status", "ai brain status", "on-device ai status"],
         "Check whether the on-device LLM model is ready")
def llm_status(ctx, query):
    llm = _phone_llm(ctx)
    model = "no model downloaded yet"
    if llm is not None:
        try:
            model = llm.status().get("model_name") or model
        except Exception:  # noqa: BLE001 - llm is an injected/optional object; status() failure modes are unknown, any failure means "no model"
            pass
    if getattr(ctx, "llm_enabled", True):
        ctx.say(ctx._msg("llm_status_on", model=model))
    else:
        ctx.say(ctx._msg("llm_status_off", model=model))


@command(["offline mode on", "turn offline on", "go offline"], "Use on-device speech recognition (no internet needed for listening)")
def offline_on(ctx, query):
    recognizer = ctx.offline_recognizer()
    if recognizer is None or not recognizer.available():
        ctx.say(ctx._msg("offline_no_model"))
        return
    ctx.offline = True
    ctx.say(ctx._msg("offline_on"))


@command(["offline mode off", "turn offline off", "go online"], "Go back to Google speech recognition")
def offline_off(ctx, query):
    ctx.offline = False
    ctx.say(ctx._msg("offline_off"))


@command(["bhojpuri", "speak bhojpuri", "bhojpuri mein bolo"], "Switch replies to Bhojpuri")
def switch_bhojpuri(ctx, query):
    _set_language(ctx, "bho")


@command(["speak hindi", "hindi mein bolo"], "Switch replies to Hindi")
def switch_hindi(ctx, query):
    _set_language(ctx, "hi")


@command(["speak english", "english mein bolo"], "Switch replies to English")
def switch_english(ctx, query):
    _set_language(ctx, "en")


@command(["hotword off", "wake word off"], "Turn the Hey Peter wake word off")
def hotword_off(ctx, query):
    ctx.wake_word = False
    ctx.say(ctx._msg("hotword_off"))


@command(["study stop", "stop study", "padhai band"], "Stop the focus timer")
def study_stop(ctx, query):
    pomodoro = getattr(ctx, "_pomodoro", None)
    if pomodoro is None or pomodoro.state not in ("focus", "break"):
        ctx.say(ctx._msg("study_stopped"))
        return
    pomodoro.stop()
    ctx.say(ctx._msg("study_stopped"))


@command(["normal voice", "default voice"], "Switch back to the default voice")
def piper_off(ctx, query):
    ctx.tts_choice = "auto"
    ctx.say(ctx._msg("piper_off"))


@command(["dashboard on", "web dashboard", "peter dashboard"], "Open the local web dashboard")
def web_dashboard(ctx, query):
    starter = getattr(ctx, "start_web_dashboard", None)
    if starter is None:
        ctx.say(ctx._msg("dashboard_web_open", url="http://127.0.0.1:8765"))
        return
    try:
        url = starter()
    except (OSError, RuntimeError, ValueError):
        ctx.say(ctx._msg("dashboard_web_open", url="http://127.0.0.1:8765"))
        return
    ctx.say(ctx._msg("dashboard_web_open", url=url))


@command(["hello", "hi peter"], "Greet Peter")
def hello(ctx, query):
    part = greeting_for_hour(datetime.datetime.now().hour, _lang_of(ctx))
    ctx.say(msg("greeting", _lang_of(ctx), part=part, name=USER_NAME))


@command(["nudges on", "nudges off", "nudge on", "nudge off"], "Turn proactive nudges on/off")
def nudges_toggle(ctx, query):
    _nudges_toggle(ctx, query)


@command(["telegram"], "Start/stop Peter on Telegram")
def telegram_toggle(ctx, query):
    if "off" in query or "stop" in query:
        stopper = getattr(ctx, "stop_telegram", None)
        if callable(stopper):
            stopper()
        else:
            ctx.say(ctx._msg("telegram_stopped"))
        return
    starter = getattr(ctx, "start_telegram", None)
    if callable(starter):
        starter()
    else:
        ctx.say(ctx._msg("telegram_no_token"))


@command(["stop", "bye", "good night", "goodnight", "exit", "quit"], "Exit Peter")
def stop(ctx, query):
    # v3.4.0: "nudges band karo" (translated to "nudges stop") only
    # switches the nudges off — it must not exit Peter.
    if "nudge" in query:
        return _nudges_toggle(ctx, query)
    ctx.say(msg("goodbye", _lang_of(ctx), name=USER_NAME))
    raise StopAssistant()


@extra_command_first(["palindrome"], "Check whether a word reads the same backwards")
def palindrome_cmd(ctx, query):
    # "what is a palindrome" is a definition question for Wikipedia.
    if _is_definition_question(query):
        return wiki(ctx, query)
    word = _strip_triggers(query, "palindrome", "check", "is", "kya", "hai")
    if not word:
        ctx.say(ctx._msg("palindrome_how"))
        return
    word = word.split()[0]
    if is_palindrome(word):
        ctx.say(ctx._msg("palindrome_yes", word=word))
    else:
        ctx.say(ctx._msg("palindrome_no", word=word))


@extra_command_first(
    ["word count", "count words", "how many words", "kitne shabd"],
    "Count the words (and characters) in a phrase",
)
def word_count_cmd(ctx, query):
    # "what is word count" is a definition question for Wikipedia.
    if _is_definition_question(query):
        return wiki(ctx, query)
    text = _strip_triggers(
        query, "word count", "count words", "how many words",
        "kitne shabd", "in", "of", "the",
    ).strip()
    text = _strip_triggers(text, "in", "of").strip()
    if not text:
        ctx.say(ctx._msg("word_count_how"))
        return
    words, chars = count_words(text)
    if words == 1:
        ctx.say(ctx._msg("word_count_one", text=text, chars=chars))
    else:
        ctx.say(ctx._msg("word_count_result", text=text, words=words, chars=chars))


@extra_command_first(
    ["ascii", "character code", "char code"],
    "ASCII code of a character, or the character for a code",
)
def ascii_cmd(ctx, query):
    # "what is ascii" is a definition question for Wikipedia.
    if _is_definition_question(query):
        return wiki(ctx, query)
    low = query.lower()
    number = _first_int(low)
    text = _strip_triggers(
        low, "ascii", "character code", "char code", "character",
        "code", "of", "is", "ka", "kya", "hai",
    ).strip()
    # Drop the number itself from the remainder ("ascii 65" leaves
    # "65" behind — that is the code, not a character to look up).
    text = " ".join(re.sub(r"-?\d[\d,]*\.?\d*", " ", text).split())
    if number is not None and not text:
        char = char_from_code(number)
        if char is None:
            ctx.say(ctx._msg("ascii_range"))
            return
        ctx.say(ctx._msg("char_of", code=number, char=char))
        return
    if text:
        char = text.split()[0]
        code = ascii_code(char)
        if code is None:
            ctx.say(ctx._msg("ascii_how"))
            return
        ctx.say(ctx._msg("ascii_of", char=char, code=code))
        return
    ctx.say(ctx._msg("ascii_how"))
