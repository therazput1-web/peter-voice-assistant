"""Pure helpers for Peter's extra features — timer, news, currency,
dictionary, unit conversion, quotes, Hindi words and time greetings.

Kept dependency-free (standard library only) so every function is easy
to test. Anything that needs the network lives in ``skills.py`` and
calls these parsers on the fetched data.
"""

from __future__ import annotations

import datetime
import os
import random
import re
import sys
import xml.etree.ElementTree as ET

# --------------------------------------------------------------------------
# Timer / alarm
# --------------------------------------------------------------------------

_TIME_UNITS = {
    "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600,
    "minute": 60, "minutes": 60, "min": 60, "mins": 60,
    "second": 1, "seconds": 1, "sec": 1, "secs": 1,
}

_TIMER_RE = re.compile(r"(\d+)\s*(hours?|hrs?|minutes?|mins?|seconds?|secs?)")


def parse_timer(text: str) -> int | None:
    """Parse "5 minutes", "1 hour 30 minutes", "90 seconds" -> seconds.

    Returns None when no duration is found.
    """
    total = 0
    for amount, unit in _TIMER_RE.findall(text.lower()):
        total += int(amount) * _TIME_UNITS[unit]
    return total or None


def format_duration(seconds: int, lang: str = "en") -> str:
    """90 -> "1 minute 30 seconds"; 3600 -> "1 hour"."""
    parts = []
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if lang == "hi":
        if hours:
            parts.append(f"{hours} घंटा" if hours == 1 else f"{hours} घंटे")
        if minutes:
            parts.append(f"{minutes} मिनट")
        if secs or not parts:
            parts.append(f"{secs} सेकंड")
        return " ".join(parts)
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if secs or not parts:
        parts.append(f"{secs} second{'s' if secs != 1 else ''}")
    return " ".join(parts)


# --------------------------------------------------------------------------
# Unit conversion (length / weight / temperature, pure Python)
# --------------------------------------------------------------------------

_LENGTH_TO_METRE = {
    "mm": 0.001, "millimetre": 0.001, "millimetres": 0.001,
    "millimeter": 0.001, "millimeters": 0.001,
    "cm": 0.01, "centimetre": 0.01, "centimetres": 0.01,
    "centimeter": 0.01, "centimeters": 0.01,
    "m": 1.0, "metre": 1.0, "metres": 1.0, "meter": 1.0, "meters": 1.0,
    "km": 1000.0, "kilometre": 1000.0, "kilometres": 1000.0,
    "kilometer": 1000.0, "kilometers": 1000.0,
    "inch": 0.0254, "inches": 0.0254, "in": 0.0254,
    "foot": 0.3048, "feet": 0.3048, "ft": 0.3048,
    "yard": 0.9144, "yards": 0.9144, "yd": 0.9144,
    "mile": 1609.344, "miles": 1609.344, "mi": 1609.344,
}

_WEIGHT_TO_GRAM = {
    "mg": 0.001, "milligram": 0.001, "milligrams": 0.001,
    "g": 1.0, "gram": 1.0, "grams": 1.0, "gm": 1.0,
    "kg": 1000.0, "kilogram": 1000.0, "kilograms": 1000.0,
    "oz": 28.349523125, "ounce": 28.349523125, "ounces": 28.349523125,
    "lb": 453.59237, "lbs": 453.59237, "pound": 453.59237, "pounds": 453.59237,
}

_TEMPERATURE = {"c", "celsius", "f", "fahrenheit", "k", "kelvin"}

#: Data sizes (binary, 1 KB = 1024 B — the OS convention, not the
#: SI 1000). PETER 6.0 Phase 9: "convert 2 gigabytes to
#: megabytes" had no table and fell through to the currency path.
_DATA_TO_BYTE = {
    "b": 1.0, "byte": 1.0, "bytes": 1.0,
    "kb": 1024.0, "kilobyte": 1024.0, "kilobytes": 1024.0,
    "mb": 1024.0 ** 2, "megabyte": 1024.0 ** 2, "megabytes": 1024.0 ** 2,
    "gb": 1024.0 ** 3, "gigabyte": 1024.0 ** 3, "gigabytes": 1024.0 ** 3,
    "tb": 1024.0 ** 4, "terabyte": 1024.0 ** 4, "terabytes": 1024.0 ** 4,
}

_UNIT_RE = re.compile(r"([\d.]+)\s*([a-z]+)\s*(?:to|in)\s*([a-z]+)")


