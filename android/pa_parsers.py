"""Moved verbatim from android/peter_android.py (Phase 7.1).

Extracted with extract.py (AST source segments); behaviour
unchanged. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations

from pa_config import MAX_COMMAND_LENGTH
from pa_data import _ALARM_RE, _BHOJPURI_PHRASES, _CURRENCY_ALIASES, _CURRENCY_RE, _DEVANAGARI_WORD_RE, _HINDI_WORD_RE, _PING_RE, _REMEMBER_RE, _SCHEDULE_RE, _SOS_NUMBER_RE, _TIMER_RE, _TIME_UNITS, _TRANSLATE_RE, _UNIT_RE, BHOJPURI_WORDS, DEVANAGARI_WORDS, HINDI_WORDS, PNR_RE
from pa_utils import _decode_header, msg
import datetime
import email
import email.utils
import json
import re
from urllib.parse import quote_plus
import urllib.request
import xml.etree.ElementTree as ET



def parse_timer(text: str) -> int | None:
    """Parse "5 minutes", "1 hour 30 minutes", "90 seconds" -> seconds."""
    total = 0
    for amount, unit in _TIMER_RE.findall(text.lower()):
        total += int(amount) * _TIME_UNITS[unit]
    return total or None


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


def parse_currency_command(text: str) -> tuple[float, str, str] | None:
    """Parse "convert 100 usd to inr" / "100 dollars in rupees". Amount defaults to 1."""
    match = _CURRENCY_RE.search(text.lower())
    if not match:
        return None
    amount = float(match.group(1)) if match.group(1) else 1.0
    src = _CURRENCY_ALIASES.get(match.group(2), match.group(2)).upper()
    dst = _CURRENCY_ALIASES.get(match.group(3), match.group(3)).upper()
    return amount, src, dst


def format_currency(amount: float, src: str, dst: str, rates: dict, lang: str = "en") -> str | None:
    """Format a conversion from an open.er-api.com rates dict. None if unknown."""
    rate = rates.get(dst.upper())
    if rate is None:
        return None
    converted = amount * rate
    if lang == "hi":
        return f"{amount:g} {src.upper()}, {converted:,.2f} {dst.upper()} के बराबर है।"
    return f"{amount:g} {src.upper()} is {converted:,.2f} {dst.upper()}."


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


def parse_news_rss(xml_text: str, limit: int = 5) -> list[str]:
    """Return up to ``limit`` headlines from an RSS feed."""
    try:
        root = ET.fromstring(xml_text)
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


def translate_hindi(query: str) -> str:
    """Replace whole Roman-Hindi words with the English Peter understands."""
    def _swap(match):
        return HINDI_WORDS.get(match.group(0), match.group(0))

    return _HINDI_WORD_RE.sub(_swap, query)


def translate_bhojpuri(query: str) -> str:
    """Replace Roman-Bhojpuri words (and the "ka haal ba" greeting) with
    the English words Peter understands."""
    low = query.lower()
    for phrase, english in _BHOJPURI_PHRASES.items():
        low = low.replace(phrase, english)

    def _swap(match):
        return BHOJPURI_WORDS.get(match.group(0), match.group(0))

    return _HINDI_WORD_RE.sub(_swap, low)


def transliterate_devanagari(query: str) -> str:
    """Map known Devanagari words to the Roman-Hindi Peter understands."""
    def _swap(match):
        return DEVANAGARI_WORDS.get(match.group(0), match.group(0))

    return _DEVANAGARI_WORD_RE.sub(_swap, query)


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


def parse_duckduckgo_response(data) -> str | None:
    """Pick an answer from a DuckDuckGo instant-answer reply."""
    if not isinstance(data, dict):
        return None
    abstract = (data.get("AbstractText") or "").strip()
    if abstract:
        return abstract
    for topic in data.get("RelatedTopics") or []:
        if isinstance(topic, dict):
            text = (topic.get("Text") or "").strip()
            if text:
                return text
            for sub in topic.get("Topics") or []:
                text = (sub.get("Text") or "").strip()
                if text:
                    return text
    for result in data.get("Results") or []:
        text = (result.get("Text") or "").strip()
        if text:
            return text
    return None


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


def format_speed(bytes_downloaded: int, seconds: float) -> str | None:
    """Bytes + seconds -> "12.34 Mbps". None when the timing is invalid."""
    if seconds <= 0 or bytes_downloaded < 0:
        return None
    mbps = bytes_downloaded * 8 / seconds / 1_000_000
    return f"{mbps:.2f} Mbps"


def parse_ping_output(text: str) -> float | None:
    """Extract the latency in ms from ping output. None when not found."""
    match = _PING_RE.search(text or "")
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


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


def parse_wifi_connectioninfo(data) -> str | None:
    """SSID from a termux-wifi-connectioninfo JSON reply."""
    if not isinstance(data, dict):
        return None
    ssid = data.get("ssid")
    return ssid if isinstance(ssid, str) and ssid else None


def parse_alarm_time(text: str, now: datetime.datetime | None = None) -> tuple[int, int] | None:
    """Parse "set alarm 7 am" / "alarm 7:30 pm" / "alarm 7 baje" -> (hour, minute).

    Without am/pm the next occurrence is used. Returns None when no
    time is found.
    """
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
    elif meridiem == "baje" and hour > 12:
        return None
    if hour > 23 or minute > 59:
        return None
    return hour, minute


def parse_pnr_status(data: dict) -> dict | None:
    """Normalise a RailwayAPI v2 PNR response (same as peter/train.py)."""
    if not isinstance(data, dict):
        return None
    if data.get("response_code") not in (200, "200", None):
        if data.get("response_code") is not None:
            return None
    pnr = str(data.get("pnr") or "")
    if not PNR_RE.fullmatch(pnr):
        return None
    train = data.get("train") or {}
    from_station = data.get("from_station") or {}
    to_station = data.get("to_station") or {}
    passengers = []
    for entry in data.get("passengers") or []:
        if not isinstance(entry, dict):
            continue
        passengers.append(
            {
                "booking": str(entry.get("booking_status") or ""),
                "current": str(entry.get("current_status") or ""),
            }
        )
    return {
        "pnr": pnr,
        "train_name": str(train.get("name") or ""),
        "train_no": str(train.get("number") or ""),
        "from": str(from_station.get("name") or from_station.get("code") or ""),
        "to": str(to_station.get("name") or to_station.get("code") or ""),
        "doj": str(data.get("doj") or ""),
        "chart_prepared": bool(data.get("chart_prepared", False)),
        "passengers": passengers,
    }


def parse_live_status(data: dict) -> dict | None:
    """Normalise a RailwayAPI v2 live-running-status response."""
    if not isinstance(data, dict):
        return None
    if data.get("response_code") not in (200, "200", None):
        if data.get("response_code") is not None:
            return None
    train = data.get("train") or {}
    train_no = str(train.get("number") or data.get("train_number") or "")
    if not train_no:
        return None
    position = str(data.get("position") or "")
    current = data.get("current_station") or {}
    return {
        "train_name": str(train.get("name") or ""),
        "train_no": train_no,
        "position": position,
        "current_station": str(current.get("name") or current.get("code") or ""),
    }


def format_question(question: dict, number: int, total: int,
                    lang: str = "en") -> str:
    """One spoken question with its options."""
    letters = "abcd"
    options = " ".join(
        f"{letters[i]}: {opt}" for i, opt in enumerate(question["options"])
    )
    return msg(
        "quiz_question", lang, number=number, total=total,
        question=question["q"], options=options,
    )


def parse_emergency_contact(text: str) -> tuple[str, str] | None:
    """Parse "emergency contact mom 1111111111" -> ("mom", "1111111111")."""
    low = (text or "").strip().lower()
    match = _SOS_NUMBER_RE.search(low)
    if not match:
        return None
    number = re.sub(r"[\s\-]", "", match.group(1))
    name = low[: match.start()] + " " + low[match.end():]
    for word in ("emergency contact", "emergency", "contact", "set", "save"):
        name = name.replace(word, " ")
    name = " ".join(name.split()).strip(" .")
    if not name or not re.fullmatch(r"\+?\d{10,15}", number):
        return None
    return name, number


def _parse_yt_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_channel_stats(data: dict) -> dict | None:
    """Normalise a YouTube channels.list response.

    Returns {"title", "subscribers", "views", "videos"} (counts are
    None when YouTube hides them) or None when the payload is unusable.
    """
    if not isinstance(data, dict):
        return None
    items = data.get("items") or []
    if not items or not isinstance(items[0], dict):
        return None
    item = items[0]
    statistics = item.get("statistics") or {}
    snippet = item.get("snippet") or {}
    return {
        "title": str(snippet.get("title") or ""),
        "subscribers": _parse_yt_int(statistics.get("subscriberCount")),
        "views": _parse_yt_int(statistics.get("viewCount")),
        "videos": _parse_yt_int(statistics.get("videoCount")),
    }


def parse_message_headers(raw: bytes) -> dict:
    """{"from", "subject", "date"} from a raw RFC822 header block."""
    message = email.message_from_bytes(raw)
    sender = _decode_header(str(message.get("From", "")))
    sender = email.utils.parseaddr(sender)[1] or sender
    return {
        "from": sender,
        "subject": _decode_header(str(message.get("Subject", ""))),
        "date": str(message.get("Date", "")),
    }


def parse_contact_call(query: str) -> str | None:
    """Name out of "call mom" / "phone mummy" / "mom ko call karo".

    The call words are stripped wherever they sit, so both "call mom"
    and the Hindi word order "mom ko call karo" give "mom". Returns
    None when the query is a bare number (handled by the number
    dialler) or has no name at all.
    """
    text = (query or "").strip().lower()
    for word in ("call", "phone", "dial", "karo", "kar do", "ko", "please", "to"):
        text = re.sub(rf"\b{re.escape(word)}\b", " ", text)
    name = " ".join(text.split()).strip(" .")
    if not name or name.replace("+", "").replace(" ", "").isdigit():
        return None
    return name


def parse_sms_inbox(text: str) -> list[dict]:
    """Messages from ``termux-sms-inbox`` JSON output, newest first.

    Each entry keeps only address, date and body. Returns [] when the
    output is not a JSON list.
    """
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    messages = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        messages.append(
            {
                "address": str(entry.get("address", "")).strip(),
                "date": entry.get("date", 0),
                "read": entry.get("read", 1),
                "body": str(entry.get("body", "")),
            }
        )
    try:
        messages.sort(key=lambda m: float(m.get("date") or 0), reverse=True)
    except (TypeError, ValueError):
        pass
    return messages


def parse_command_body(body: bytes) -> str:
    """Parse a POST /command body. Returns the command text.

    Raises ValueError with a short message for a body that is not
    JSON, is not an object, has a missing/empty ``"text"`` field, or
    a ``"text"`` over :data:`MAX_COMMAND_LENGTH`. Mirrors
    ``peter/dashboard.py`` on the laptop.
    """
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("body is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("body must be a JSON object")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError('missing or empty "text"')
    text = text.strip()
    if len(text) > MAX_COMMAND_LENGTH:
        raise ValueError("text is too long")
    return text


def _timer_fired(ctx, label: str) -> None:
    ctx._last_fired = {"kind": "timer", "text": label}
    ctx.say(ctx._msg("timer_finished", label=label))


#: Leading articles dropped from habit names (PETER 6.0 Phase 8)
#: — the Android mirror of ``peter.habits.normalize_habit_name``:
#: "add a habit reading" used to store "a reading" and answer
#: "Habit added: a reading." The article is part of the command
#: phrasing, not the habit's name. English a/an/the plus Hinglish/
#: Hindi "ek"/"एक". Only a leading run is dropped, so "read a book"
#: keeps its inner "a" and "anxiety" (one word) is untouched.
_LEADING_ARTICLES = frozenset({"a", "an", "the", "ek", "एक"})


def normalize_habit_name(name: str | None) -> str:
    """Habit name as stored and displayed: lowercased, stripped,
    with any leading article(s) dropped.

    The one place the rule lives on this side: the capture parsers
    below and the storage functions in ``pa_commands.py`` all use
    it, so the stored name and every reply naming it always agree.
    """
    words = (name or "").strip().lower().split()
    while words and words[0] in _LEADING_ARTICLES:
        words.pop(0)
    return " ".join(words)


def _parse_habit_name(query: str) -> str:
    """Habit name from "habit exercise add karo" -> "exercise".

    A leading article is part of the command phrasing, not the
    name: "habit a reading add karo" -> "reading" (see
    ``normalize_habit_name`` above) — the stored name and the
    "Habit added: ..." reply must agree.
    """
    text = query
    for word in ("habit", "aadat", "add karo", "track karo", "shuru karo", "add", "karo", "start"):
        text = text.replace(word, " ")
    return normalize_habit_name(" ".join(text.split()))


def _parse_habit_done_name(query: str) -> str:
    """Habit name from "aaj exercise ho gaya" -> "exercise".

    Same article rule as :func:`_parse_habit_name`: "aaj a reading
    ho gaya" must resolve to the stored "reading".
    """
    text = query
    for word in ("aaj", "today", "ho gaya", "ho gya", "done", "ho"):
        text = text.replace(word, " ")
    return normalize_habit_name(" ".join(text.split()))


def ocr_translate(ctx, query):
    """Translate the last OCR text (MyMemory, no key).

    Called from translate() — "translate it" / "translate karo" hit
    the translate handler first, so this is a plain function, not a
    @command. "translate karo" is the phone wording from the task.
    """
    text = getattr(ctx, "_last_ocr_text", None)
    if not text:
        ctx.say(ctx._msg("ocr_translate_no_text"))
        return
    has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in text)
    src, dst = ("hi", "en") if has_devanagari else ("en", "hi")
    try:
        with urllib.request.urlopen(
            "https://api.mymemory.translated.net/get?q="
            f"{quote_plus(text[:500])}&langpair={src}|{dst}",
            timeout=10,
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        translated = parse_mymemory_response(data)
    except (OSError, ValueError, KeyError, TypeError):
        ctx.say(ctx._msg("translate_fail"))
        return
    if not translated:
        ctx.say(ctx._msg("translate_fail"))
        return
    ctx.say(ctx._msg("ocr_translated", text=translated))