def parse_unit_command(text: str) -> tuple[float, str, str] | None:
    """Parse "convert 5 km to miles" -> (5.0, "km", "miles")."""
    match = _UNIT_RE.search(text.lower())
    if not match:
        return None
    try:
        value = float(match.group(1))
    except ValueError:
        return None
    return value, match.group(2), match.group(3)


def convert_units(value: float, from_unit: str, to_unit: str) -> float | None:
    """Convert between two units of the same kind. None if not convertible."""
    src, dst = from_unit.lower(), to_unit.lower()
    if src in _LENGTH_TO_METRE and dst in _LENGTH_TO_METRE:
        return value * _LENGTH_TO_METRE[src] / _LENGTH_TO_METRE[dst]
    if src in _WEIGHT_TO_GRAM and dst in _WEIGHT_TO_GRAM:
        return value * _WEIGHT_TO_GRAM[src] / _WEIGHT_TO_GRAM[dst]
    if src in _DATA_TO_BYTE and dst in _DATA_TO_BYTE:
        return value * _DATA_TO_BYTE[src] / _DATA_TO_BYTE[dst]
    if src in _TEMPERATURE and dst in _TEMPERATURE:
        return _convert_temperature(value, src, dst)
    return None


def _convert_temperature(value: float, src: str, dst: str) -> float:
    if src in ("c", "celsius"):
        celsius = value
    elif src in ("f", "fahrenheit"):
        celsius = (value - 32) * 5 / 9
    else:  # kelvin
        celsius = value - 273.15
    if dst in ("c", "celsius"):
        return celsius
    if dst in ("f", "fahrenheit"):
        return celsius * 9 / 5 + 32
    return celsius + 273.15


# --------------------------------------------------------------------------
# Currency (free no-key API: open.er-api.com — parsing only, fetch in skills)
# --------------------------------------------------------------------------

_CURRENCY_ALIASES = {
    "dollar": "usd", "dollars": "usd", "rupee": "inr", "rupees": "inr",
    "euro": "eur", "euros": "eur", "pound": "gbp", "pounds": "gbp",
    "yen": "jpy", "yuan": "cny", "dirham": "aed", "riyal": "sar",
}

_CURRENCY_RE = re.compile(
    r"([\d.]+)?\s*(dollars?|rupees?|euros?|pounds?|yen|yuan|dirham|riyal|[a-z]{3})"
    r"\s*(?:to|in)\s*(dollars?|rupees?|euros?|pounds?|yen|yuan|dirham|riyal|[a-z]{3})"
)


def parse_currency_command(text: str) -> tuple[float, str, str] | None:
    """Parse "convert 100 usd to inr" / "100 dollars in rupees".

    Amount defaults to 1 when not given.
    """
    match = _CURRENCY_RE.search(text.lower())
    if not match:
        return None
    try:
        amount = float(match.group(1)) if match.group(1) else 1.0
    except ValueError:
        # "1.2.3" matches [\d.]+ but is not a number — not a
        # conversion, so the caller says how to ask instead of
        # crashing on the float.
        return None
    src = _CURRENCY_ALIASES.get(match.group(2), match.group(2)).upper()
    dst = _CURRENCY_ALIASES.get(match.group(3), match.group(3)).upper()
    return amount, src, dst


def format_currency(amount: float, src: str, dst: str, rates: dict, lang: str = "en") -> str | None:
    """Format a conversion from an open.er-api.com rates dict.

    ``rates`` maps currency codes to their rate against the base (``src``).
    Returns None when the target currency is missing, the rates are not
    a dict (error payload), or the rate is not a number.
    """
    if not isinstance(rates, dict):
        return None
    raw_rate = rates.get(dst.upper())
    if raw_rate is None:
        return None
    try:
        rate = float(raw_rate)
    except (TypeError, ValueError):
        return None
    converted = amount * rate
    if lang == "hi":
        return f"{amount:g} {src.upper()}, {converted:,.2f} {dst.upper()} के बराबर है।"
    return f"{amount:g} {src.upper()} is {converted:,.2f} {dst.upper()}."


# --------------------------------------------------------------------------
# Dictionary (free no-key API: dictionaryapi.dev — parsing only)
# --------------------------------------------------------------------------

def parse_dictionary_response(data) -> str | None:
    """Pick the first definition (+ example) from a dictionaryapi.dev reply."""
    try:
        entry = data[0]
        meaning = entry["meanings"][0]
        definition = meaning["definitions"][0]
        text = definition["definition"]
        example = definition.get("example")
        if example:
            text += f" Example: {example}."
        return text
    except (IndexError, KeyError, TypeError):
        return None


# --------------------------------------------------------------------------
# News (Google News RSS, no key — parsing only)
# --------------------------------------------------------------------------

def parse_news_rss(xml_text: str, limit: int = 5) -> list[str]:
    """Return up to ``limit`` headlines from an RSS feed."""
    # PETER 6.0 Phase 4, Bandit B314: RSS XML comes from the network
    # (Google News / Cricinfo feeds) and is therefore untrusted; stdlib
    # ElementTree expands internal DTD entities, so a crafted feed could
    # carry a billion-laughs payload. A real RSS feed never declares a
    # DOCTYPE, so refuse such payloads instead of parsing them.
    if "<!DOCTYPE" in xml_text or "<!ENTITY" in xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)  # nosec B314 -- DTD/ENTITY rejected above; ElementTree never resolves external entities
    except ET.ParseError:
        return []
    titles = []
    for item in root.iter("item"):
        title = item.findtext("title")
        if title:
            titles.append(title.strip())
        if len(titles) >= limit:
            break
    return titles


# --------------------------------------------------------------------------
# Quotes (built-in list, no network)
# --------------------------------------------------------------------------

QUOTES = [
    "The best way to predict the future is to create it. — Abraham Lincoln",
    "Success is not final, failure is not fatal: it is the courage to continue that counts. — Winston Churchill",
    "Do not wait to strike till the iron is hot, but make it hot by striking. — William Butler Yeats",
    "The only way to do great work is to love what you do. — Steve Jobs",
    "It always seems impossible until it is done. — Nelson Mandela",
    "Believe you can and you are halfway there. — Theodore Roosevelt",
    "Hard work beats talent when talent does not work hard. — Tim Notke",
    "Your time is limited, so do not waste it living someone else's life. — Steve Jobs",
    "The future depends on what you do today. — Mahatma Gandhi",
    "Small deeds done are better than great deeds planned. — Peter Marshall",
    "A little progress each day adds up to big results.",
    "Learn as if you will live forever, live as if you will die tomorrow. — Mahatma Gandhi",
]


def random_quote(lang: str = "en") -> str:
    """A motivational quote in the reply language."""
    if lang == "hi":
        return random.choice(HINDI_QUOTES)
    if lang == "bho":
        return random.choice(BHOJPURI_QUOTES)
    return random.choice(QUOTES)


HINDI_QUOTES = [
    "भविष्य की सबसे अच्छी भविष्यवाणी उसे बनाना है। — अब्राहम लिंकन",
    "सफलता अंतिम नहीं, असफलता घातक नहीं: जारी रखने का साहस ही मायने रखता है। — विंस्टन चर्चिल",
    "महान काम करने का एकमात्र तरीका है, अपने काम से प्यार करना। — स्टीव जॉब्स",
    "जब तक पूरा न हो जाए, तब तक असंभव ही लगता है। — नेल्सन मंडेला",
    "कड़ी मेहनत प्रतिभा को हरा देती है, जब प्रतिभा कड़ी मेहनत नहीं करती। — टिम नोटके",
    "आपका समय सीमित है, इसलिए किसी और की ज़िंदगी जीकर इसे बर्बाद मत कीजिए। — स्टीव जॉब्स",
    "भविष्य इस पर निर्भर करता है कि आप आज क्या करते हैं। — महात्मा गांधी",
    "रोज़ थोड़ी-थोड़ी तरक्की बड़े नतीजे देती है।",
    "ऐसे सीखो जैसे हमेशा जीना हो, ऐसे जियो जैसे कल मरना हो। — महात्मा गांधी",
    "मेहनत करने वालों की कभी हार नहीं होती।",
]


# --------------------------------------------------------------------------
# Hindi time & date ("शाम 5:21", "रविवार, 29 नवंबर 2026") — mirrors the
# phone build so Hindi replies sound the same on both devices.
# --------------------------------------------------------------------------

_HINDI_WEEKDAYS = [
    "सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार",
]
_HINDI_MONTHS = [
    "जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून",
    "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
]


def _hindi_daypart(hour: int) -> str:
    if 5 <= hour < 12:
        return "सुबह"
    if 12 <= hour < 17:
        return "दोपहर"
    if 17 <= hour < 21:
        return "शाम"
    return "रात"


def format_time_hindi(moment) -> str:
    """'शाम 5:21' style 12-hour time for Hindi replies."""
    hour12 = moment.hour % 12 or 12
    return f"{_hindi_daypart(moment.hour)} {hour12}:{moment.minute:02d}"


def format_date_hindi(moment) -> str:
    """'रविवार, 29 नवंबर 2026' style date for Hindi replies."""
    return (
        f"{_HINDI_WEEKDAYS[moment.weekday()]}, "
        f"{moment.day} {_HINDI_MONTHS[moment.month - 1]} {moment.year}"
    )


# --------------------------------------------------------------------------
# v3.2.0 — alarm clock, college timetable, morning briefing helpers
# --------------------------------------------------------------------------

TIMETABLE_FILE = "timetable.json"

_ALARM_RE = re.compile(
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)?", re.IGNORECASE
)


def parse_alarm_time(text: str, now: datetime.datetime | None = None) -> tuple[int, int] | None:
    """Parse "set alarm 7 am" / "alarm 7:30 pm" / "alarm 7 baje" -> (hour, minute).

    Without am/pm the next occurrence is used: a time that already
    passed today means tomorrow. Returns None when no time is found.
    """
    import datetime as _dt

    now = now or _dt.datetime.now()
    match = _ALARM_RE.search(text.lower())
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = (match.group(3) or "").lower()
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    elif meridiem == "baje":
        # "7 baje" with no am/pm: the next 7 o'clock (morning or evening).
        if hour > 12:
            return None
        if hour == 12:
            hour = 0
    if hour > 23 or minute > 59:
        return None
    return hour, minute


def seconds_until_alarm(hour: int, minute: int, now: datetime.datetime | None = None) -> int:
    """Seconds from ``now`` until the next occurrence of hour:minute."""
    import datetime as _dt

    now = now or _dt.datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += _dt.timedelta(days=1)
    return int((target - now).total_seconds())


def load_timetable(path: str) -> dict:
    """College timetable JSON: {"monday": [{"time": "09:00", "subject": ...}]}.

    Returns {} when missing or broken. Keys are lowercase weekday names.
    """
    data = load_json_file(path)
    return data if isinstance(data, dict) else {}


def classes_today(timetable: dict, weekday: str | None = None) -> list[dict]:
    """Today's classes from the timetable, sorted by time.

    ``weekday`` is a lowercase English day name ("monday"); today when
    omitted. Each entry is {"time": "09:00", "subject": "..."}.
    """
    import datetime as _dt

    if weekday is None:
        weekday = _dt.datetime.now().strftime("%A").lower()
    entries = timetable.get(weekday.lower()) or []
    if not isinstance(entries, list):
        return []
    classes = [
        {"time": str(entry.get("time", "")), "subject": str(entry.get("subject", ""))}
        for entry in entries
        if isinstance(entry, dict) and entry.get("time") and entry.get("subject")
    ]
    return sorted(classes, key=lambda entry: entry["time"])


def format_classes(classes: list[dict], lang: str = "en") -> str:
    """One spoken line listing classes: "09:00 DBMS, 10:00 Python"."""
    parts = [f"{entry['time']} {entry['subject']}" for entry in classes]
    joined = ", ".join(parts)
    if lang == "hi":
        return f"आज की क्लासें: {joined}।"
    return f"Today's classes: {joined}."


# --------------------------------------------------------------------------
# Hindi command words (Roman Hindi -> the English words Peter understands)
# --------------------------------------------------------------------------

HINDI_WORDS = {
    "samay": "time",
    "mausam": "weather",
    "kholo": "open",
    "khol": "open",
    "band": "stop",
    "namaste": "hello",
    "shukriya": "thanks",
    "dhanyavad": "thanks",
    "khabar": "news",
    "samachar": "news",
    "mazaak": "joke",
    "chutkula": "joke",
    "hisaab": "calculate",
    "ganit": "calculate",
    # NOTE: there is deliberately NO "not" -> "note" entry here.
    # Roman Hindi for नोट is spelled "note", which needs no mapping;
    # mapping "not" rewrote the English negation in every query
    # ("do not call mom" -> "do note call mom" -> a saved note, and
    # "not that" -> "note that" -> "Note saved."), corrupting
    # negations. PETER 6.0 Phase 5, am15.
    "yaad": "note",
    "tasveer": "screenshot",
    "aaj": "today",
    "kal": "tomorrow",
    "batao": "tell",
    "sunao": "tell",
    "kaisa": "",
    "hai": "",
    "gaana": "play",
    "geet": "play",
    "roshni": "flashlight",
    "battery": "battery",
    "sthiti": "status",
    "khojo": "search",
    "dhoondho": "search",
    "likho": "note",
    "matlab": "meaning",
    "arth": "meaning",
    "prerna": "quote",
    "suvichar": "quote",
}

_WORD_RE = re.compile(r"[a-z]+")


def translate_hindi(query: str) -> str:
    """Replace whole Roman-Hindi words with the English Peter understands."""
    def _swap(match):
        return HINDI_WORDS.get(match.group(0), match.group(0))

    return _WORD_RE.sub(_swap, query)


# --------------------------------------------------------------------------
# Bhojpuri command words (v3.3.0) — Roman Bhojpuri -> the English words
# Peter understands. There is no native Bhojpuri TTS engine, so Bhojpuri
# replies are written in Roman script and read by the Hindi TTS voice.
# --------------------------------------------------------------------------

BHOJPURI_WORDS = {
    "ka": "what",
    "ba": "is",
    # "hawa" is the Bhojpuri copula ("is/are") in "tu kaun hawa"
    # (who are you) and "ka haal hawa" (how are you) — a word, not
    # the weather noun "wind/air" it spells like in Hindi.
    "hawa": "is",
    "kahan": "where",
    "kaun": "who",
    "kaisan": "how",
    "kab": "when",
    "kitna": "how",
    "hamar": "my",
    "tohar": "your",
    "naam": "name",
    "samay": "time",
    "bajal": "time",
    "mausam": "weather",
    "khabar": "news",
    "samachar": "news",
    "kharcha": "expense",
    "batawa": "tell",
    "suna": "tell",
    "khol": "open",
    "khola": "open",
    "band": "stop",
    "padhai": "study",
    "likha": "note",
    "matlab": "meaning",
    "gaana": "play",
    "mazaak": "joke",
    "ke": "",
    "chahi": "",
    "rahal": "is",
    "kaila": "did",
}

_BHOJPURI_PHRASES = {
    "ka haal ba": "hello",
    "kaa ba": "what is",
    "ka ba": "what is",
    "suprabhat": "good morning",
}


def translate_bhojpuri(query: str) -> str:
    """Replace Roman-Bhojpuri words (and the "ka haal ba" greeting) with
    the English words Peter understands."""
    low = query.lower()
    for phrase, english in _BHOJPURI_PHRASES.items():
        low = low.replace(phrase, english)

    def _swap(match):
        return BHOJPURI_WORDS.get(match.group(0), match.group(0))

    return _WORD_RE.sub(_swap, low)


_BHOJPURI_WEEKDAYS = [
    "Somvaar", "Mangalvaar", "Budhvaar", "Guruvaar", "Shukrvaar", "Shanivaar", "Ravivaar",
]
_BHOJPURI_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def _bhojpuri_daypart(hour: int) -> str:
    if 5 <= hour < 12:
        return "subah"
    if 12 <= hour < 17:
        return "dopahar"
    if 17 <= hour < 21:
        return "shaam"
    return "raat"


def format_time_bhojpuri(moment) -> str:
    """'shaam 5:21' style 12-hour time for Bhojpuri replies (Roman)."""
    hour12 = moment.hour % 12 or 12
    return f"{_bhojpuri_daypart(moment.hour)} {hour12}:{moment.minute:02d}"


def format_date_bhojpuri(moment) -> str:
    """'Ravivaar, 29 November 2026' style date for Bhojpuri replies."""
    return (
        f"{_BHOJPURI_WEEKDAYS[moment.weekday()]}, "
        f"{moment.day} {_BHOJPURI_MONTHS[moment.month - 1]} {moment.year}"
    )


BHOJPURI_QUOTES = [
    "Bhavishya ke sabse achha bhavishyavani use banana ba.",
    "Mehnat karne wala ke kabhi haar na hola.",
    "Chhota chhota kadam roz bhi bada nateeja de la.",
    "Seekha jaise hamesha jeena ba, jiya jaise kal marna ba.",
    "Sapna dekha aur use poora kara ke dikhawa.",
]


# --------------------------------------------------------------------------
# Time-based greeting
# --------------------------------------------------------------------------

def greeting_for_hour(hour: int) -> str:
    """Good morning / afternoon / evening / night for a 0-23 hour."""
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    if 17 <= hour < 21:
        return "Good evening"
    return "Good night"


# --------------------------------------------------------------------------
# Open a file by name (searches the usual user folders)
# --------------------------------------------------------------------------

DEFAULT_SEARCH_FOLDERS = ("Desktop", "Documents", "Downloads")


def find_file_by_name(name: str, search_roots: list[str] | None = None) -> str | None:
    """Find the first file whose name contains ``name`` (case-insensitive).

    Searches Desktop, Documents and Downloads under the home folder,
    at most two levels deep. Returns the full path or None.
    """
    needle = name.strip().lower()
    if not needle:
        return None
    if search_roots is None:
        home = os.path.expanduser("~")
        search_roots = [
            os.path.join(home, folder)
            for folder in DEFAULT_SEARCH_FOLDERS
            if os.path.isdir(os.path.join(home, folder))
        ]
    for root in search_roots:
        for dirpath, dirnames, filenames in os.walk(root):
            depth = dirpath[len(root):].count(os.sep)
            if depth >= 2:
                dirnames[:] = []
            for filename in filenames:
                if needle in filename.lower():
                    return os.path.join(dirpath, filename)
    return None


def open_file(path: str) -> bool:
    """Open a file with the system default app. False when it fails."""
    try:
        if os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606 - Windows-only API; invisible to mypy on Linux; path came from the user's own folders
        elif sys.platform == "darwin":
            import subprocess

            subprocess.Popen(["open", path])
        else:
            import subprocess

            subprocess.Popen(["xdg-open", path])
        return True
    except (OSError, ValueError, RuntimeError):
        return False


# --------------------------------------------------------------------------
# v3.0.0 (JARVIS-analysis batch) — teach-me memory, history, scheduler,
# wake word, web Q&A, music, speed test, brightness, windows, directions,
# translate, cricket, Wi-Fi, notes search, barge-in helpers.
# --------------------------------------------------------------------------

import json as _json


# --- wake word ---------------------------------------------------------------

def contains_wake_word(text: str) -> bool:
    """True when the transcript contains the wake word ("Hey Peter")."""
    return "peter" in text.lower()


# --- teach-me memory ("remember this") ---------------------------------------

MEMORY_FILE = "memory.json"
HISTORY_FILE = "history.json"
SCHEDULES_FILE = "schedules.json"

_REMEMBER_RE = re.compile(
    r"remember (?:that )?(.+?)\s+(?:is|are)\s+(.+)", re.IGNORECASE
)


def parse_remember(text: str) -> tuple[str, str] | None:
    """Parse "remember that my favourite colour is blue" -> (key, value)."""
    match = _REMEMBER_RE.search(text.strip().lower())
    if not match:
        return None
    key = match.group(1).strip()
    value = match.group(2).strip().strip(".")
    if not key or not value:
        return None
    return key, value


def load_json_file(path: str) -> dict | list:
    """Load a JSON file; {} when it is missing or broken."""
    try:
        with open(path, encoding="utf-8") as f:
            data = _json.load(f)
        return data if isinstance(data, (dict, list)) else {}
    except (OSError, ValueError):
        return {}


def save_json_file(path: str, data) -> bool:
    """Write JSON to a file. False when it fails.

    v3.6.0 (A13): the file is set to mode 0600 — every caller writes
    a local-only data file (memory, history, schedules, expenses,
    habits, deadlines, alarms, study), never a shared document.
    """
    try:
        with open(path, "w", encoding="utf-8") as f:
            _json.dump(data, f, indent=2)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return True
    except OSError:
        return False


def recall_memory(memory: dict, lang: str = "en") -> str:
    """One spoken line listing everything Peter was taught."""
    if not memory:
        if lang == "hi":
            return "मुझे अभी कुछ याद नहीं है। 'याद रखो...' कहकर सिखाइए।"
        return "I don't remember anything yet. Teach me with: remember that ..."
    parts = [f"{key} is {value}" for key, value in memory.items()]
    if lang == "hi":
        return "मुझे याद है: " + "; ".join(parts) + "।"
    return "I remember: " + "; ".join(parts) + "."


def answer_from_memory(query: str, memory: dict, lang: str = "en") -> str | None:
    """Answer a personal question from taught memory, or None."""
    low = query.lower()
    for key, value in memory.items():
        if key in low:
            label = key[3:] if key.startswith("my ") else key
            if lang == "hi":
                return f"आपका {label}, {value} है।"
            return f"Your {label} is {value}."
    return None


# --- command history ---------------------------------------------------------

def append_history(path: str, command: str, limit: int = 200) -> None:
    """Append one command (with time) to the local history file."""
    import datetime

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


# --- recurring reminders / scheduler ------------------------------------------

_SCHEDULE_RE = re.compile(
    r"remind me every day at (\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s+to (.+)",
    re.IGNORECASE,
)


def parse_schedule(text: str) -> tuple[str, str] | None:
    """Parse "remind me every day at 7 am to study" -> ("07:00", "study")."""
    match = _SCHEDULE_RE.search(text.strip().lower())
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = (match.group(3) or "").lower()
    if meridiem == "pm" and hour < 12:
        hour += 12
    if meridiem == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}", match.group(4).strip().strip(".")


def due_schedules(schedules: list, now) -> list[dict]:
    """Schedules due at ``now`` (a datetime) that have not fired today."""
    today = now.strftime("%Y-%m-%d")
    current = now.strftime("%H:%M")
    return [
        entry
        for entry in schedules
        if entry.get("time") == current and entry.get("last_fired") != today
    ]


# --- general Q&A fallback (DuckDuckGo, no key) --------------------------------

_QUESTION_WORDS = (
    "what", "who", "why", "how", "when", "where", "which",
    "is", "are", "can", "could", "does", "did", "will", "would", "should",
)


def is_question(text: str) -> bool:
    """True when the text looks like a question worth asking the web."""
    low = text.strip().lower()
    if low.endswith("?"):
        return True
    first = low.split(" ", 1)[0] if low else ""
    return first in _QUESTION_WORDS


def parse_duckduckgo_response(data) -> str | None:
    """Pick an answer from a DuckDuckGo instant-answer reply."""
    if not isinstance(data, dict):
        return None

    def _text(value) -> str:
        # A reply can carry a number where text is expected;
        # ``(value or "").strip()`` raises on that.
        return value.strip() if isinstance(value, str) else ""

    abstract = _text(data.get("AbstractText"))
    if abstract:
        return abstract
    for topic in data.get("RelatedTopics") or []:
        if isinstance(topic, dict):
            text = _text(topic.get("Text"))
            if text:
                return text
            subtopics = topic.get("Topics") or []
            if not isinstance(subtopics, list):
                continue
            for sub in subtopics:
                if not isinstance(sub, dict):
                    continue
                text = _text(sub.get("Text"))
                if text:
                    return text
    for result in data.get("Results") or []:
        if not isinstance(result, dict):
            continue
        text = _text(result.get("Text"))
        if text:
            return text
    return None


# --- help ---------------------------------------------------------------------

def format_help(commands, lang: str = "en") -> str:
    """One spoken line per skill: "time — Tell the current time"."""
    lines = []
    for keywords, description in commands:
        example = keywords[0] if keywords else ""
        if example and description:
            lines.append(f"{example} — {description}")
    if lang == "hi":
        return "मैं ये सब कर सकता हूँ: " + "; ".join(lines) + "।"
    return "I can do these things: " + "; ".join(lines) + "."


# --- local music ----------------------------------------------------------------

AUDIO_EXTENSIONS = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"}


def find_music_file(name: str, music_dir: str) -> str | None:
    """First audio file in ``music_dir`` whose name contains ``name``."""
    needle = name.strip().lower()
    if not needle or not os.path.isdir(music_dir):
        return None
    for dirpath, _dirnames, filenames in os.walk(music_dir):
        for filename in sorted(filenames):
            stem, ext = os.path.splitext(filename)
            if ext.lower() in AUDIO_EXTENSIONS and needle in stem.lower():
                return os.path.join(dirpath, filename)
    return None


# --- internet speed test ---------------------------------------------------------

def format_speed(bytes_downloaded: int, seconds: float) -> str | None:
    """Bytes + seconds -> "12.34 Mbps". None when the timing is invalid."""
    if seconds <= 0 or bytes_downloaded < 0:
        return None
    mbps = bytes_downloaded * 8 / seconds / 1_000_000
    return f"{mbps:.2f} Mbps"


_PING_RE = re.compile(r"time[=<]([\d.]+)\s*ms")


def parse_ping_output(text: str) -> float | None:
    """Extract the latency in ms from ping output. None when not found."""
    match = _PING_RE.search(text or "")
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


# --- brightness -------------------------------------------------------------------

_BRIGHTNESS_RE = re.compile(r"brightness\s*(?:to\s*)?(\d{1,3})\s*%?")


def parse_brightness(text: str, current: int | None = None) -> int | None:
    """Parse "brightness 70" / "brightness up" / "brightness down" -> 0-100."""
    low = text.lower()
    match = _BRIGHTNESS_RE.search(low)
    if match:
        return max(0, min(100, int(match.group(1))))
    if "up" in low and current is not None:
        return max(0, min(100, current + 10))
    if "down" in low and current is not None:
        return max(0, min(100, current - 10))
    return None


# --- window management -------------------------------------------------------------

def parse_window_command(text: str) -> tuple[str, str | None] | None:
    """Parse "minimise window" / "switch to chrome" / "close window"."""
    low = text.lower()
    if "switch to" in low:
        app = low.split("switch to", 1)[1].strip()
        return ("switch", app or None)
    if "minimise" in low or "minimize" in low:
        return ("minimise", None)
    if "close window" in low or "close the window" in low:
        return ("close", None)
    return None


# --- Google Maps directions ----------------------------------------------------------

def build_directions_url(place: str) -> str:
    """Google Maps directions link for a place. Opens in the browser/app."""
    from urllib.parse import quote_plus

    return f"https://www.google.com/maps/dir/?api=1&destination={quote_plus(place)}"


# --- translate (MyMemory, no key) ------------------------------------------------------

LANG_CODES = {
    "hindi": "hi", "english": "en", "spanish": "es", "french": "fr",
    "german": "de", "tamil": "ta", "telugu": "te", "bengali": "bn",
    "marathi": "mr", "punjabi": "pa", "urdu": "ur", "arabic": "ar",
    "portuguese": "pt", "russian": "ru", "japanese": "ja", "korean": "ko",
    "chinese": "zh", "bhojpuri": "bho", "gujarati": "gu", "kannada": "kn",
    "malayalam": "ml", "odia": "or", "assamese": "as", "nepali": "ne",
}

_TRANSLATE_RE = re.compile(r"translate (.+?) to ([a-z]+)\s*$", re.IGNORECASE)


def parse_translate_command(text: str) -> tuple[str, str] | None:
    """Parse "translate hello to hindi" -> ("hello", "hindi")."""
    match = _TRANSLATE_RE.search(text.strip())
    if not match:
        return None
    return match.group(1).strip(), match.group(2).strip().lower()


def parse_mymemory_response(data) -> str | None:
    """Translated text from a MyMemory reply. None when it failed/quota out."""
    try:
        text = data["responseData"]["translatedText"]
    except (KeyError, TypeError):
        return None
    if not text or "MYMEMORY WARNING" in text:
        return None
    return text


# --- Wi-Fi status ----------------------------------------------------------------------

def parse_netsh_wlan(text: str) -> dict | None:
    """Parse `netsh wlan show interfaces` output -> {ssid, signal}."""
    ssid = None
    signal = None
    for line in (text or "").splitlines():
        if "SSID" in line and ":" in line and "BSSID" not in line:
            ssid = line.split(":", 1)[1].strip()
        if "Signal" in line and "%" in line:
            signal = line.split(":", 1)[1].strip()
    if not ssid:
        return None
    return {"ssid": ssid, "signal": signal}


def parse_wifi_connectioninfo(data) -> str | None:
    """SSID from a termux-wifi-connectioninfo JSON reply."""
    if not isinstance(data, dict):
        return None
    ssid = data.get("ssid")
    return ssid if isinstance(ssid, str) and ssid else None


# --- notes search ------------------------------------------------------------------------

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


# --- barge-in (simplified) -----------------------------------------------------------------
# True voice barge-in needs full-duplex audio (listen while speaking) — that
# is not feasible here. The simplified version speaks in short sentence
# chunks and checks a stop flag between chunks, so a "stop talking" request
# cuts the speech off at the next sentence boundary.

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def split_sentences(text: str) -> list[str]:
    """Split spoken text into sentence chunks."""
    parts = [part.strip() for part in _SENTENCE_RE.split(text.strip())]
    return [part for part in parts if part]


def next_voice_index(current: int, total: int) -> int | None:
    """Next voice index when cycling voices. None when there are none."""
    if total <= 0:
        return None
    return (current + 1) % total
