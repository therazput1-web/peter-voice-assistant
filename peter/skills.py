"""Command handlers ("skills").

Each handler is registered with the words that trigger it and receives the
running :class:`~peter.assistant.Assistant` plus the recognised query.
Handlers speak through ``ctx.say`` and ask follow-ups through ``ctx.ask``,
so the same code works in voice mode and in ``--text`` mode.

To add a new skill, write a function and decorate it with ``@command`` —
no other file needs to change.
"""

from __future__ import annotations

import datetime
import json
import logging
import os
import random
import subprocess
import threading
import urllib.request
import webbrowser
from urllib.parse import quote_plus

from .features import (
    HISTORY_FILE,
    LANG_CODES,
    MEMORY_FILE,
    SCHEDULES_FILE,
    TIMETABLE_FILE,
    answer_from_memory,
    build_directions_url,
    classes_today,
    convert_units,
    find_file_by_name,
    find_music_file,
    format_currency,
    format_date_bhojpuri,
    format_date_hindi,
    format_duration,
    format_help,
    format_speed,
    format_time_bhojpuri,
    format_time_hindi,
    load_json_file,
    load_timetable,
    open_file,
    parse_alarm_time,
    parse_brightness,
    parse_currency_command,
    parse_dictionary_response,
    parse_mymemory_response,
    parse_netsh_wlan,
    parse_news_rss,
    parse_ping_output,
    parse_remember,
    parse_schedule,
    parse_timer,
    parse_translate_command,
    parse_unit_command,
    parse_window_command,
    random_quote,
    read_history,
    recall_memory,
    save_json_file,
    search_notes,
    seconds_until_alarm,
)
from .alarms import ALARMS_FILE, add_daily_alarm, cancel_alarm, list_alarms
from .contacts import CONTACTS_FILE, find_contacts, load_contacts, parse_contact_call
from .deadlines import (
    DEADLINES_FILE,
    parse_date,
    parse_deadline,
    upcoming_deadlines,
)
from .diary import build_diary
from .expenses import (
    EXPENSES_FILE,
    add_expense,
    delete_expense,
    expense_summary,
    expenses_month,
    expenses_on,
    parse_expense,
    total,
)
from .gemini import load_api_key
from .gmail import GmailClient, load_creds as load_gmail_creds
from .habits import (
    HABITS_FILE,
    add_habit,
    list_habits,
    mark_done,
    normalize_habit_name,
    streaks_all,
)
from .knowledge import answer_about_user, short_bio
from .ocr import find_image_file, latest_photo, ocr_image, tesseract_available
from .sos import SOS_FILE, parse_emergency_contact, save_emergency_contact
from .strings import daypart
from .sync import DEFAULT_SYNC_FILE, export_sync_file, import_sync_file
from .train import (
    PNR_RE,
    TRAIN_NO_RE,
    fetch_live_status,
    fetch_pnr_status,
    load_my_train,
    load_train_key,
    pnr_reply_lines,
    save_my_train,
)
from .utils import extract_topic
from .youtube_stats import CHANNEL_ID, fetch_channel_stats
from .youtube_stats import load_api_key as load_youtube_api_key

# NOTE (v3.4.0, fast startup): the heavy modules — hotword (numpy +
# onnxruntime), piper_tts, voiceprint (numpy) — are NOT imported here.
# They are imported inside the functions that use them, so starting
# Peter stays fast until a voice feature is actually switched on.

log = logging.getLogger(__name__)


def _note(ctx, topic: str | None = None, city: str | None = None) -> None:
    """Record the topic/city in the session context (v3.4.0 multi-turn).

    The real Assistant always has ``.context``; test fakes may not —
    a missing context must never break a skill.
    """
    context = getattr(ctx, "context", None)
    if context is None:
        return
    if topic:
        context.note_topic(topic)
    if city:
        context.note_city(city)

# Command registry lives in skill_registry (moved verbatim, P6 item 130).
# COMMANDS / find_handler / list_commands are re-exported (``as`` form)
# so ``skills.COMMANDS`` etc. keep working for assistants, extras and tests.
from .skill_registry import COMMANDS as COMMANDS
from .skill_registry import StopAssistant as StopAssistant
from .skill_registry import command, find_handler as find_handler, list_commands


# ------------------------------------------------------------- small talk

@command(["your name", "who are you", "about yourself", "kaun ho", "apna naam", "tu kaun"], "Introduce Peter")
def introduce(ctx, query):
    bio = short_bio(ctx.knowledge)
    text = ctx.t(
        "introduce", assistant=ctx.config.assistant_name, name=ctx.config.display_name
    )
    if bio:
        text += f" {bio}"
    ctx.say(text)


@command(["thank you", "thanks"], "Say you are welcome")
def thanks(ctx, query):
    ctx.say(ctx.t("thanks"))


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
    memory = load_json_file(os.path.join(ctx.project_root, MEMORY_FILE))
    if isinstance(memory, dict):
        taught = answer_from_memory(query, memory, ctx.lang)
        if taught:
            ctx.say(taught)
            return
    ctx.say(ctx.t("dont_know_about_user"))


# ------------------------------------------------------------- timers, news, converters
# Registered BEFORE the time & date section on purpose: "set a timer"
# contains the word "time", so the timer handler must win over tell_time.

ACTIVE_TIMERS: list[dict] = []


def _timer_fired(ctx, label: str) -> None:
    ctx._last_fired = {"kind": "timer", "text": label}
    ctx.say(ctx.t("timer_finished", label=label))


@command(["set a timer", "set timer", "timer for", "timer"], "Set a timer (spoken alert when it fires)")
def set_timer(ctx, query):
    seconds = parse_timer(query)
    if not seconds:
        ctx.say(ctx.t("timer_how_long"))
        return
    label = format_duration(seconds, ctx.lang)
    timer = threading.Timer(seconds, _timer_fired, args=(ctx, label))
    timer.daemon = True  # never block exiting the program
    timer.start()
    ACTIVE_TIMERS.append({"label": label, "seconds": seconds})
    ctx.say(ctx.t("timer_set", label=label))


ACTIVE_ALARMS: list[dict] = []


def _alarm_fired(ctx, time_label: str) -> None:
    ctx._last_fired = {"kind": "alarm", "text": time_label}
    ctx.say(ctx.t("alarm_fired", time=time_label))


@command(["set an alarm", "set alarm", "alarm for", "alarm"], "Set an alarm for a clock time (spoken alert when it fires)")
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
        ctx.say(ctx.t("alarm_how"))
        return
    hour, minute = parsed
    delay = seconds_until_alarm(hour, minute)
    label = f"{hour:02d}:{minute:02d}"
    timer = threading.Timer(delay, _alarm_fired, args=(ctx, label))
    timer.daemon = True  # never block exiting the program
    timer.start()
    ACTIVE_ALARMS.append({"time": label, "seconds": delay})
    ctx.say(ctx.t("alarm_set", time=label))


def _alarm_add_daily(ctx, query):
    """Create a daily recurring alarm (v3.4.0)."""
    parsed = parse_alarm_time(query)
    if not parsed:
        ctx.say(ctx.t("alarm_daily_how"))
        return
    hour, minute = parsed
    label = query
    # Strip the time itself first ("7 baje" / "07:30"), then the trigger
    # words — but keep words like "subah"/"sham": they are the label.
    import re as _re

    label = _re.sub(r"\d{1,2}(:\d{2})?\s*(baje)?", " ", label)
    for word in ("roz", "every day", "daily", "har roz", "pratidin", "alarm", "set"):
        label = label.replace(word, " ")
    label = " ".join(label.split())
    entry = add_daily_alarm(os.path.join(ctx.project_root, ALARMS_FILE), hour, minute, label)
    if entry is None:
        ctx.say(ctx.t("alarm_daily_how"))
        return
    ctx.say(ctx.t("alarm_daily_set", time=entry["time"]))


def _alarm_list(ctx, query):
    """List daily recurring alarms (v3.4.0)."""
    alarms = list_alarms(os.path.join(ctx.project_root, ALARMS_FILE))
    if not alarms:
        ctx.say(ctx.t("alarm_daily_empty"))
        return
    items = ", ".join(
        f"{a.get('time')}" + (f" ({a.get('label')})" if a.get("label") else "")
        for a in alarms
    )
    ctx.say(ctx.t("alarm_daily_list", items=items))


def _alarm_cancel(ctx, query):
    """Cancel a daily recurring alarm by time (v3.4.0)."""
    parsed = parse_alarm_time(query)
    if not parsed:
        ctx.say(ctx.t("alarm_daily_how"))
        return
    hour, minute = parsed
    time_label = f"{hour:02d}:{minute:02d}"
    if cancel_alarm(os.path.join(ctx.project_root, ALARMS_FILE), hour, minute):
        ctx.say(ctx.t("alarm_daily_cancelled", time=time_label))
    else:
        ctx.say(ctx.t("alarm_daily_none", time=time_label))


@command(["news", "headlines"], "Latest news headlines (Google News RSS, no key)")
def news(ctx, query):
    try:
        req = urllib.request.Request(
            "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:  # nosec B310 -- fixed https URL literal
            titles = parse_news_rss(resp.read().decode("utf-8", "replace"))
    except (OSError, ValueError):
        ctx.say(ctx.t("news_fail"))
        return
    if not titles:
        ctx.say(ctx.t("news_empty"))
        return
    _note(ctx, topic="news")
    ctx.say(ctx.t("news_headlines", titles=" ".join(titles)))


#: Unit words (length / weight / temperature) for the convert
#: disambiguation guard below. Mirrors the tables in
#: :mod:`peter.features`; kept here so the guard does not reach
#: into private module state.
_UNIT_WORDS = frozenset({
    "mm", "millimetre", "millimetres", "millimeter", "millimeters",
    "cm", "centimetre", "centimetres", "centimeter", "centimeters",
    "m", "metre", "metres", "meter", "meters",
    "km", "kilometre", "kilometres", "kilometer", "kilometers",
    "inch", "inches", "foot", "feet", "ft",
    "yard", "yards", "yd", "mile", "miles", "mi",
    "mg", "milligram", "milligrams", "g", "gram", "grams", "gm",
    "kg", "kilogram", "kilograms", "oz", "ounce", "ounces",
    "lb", "lbs", "pound", "pounds",
    "celsius", "fahrenheit", "kelvin",
})


def _looks_like_misspelled_unit(word: str) -> bool:
    """True when ``word`` is a near-miss of a real unit word.

    Only words of 4+ letters count, and only when they are NOT
    already a unit: "usd"/"inr" (3 letters) and exact units
    ("pounds", "meters") fall through to the currency path exactly
    as before. A near-miss uses the router's fuzzy acceptance (same
    first letter, edit distance <= 2, same Soundex) — "myles" is a
    misspelled "miles", not currency MYL.
    """
    word = (word or "").lower()
    if len(word) < 4 or word in _UNIT_WORDS:
        return False
    from .router import correction_candidates

    return bool(correction_candidates(word, vocabulary=_UNIT_WORDS))


@command(["convert"], "Convert units or currency (e.g. convert 5 km to miles, convert 100 usd to inr)")
def convert(ctx, query):
    parsed = parse_unit_command(query)
    if parsed is not None:
        value, src, dst = parsed
        result = convert_units(value, src, dst)
        if result is not None:
            ctx.say(ctx.t("convert_result", value=f"{value:g}", src=src, result=f"{result:,.2f}", dst=dst))
            return
        # Unit-vs-currency disambiguation (PETER 5.0 Phase 3 task
        # 3.3): when either side is a near-miss of a real unit
        # ("myles" for "miles"), this is a misspelled unit
        # conversion, not a currency pair — do not fall through to
        # the currency path, which would read the fragments as
        # currency codes ("MYL", "MIL") and ask the network for a
        # rate that cannot exist (mp26/mp27). The fuzzy normaliser
        # upstream normally fixes the spelling first; this guard is
        # the second line of defence for anything that reaches the
        # handler un-normalised.
        if _looks_like_misspelled_unit(src) or _looks_like_misspelled_unit(dst):
            ctx.say(ctx.t("convert_cannot", src=parsed[1], dst=parsed[2]))
            return
        # The unit pattern is loose ("100 usd to inr" parses as
        # units) — when the pair is not convertible, fall through
        # to the currency path below instead of giving up here.
        # When that fails too, the "cannot convert" reply is said
        # there, so unknown units keep their old message.
    currency = parse_currency_command(query)
    if currency is None:
        if parsed is not None:
            ctx.say(ctx.t("convert_cannot", src=parsed[1], dst=parsed[2]))
            return
        ctx.say(ctx.t("convert_how"))
        return
    amount, src, dst = currency
    try:
        with urllib.request.urlopen(  # nosec B310 -- fixed https host; path is a regex-validated currency code
            f"https://open.er-api.com/v6/latest/{src}", timeout=10
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        # An error payload is a dict without "rates"; a non-dict
        # payload is not usable either — both mean "no rate", not a
        # crash (format_currency handles the shape from here).
        rates = data.get("rates") if isinstance(data, dict) else None
        text = format_currency(amount, src, dst, rates, ctx.lang)
    except (OSError, ValueError, KeyError, TypeError):
        ctx.say(ctx.t("convert_unreachable"))
        return
    if text is None:
        ctx.say(ctx.t("convert_no_rate", dst=dst))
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
        with urllib.request.urlopen(  # nosec B310 -- fixed https host; word is URL-encoded
            f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote_plus(word)}",
            timeout=10,
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        definition = parse_dictionary_response(data)
    except (OSError, ValueError, KeyError, TypeError):
        ctx.say(ctx.t("dictionary_fail", word=word))
        return
    if not definition:
        ctx.say(ctx.t("dictionary_none", word=word))
        return
    ctx.say(ctx.t("dictionary_result", word=word, definition=definition))


@command(["motivate me", "quote", "inspire", "motivation"], "A motivational quote")
def quote(ctx, query):
    ctx.say(random_quote(ctx.lang))


@command(["open file", "open folder", "find file"], "Open a file by name (Desktop, Documents, Downloads)")
def open_file_by_name(ctx, query):
    name = extract_topic(query, "open file", "open folder", "find file").strip()
    if not name:
        name = ctx.ask("Which file should I open?").strip()
    if not name:
        return
    path = find_file_by_name(name)
    if not path:
        ctx.say(ctx.t("open_file_not_found", name=name))
        return
    if open_file(path):
        ctx.say(ctx.t("opening", name=os.path.basename(path)))
    else:
        ctx.say(ctx.t("open_file_failed", path=path))


# ------------------------------------------------------------- memory, help, history, schedules

@command(["remember that", "remember my", "remember the"], "Teach Peter a fact about you")
def remember(ctx, query):
    parsed = parse_remember(query)
    if not parsed:
        ctx.say(ctx.t("remember_how"))
        return
    key, value = parsed
    path = os.path.join(ctx.project_root, MEMORY_FILE)
    memory = load_json_file(path)
    if not isinstance(memory, dict):
        memory = {}
    memory[key] = value
    if save_json_file(path, memory):
        label = key[3:] if key.startswith("my ") else key
        ctx.say(ctx.t("remember_saved", label=label, value=value))
    else:
        ctx.say(ctx.t("remember_failed"))


@command(["what do you remember", "what did i tell you", "recall"], "Recall what Peter was taught")
def recall(ctx, query):
    memory = load_json_file(os.path.join(ctx.project_root, MEMORY_FILE))
    if not isinstance(memory, dict):
        memory = {}
    ctx.say(recall_memory(memory, ctx.lang))


@command(["what can you do", "help", "show commands", "list commands"], "List everything Peter can do")
def help_command(ctx, query):
    ctx.say(format_help(list_commands(), ctx.lang))


@command(["show my history", "my history", "show history"], "Show recent commands")
def show_history(ctx, query):
    entries = read_history(os.path.join(ctx.project_root, HISTORY_FILE))
    if not entries:
        ctx.say(ctx.t("history_empty"))
        return
    lines = [
        f"{entry.get('time', '?')}: {entry.get('command', '')}"
        for entry in entries
        if isinstance(entry, dict)
    ]
    if not lines:
        ctx.say(ctx.t("history_empty"))
        return
    ctx.say(ctx.t("history_list", items="; ".join(lines)))


@command(["remind me every day"], "Set a daily reminder (fires while Peter runs)")
def schedule_reminder(ctx, query):
    parsed = parse_schedule(query)
    if not parsed:
        ctx.say(ctx.t("reminder_how"))
        return
    when, task = parsed
    path = os.path.join(ctx.project_root, SCHEDULES_FILE)
    schedules = load_json_file(path)
    if not isinstance(schedules, list):
        schedules = []
    schedules.append({"time": when, "task": task, "last_fired": ""})
    if save_json_file(path, schedules):
        ctx.say(ctx.t("reminder_saved", when=when, task=task))
    else:
        ctx.say(ctx.t("reminder_save_failed"))


@command(["show my reminders", "list my reminders", "my reminders"], "List daily reminders")
def list_reminders(ctx, query):
    schedules = load_json_file(os.path.join(ctx.project_root, SCHEDULES_FILE))
    if not isinstance(schedules, list) or not schedules:
        ctx.say(ctx.t("reminders_empty"))
        return
    lines = [f"{entry.get('time')} — {entry.get('task')}" for entry in schedules]
    ctx.say(ctx.t("reminders_list", items="; ".join(lines)))


# ------------------------------------------------------------- speed, brightness, windows

def _measure_ping() -> float | None:
    import platform

    flag = "-n" if platform.system() == "Windows" else "-c"
    try:
        result = subprocess.run(
            ["ping", flag, "1", "8.8.8.8"],
            capture_output=True, text=True, timeout=10,
        )
        return parse_ping_output(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        log.debug("ping probe failed", exc_info=True)
        return None


# Download sources for the speed test, tried in order. Cloudflare's
# __down endpoint 403s this VM (and intermittently resets the
# connection) — see Phase 18 rw34 diagnosis — so a second public
# 1 MB file host is the fallback; the first success wins.
_SPEED_TEST_URLS = (
    "https://speed.cloudflare.com/__down?bytes=1000000",
    "https://proof.ovh.net/files/1Mb.dat",
)


@command(["check my internet speed", "internet speed", "speed test"], "Measure download speed + ping (no key)")
def speed_test(ctx, query):
    import time

    data = None
    seconds = None
    for url in _SPEED_TEST_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.0"})
            start = time.monotonic()
            with urllib.request.urlopen(req, timeout=15) as resp:  # nosec B310 -- fixed https URL literals
                data = resp.read()
            seconds = time.monotonic() - start
            break
        except (OSError, ValueError, TypeError, ZeroDivisionError):
            # HTTPError subclasses URLError -> OSError and
            # RemoteDisconnected subclasses ConnectionResetError ->
            # OSError, so the observed Cloudflare 403 / reset modes
            # land here and the fallback is tried.
            log.debug("speed-test fetch failed for %s", url, exc_info=True)
    if data is None or seconds is None:
        ctx.say(ctx.t("speed_fail"))
        return
    speed = format_speed(len(data), seconds)
    if speed is None:
        ctx.say(ctx.t("speed_fail"))
        return
    text = ctx.t("speed_result", speed=speed)
    ping = _measure_ping()
    if ping is not None:
        text += ctx.t("speed_ping", ping=f"{ping:g}")
    ctx.say(text)


@command(["brightness"], "Change screen brightness (Windows only)")
def brightness(ctx, query):
    try:
        import screen_brightness_control as sbc
    except ImportError:
        ctx.say(ctx.t("brightness_needs_pkg"))
        return
    try:
        current_list = sbc.get_brightness()
        current = current_list[0] if current_list else None
    except (OSError, RuntimeError, ValueError, IndexError):
        current = None
    except Exception:  # noqa: BLE001 - DELIBERATE broad: sbc raises NoValidDisplayError (a non-stdlib type under sbc.ScreenBrightnessError) when no display exists, e.g. headless CI without xrandr/ddcutil; no stdlib tuple covers that failure mode
        ctx.say(ctx.t("brightness_unavailable"))
        return
    target = parse_brightness(query, current)
    if target is None:
        ctx.say(ctx.t("brightness_how"))
        return
    try:
        sbc.set_brightness(target)
        ctx.say(ctx.t("brightness_set", target=target))
    except (OSError, RuntimeError, ValueError):
        ctx.say(ctx.t("brightness_fail"))
    except Exception:  # noqa: BLE001 - DELIBERATE broad: same NoValidDisplayError mode as get_brightness
        ctx.say(ctx.t("brightness_unavailable"))


@command(["minimise window", "minimize window", "switch to", "close window"], "Manage windows (Windows only)")
def window_command(ctx, query):
    parsed = parse_window_command(query)
    if parsed is None:
        ctx.say(ctx.t("window_how"))
        return
    action, app = parsed
    try:
        import pygetwindow as gw
    except (ImportError, NotImplementedError):
        # pygetwindow raises NotImplementedError (not ImportError)
        # at import time on Linux, so the ImportError-only catch
        # let it escape to the generic handler error.
        ctx.say(ctx.t("window_unavailable"))
        return
    try:
        if action == "minimise":
            window = gw.getActiveWindow()
            if window is None:
                ctx.say(ctx.t("window_not_found"))
                return
            window.minimize()
            ctx.say(ctx.t("window_minimised"))
        elif action == "close":
            window = gw.getActiveWindow()
            if window is None:
                ctx.say(ctx.t("window_not_found"))
                return
            window.close()
            ctx.say(ctx.t("window_closed"))
        else:  # switch
            if not app:
                ctx.say(ctx.t("window_switch_which"))
                return
            matches = [w for w in gw.getAllWindows() if app.lower() in w.title.lower()]
            if not matches:
                ctx.say(ctx.t("window_app_not_found", app=app))
                return
            matches[0].activate()
            ctx.say(ctx.t("window_switched", title=matches[0].title))
    except Exception:  # noqa: BLE001 - DELIBERATE broad: pygetwindow/pywin32 raise pywintypes.error, a non-stdlib type not importable on Linux; no stdlib tuple covers the real failure mode
        ctx.say(ctx.t("window_fail"))


# ------------------------------------------------------------- directions, translate, cricket, wifi

@command(["directions to", "directions"], "Google Maps directions to a place")
def directions(ctx, query):
    place = extract_topic(query, "directions to", "directions").strip()
    if not place:
        place = ctx.ask("Directions to where?").strip()
    if not place:
        return
    webbrowser.open(build_directions_url(place))
    ctx.say(ctx.t("directions_opening", place=place))


@command(["translate"], "Translate text (MyMemory, no key)")
def translate(ctx, query):
    parsed = parse_translate_command(query)
    if parsed is None:
        ctx.say(ctx.t("translate_how"))
        return
    text, lang_name = parsed
    code = LANG_CODES.get(lang_name)
    if code is None:
        ctx.say(ctx.t("translate_unknown_lang", language=lang_name))
        return
    try:
        url = (
            "https://api.mymemory.translated.net/get"
            f"?q={quote_plus(text)}&langpair=en|{code}"
        )
        with urllib.request.urlopen(url, timeout=10) as resp:  # nosec B310 -- fixed https host; lang code from a fixed dict, text URL-encoded
            data = json.loads(resp.read().decode("utf-8"))
        translated = parse_mymemory_response(data)
    except (OSError, ValueError, KeyError, TypeError):
        ctx.say(ctx.t("translate_unreachable"))
        return
    if translated is None:
        ctx.say(ctx.t("translate_busy"))
        return
    ctx.say(ctx.t("translate_result", language=lang_name, text=translated))


@command(["cricket score", "cricket"], "Live cricket scores (Cricinfo RSS, no key)")
def cricket(ctx, query):
    try:
        req = urllib.request.Request(
            "https://static.cricinfo.com/rss/livescores.xml",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:  # nosec B310 -- fixed https URL literal
            titles = parse_news_rss(resp.read().decode("utf-8", "replace"), limit=3)
    except (OSError, ValueError):
        ctx.say(ctx.t("cricket_fail"))
        return
    if not titles:
        ctx.say(ctx.t("cricket_empty"))
        return
    ctx.say(ctx.t("cricket_scores", titles=" ".join(titles)))


@command(["which wifi", "wifi am i on", "wifi status"], "Which Wi-Fi network you are on (Windows)")
def wifi_status(ctx, query):
    if os.name != "nt":
        ctx.say(ctx.t("wifi_needs_windows"))
        return
    try:
        result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True, text=True, timeout=10,
        )
        info = parse_netsh_wlan(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        ctx.say(ctx.t("wifi_fail"))
        return
    if info is None:
        ctx.say(ctx.t("wifi_not_connected"))
        return
    text = ctx.t("wifi_on", ssid=info["ssid"])
    if info.get("signal"):
        text += ctx.t("wifi_signal", signal=info["signal"])
    ctx.say(text)


# ------------------------------------------------------------- voice, notes search, dashboard

@command(["change your voice", "change voice", "next voice"], "Switch to another installed voice")
def change_voice(ctx, query):
    if ctx.speaker is None:
        ctx.say(ctx.t("voice_needs_mode"))
        return
    name = ctx.speaker.cycle_voice()
    if name:
        ctx.say(ctx.t("voice_changed", name=name))
    else:
        ctx.say(ctx.t("voice_change_failed"))


@command(["find in my notes", "search my notes", "search notes"], "Search your notes")
def search_my_notes(ctx, query):
    word = extract_topic(query, "find in my notes", "search my notes", "search notes").strip()
    if not word:
        word = ctx.ask("What should I search for in your notes?").strip()
    if not word:
        return
    matches = search_notes(os.path.join(ctx.project_root, "notes.txt"), word)
    if not matches:
        ctx.say(ctx.t("notes_not_found", word=word))
        return
    shown = matches[-5:]
    ctx.say(ctx.t("notes_found", count=len(matches), word=word, items=" ".join(shown)))


# ------------------------------------------------------------- second brain (v3.5.0)

def _clean_brain_topic(topic: str) -> str:
    """Strip leftover question words from a notes question.

    "mere notes me dbms kya hai" arrives translated as
    "mere notes me dbms kya" — drop the trailing "kya"/"what is"
    and any leading "what is" so the index is searched for "dbms".
    """
    words = (topic or "").strip().split()
    fillers = {"kya", "what", "is", "hai", "hain", "batao", "tell", "me"}
    while words and words[0] in fillers:
        words.pop(0)
    while words and words[-1] in fillers:
        words.pop()
    return " ".join(words)


def _get_brain(ctx):
    """The second brain: the Assistant's lazy one, or a fresh index.

    Test fakes have no ``second_brain()`` — they get a plain index
    over the same project root instead.
    """
    accessor = getattr(ctx, "second_brain", None)
    if callable(accessor):
        return accessor()
    from .secondbrain import SecondBrain

    return SecondBrain(project_root=ctx.project_root)


def _get_llm(ctx):
    """The on-device LLM for second-brain answers, or None."""
    accessor = getattr(ctx, "llm", None)
    if callable(accessor):
        try:
            return accessor()
        except (ImportError, OSError, RuntimeError, ValueError):
            log.debug("LLM accessor failed", exc_info=True)
            return None
    return None


@command(["rebuild my notes", "reindex my notes", "rebuild notes", "reindex notes"],
         "Rebuild the second-brain index after adding files")
def rebuild_second_brain(ctx, query):
    brain = _get_brain(ctx)
    stats = brain.rebuild()
    if not stats.get("chunks"):
        from .secondbrain import DEFAULT_FILES_DIR

        ctx.say(ctx.t("brain_no_files", folder=DEFAULT_FILES_DIR))
        return
    ctx.say(
        ctx.t(
            "brain_indexed",
            chunks=stats["chunks"],
            files=stats["files"],
        )
    )
    if stats.get("scanned_pdf"):
        ctx.say(
            ctx.t("brain_scanned_pdf", files=", ".join(stats["scanned_pdf"]))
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
        topic = _clean_brain_topic(ctx.ask(ctx.t("brain_how")))
    if not topic:
        return
    brain = _get_brain(ctx)
    if not brain.is_indexed():
        brain.build()
    answer, sources = brain.answer(topic, llm=_get_llm(ctx))
    # PETER 6.0 Phase 17 (rw14): surface the model time spent inside
    # answer() on the context. Assistant.handle() resets _last_llm_ms
    # to 0.0 and the benchmark reads it after handle() returns, so a
    # notes question the model answers is now reported with its real
    # llm_ms instead of 0.0. Observability only: no reply, routing
    # or timing behaviour changes. (When the extractive path ran,
    # last_llm_ms is 0.0 and nothing is set.)
    try:
        llm_ms = float(getattr(brain, "last_llm_ms", 0.0) or 0.0)
    except (TypeError, ValueError):
        llm_ms = 0.0
    if llm_ms:
        try:
            ctx._last_llm_ms = llm_ms
        except (AttributeError, TypeError):
            pass
    if answer is None:
        ctx.say(ctx.t("brain_empty", topic=topic))
        return
    ctx.say(ctx.t("brain_found", sources=", ".join(sources), answer=answer))


# ------------------------------------------------------------- routine learning + data (v3.6.0, A9)

_WIPE_CONFIRM_PHRASES = (
    "yes, delete everything",
    "yes delete everything",
    "confirm delete everything",
)


@command(
    ["learn my routine", "learn my routines", "seekh meri routine"],
    "Opt in to routine learning from your command history",
)
def learn_my_routine(ctx, query):
    """Opt in + build the patterns from history.json (local only)."""
    from .routine import (
        ROUTINE_LEARNING_FILE,
        ROUTINE_PATTERNS_FILE,
        format_patterns,
        learn_routines,
        save_patterns,
        set_learning_opt_in,
    )

    root = ctx.project_root
    set_learning_opt_in(os.path.join(root, ROUTINE_LEARNING_FILE), True)
    history = load_json_file(os.path.join(root, HISTORY_FILE))
    patterns = learn_routines(history if isinstance(history, list) else [])
    if not patterns:
        ctx.say(ctx.t("routine_no_history"))
        return
    save_patterns(os.path.join(root, ROUTINE_PATTERNS_FILE), patterns)
    ctx.say(ctx.t("routine_learned", patterns=format_patterns(patterns)))


@command(
    ["what have you learned about my routine",
     "what did you learn about my routine", "my routine patterns"],
    "Show the routine patterns Peter learned",
)
def show_routine(ctx, query):
    """Read the learned patterns back (or say none exist yet)."""
    from .routine import ROUTINE_PATTERNS_FILE, format_patterns, load_patterns

    patterns = load_patterns(os.path.join(ctx.project_root, ROUTINE_PATTERNS_FILE))
    if not patterns:
        ctx.say(ctx.t("routine_none"))
        return
    ctx.say(ctx.t("routine_patterns", patterns=format_patterns(patterns)))


@command(
    ["forget my routine", "forget my routines", "bhool jao meri routine"],
    "Delete the learned routine patterns",
)
def forget_routine(ctx, query):
    """Delete patterns + opt-out. The history itself is untouched."""
    from .routine import ROUTINE_LEARNING_FILE, ROUTINE_PATTERNS_FILE

    root = ctx.project_root
    for name in (ROUTINE_PATTERNS_FILE, ROUTINE_LEARNING_FILE):
        try:
            os.remove(os.path.join(root, name))
        except OSError:
            pass
    ctx.say(ctx.t("routine_forgotten"))


@command(
    ["what data do you keep", "what do you keep about me",
     "what data do you have about me"],
    "List the local files Peter keeps about you",
)
def data_kept(ctx, query):
    """The data inventory: file + what it holds, only what exists."""
    from .routine import data_inventory

    items = [
        f"{entry['file']} ({entry['holds']})"
        for entry in data_inventory(ctx.project_root)
        if entry["exists"]
    ]
    if not items:
        ctx.say(ctx.t("wipe_nothing"))
        return
    ctx.say(ctx.t("data_kept", items="; ".join(items)))


@command(
    ["delete everything you know about me", "delete all my data",
     "forget everything about me"],
    "Delete everything Peter knows about you (asks twice)",
)
def delete_everything(ctx, query):
    """First half of the double-confirmed wipe: arm it, do not delete."""
    ctx._pending_wipe = True  # noqa: SLF001 - the confirm step reads it
    ctx._pending_wipe_delete_backup = False  # noqa: SLF001
    ctx.say(ctx.t("wipe_confirm"))


@command(
    ["delete everything including the backup",
     "delete everything and the backup"],
    "Delete everything Peter knows about you, backup included (asks twice)",
)
def delete_everything_with_backup(ctx, query):
    """First half of the full wipe: arm it WITH backup deletion.

    PETER 6.0 Phase 1, G6: the only way the backup is deleted is
    this explicit user choice — the default wipe keeps it.
    """
    ctx._pending_wipe = True  # noqa: SLF001 - the confirm step reads it
    ctx._pending_wipe_delete_backup = True  # noqa: SLF001
    ctx.say(ctx.t("wipe_confirm_backup"))


@command(
    ["yes, delete everything", "yes delete everything",
     "confirm delete everything"],
    "Confirm deleting everything Peter knows about you",
)
def confirm_delete_everything(ctx, query):
    """Second half: wipe only when the first half armed it."""
    if not getattr(ctx, "_pending_wipe", False):
        # "yes, delete everything" with nothing armed is not a wipe.
        ctx.say(ctx.t("wipe_confirm"))
        ctx._pending_wipe = True  # noqa: SLF001 - arming for the next yes
        return
    from .audit import record_wipe
    from .routine import wipe_data_detailed

    # PETER 5.0 Section 10, item 10.25: audit the wipe BEFORE it
    # runs — the wipe deletes ``peter.db``, so a row written after
    # it would not exist. The pre-wipe backup taken inside
    # ``wipe_data`` snapshots the store (and this row with it), so
    # the record survives in the backup. A fake context (tests)
    # has no store, so this is a no-op there.
    record_wipe(getattr(ctx, "store", None))
    delete_backup = bool(getattr(ctx, "_pending_wipe_delete_backup", False))
    ctx._pending_wipe = False  # noqa: SLF001
    ctx._pending_wipe_delete_backup = False  # noqa: SLF001
    # PETER 6.0 Phase 1, G6: use the detailed wipe so the user is
    # WARNED when a plaintext backup survives (naming its path),
    # or told the backup is gone when they asked for a full wipe.
    # There is no wipe CLI; this voice surface is the wipe surface.
    result = wipe_data_detailed(ctx.project_root,
                                delete_backup=delete_backup)
    deleted = result["deleted"]
    if not deleted:
        ctx.say(ctx.t("wipe_nothing"))
        return
    ctx.say(ctx.t("wipe_done", deleted=", ".join(deleted)))
    if result.get("backup_deleted"):
        ctx.say(ctx.t("wipe_backup_deleted"))
    elif result.get("warning"):
        ctx.say(ctx.t("wipe_backup_warning", path=result["backup_path"]))


@command(["stop talking", "be quiet", "quiet"], "Stop Peter mid-sentence")
def stop_talking(ctx, query):
    from .speech import request_stop_speaking

    request_stop_speaking()
    ctx.say(ctx.t("stop_talking"))


@command(["show dashboard", "open dashboard", "open hud", "show hud"], "Open the HUD dashboard window")
def dashboard(ctx, query):
    from . import hud

    if hud.show_hud(ctx):
        ctx.say(ctx.t("dashboard_open"))
    else:
        ctx.say(ctx.t("dashboard_fail"))


# ------------------------------------------------------------- time & date

@command(["time"], "Tell the current time")
def tell_time(ctx, query):
    now = datetime.datetime.now()
    if ctx.lang == "hi":
        ctx.say(ctx.t("time_is", time=format_time_hindi(now)))
    elif ctx.lang == "bho":
        ctx.say(ctx.t("time_is", time=format_time_bhojpuri(now)))
    else:
        ctx.say(ctx.t("time_is", time=now.strftime("%I:%M %p")))


@command(["date", "day is it", "din"], "Tell today's date")
def tell_date(ctx, query):
    now = datetime.datetime.now()
    if ctx.lang == "hi":
        ctx.say(ctx.t("date_is", date=format_date_hindi(now)))
    elif ctx.lang == "bho":
        ctx.say(ctx.t("date_is", date=format_date_bhojpuri(now)))
    else:
        ctx.say(ctx.t("date_is", date=now.strftime("%A, %d %B %Y")))


# ------------------------------------------------------------- web

SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "whatsapp": "https://web.whatsapp.com",
    "github": "https://github.com",
    "linkedin": "https://www.linkedin.com",
    "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com",
    "chatgpt": "https://chat.openai.com",
    "gemini": "https://gemini.google.com",
}

APPS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "paint": "mspaint.exe",
    "chrome": "chrome.exe",
    "wordpad": "write.exe",
}


@command(["open"], "Open a website or app")
def open_something(ctx, query):
    # Named sites first (PETER 6.0 Phase 2, F7): the shared
    # allow-list in browser_automation resolves "open twitter" /
    # "open maps" / "open google maps" / "open youtube music" /
    # "open reddit" — and, being longest-first, "google maps" wins
    # over the plain "google" entry below ("open google maps" used
    # to open Google and say "Opening google."). Anything unlisted
    # still falls through to the graceful open_unknown reply.
    from .tools.browser_automation import match_named_site

    named = match_named_site(query)
    if named is not None:
        display, url = named
        webbrowser.open(url)
        ctx.say(ctx.t("opening", name=display))
        return
    for name, url in SITES.items():
        if name in query:
            webbrowser.open(url)
            ctx.say(ctx.t("opening", name=name))
            return
    for name, exe in APPS.items():
        if name in query:
            try:
                subprocess.Popen(exe)
                ctx.say(ctx.t("opening", name=name))
            except (OSError, ValueError):
                ctx.say(ctx.t("open_failed", name=name))
            return
    ctx.say(ctx.t("open_unknown"))


@command(["search"], "Google search")
def search_web(ctx, query):
    topic = extract_topic(query, "search", "for")
    if not topic:
        topic = ctx.ask("What should I search for?")
    if topic:
        webbrowser.open(f"https://www.google.com/search?q={quote_plus(topic)}")
        ctx.say(ctx.t("search_google", topic=topic))


@command(["play"], "Play something on YouTube (or from ~/Music if it is there)")
def play(ctx, query):
    song = extract_topic(query, "play")
    if not song:
        song = ctx.ask("What should I play?")
    if not song:
        return
    music = find_music_file(song, os.path.expanduser("~/Music"))
    if music:
        if open_file(music):
            ctx.say(ctx.t("play_music", song=song))
        else:
            ctx.say(ctx.t("play_music_failed", file=os.path.basename(music)))
        return
    webbrowser.open(
        f"https://www.youtube.com/results?search_query={quote_plus(song)}"
    )
    ctx.say(ctx.t("play_youtube", song=song))


def _wiki_summary(topic: str, sentences: int = 2, timeout: float = 15) -> str | None:
    """``wikipedia.summary`` with a hard timeout.

    The ``wikipedia`` package issues its HTTP requests with no
    timeout of its own, so a stalled lookup would hang Peter's
    command loop forever. The call runs in a worker thread and is
    abandoned after ``timeout`` seconds — the daemon thread may
    finish in the background, but Peter moves on to the web fallback.
    Returns None on timeout, on any error, or on an empty summary.
    """
    import threading

    import wikipedia

    box: dict = {}

    # wikipedia's own errors live in wikipedia.exceptions, but a stub
    # module (tests install a bare fake) may not expose that submodule
    # — resolve it once, and fall back to the stdlib tuple alone.
    try:
        from wikipedia.exceptions import WikipediaException

        _wiki_errors: tuple = (WikipediaException,)
    except ImportError:
        _wiki_errors = ()
    _summary_errors = _wiki_errors + (OSError, ValueError, RuntimeError)

    def _run() -> None:
        try:
            box["text"] = wikipedia.summary(topic, sentences=sentences)
        except _summary_errors as exc:
            box["error"] = exc

    worker = threading.Thread(target=_run, daemon=True)
    worker.start()
    worker.join(timeout=timeout)
    if worker.is_alive() or "error" in box:
        return None
    text = (box.get("text") or "").strip()
    return text or None


@command(["wikipedia", "who is", "what is", "who wrote", "who was"], "Look something up on Wikipedia")
def wiki(ctx, query):
    topic = extract_topic(query, "wikipedia", "who is", "what is")
    if not topic:
        topic = ctx.ask("What should I look up on Wikipedia?")
    if not topic:
        return
    _note(ctx, topic=topic)
    try:
        import wikipedia  # noqa: F401 - presence check; summary runs via _wiki_summary

        summary = _wiki_summary(topic, sentences=2)
        if summary:
            ctx.say(summary)
            return
    except (ImportError, OSError, RuntimeError, ValueError):
        log.debug("Wikipedia lookup failed; falling back to web",
                  exc_info=True)
    # Wikipedia is not installed, found nothing, or timed out — ask
    # the web instead.
    if hasattr(ctx, "_ask_web") and ctx._ask_web(query):
        return
    ctx.say(ctx.t("wiki_not_found", topic=topic))


#: Words that can never be a city name, dropped from the weather
#: handler's extracted "city" before it is looked up. A weather
#: question with no city ("mausam kaisa hawa" — how is the weather)
#: leaves only these behind, so Peter asks which city instead of
#: asking wttr.in for "how hawa". Deliberately NOT in here:
#: possessive particles ("ka"/"ke"/"ki") — "delhi ka" must keep
#: working exactly as before.
_WEATHER_NON_CITY_WORDS = frozenset({
    # Question / copula / filler words (English, Hindi, Bhojpuri).
    "how", "what", "kya", "kaisa", "kaisi", "kaise", "kaisan",
    "kab", "kahan", "kaun", "kitna", "kitne", "kitni",
    "hai", "hain", "ba", "is", "batao", "batawa", "like",
    # "like" is the comparative in "what is the weather like today" —
    # never a place (a cleaned residue "like" was being looked up as
    # a city and answered with fake weather).
    # Articles / postpositions left over after the trigger words
    # are stripped ("what is the weather in chennai" -> "chennai").
    "the", "in", "me", "mein",
    # Weather nouns and time words — the topic, not a place.
    "hawa", "mausam", "weather", "baarish", "barish", "garmi",
    "sardi", "thand", "dhoop", "badal", "rain", "wind", "cloud",
    "cloudy", "sunny", "hot", "cold",
    "aaj", "today", "kal", "tomorrow", "abhi", "now",
})


def _clean_weather_city(city: str) -> str:
    """Drop non-city words from an extracted weather city.

    Whole words only, so "Howrah" keeps its "how" and "Hawa"
    (a name) would keep its letters — only the exact words above
    are removed. Returns "" when nothing city-like remains.
    """
    return " ".join(
        word for word in (city or "").lower().split()
        if word not in _WEATHER_NON_CITY_WORDS
    )


@command(["weather"], "Current weather for a city (no API key needed)")
def weather(ctx, query):
    city = _clean_weather_city(
        extract_topic(query, "weather in", "weather", "of"))
    if not city:
        city = _clean_weather_city(ctx.config.default_city)
    if not city:
        ctx.say(ctx.t("weather_which_city"))
        return
    _note(ctx, topic=city, city=city)
    try:
        import requests

        resp = requests.get(
            f"https://wttr.in/{quote_plus(city)}?format=%C+%t", timeout=10
        )
        if resp.ok and resp.text.strip():
            ctx.say(ctx.t("weather_is", city=city, condition=resp.text.strip()))
        else:
            ctx.say(ctx.t("weather_fail", city=city))
    except (ImportError, OSError, ValueError):
        ctx.say(ctx.t("weather_unreachable"))


# ------------------------------------------------------------- fun & notes

@command(["joke", "make me laugh", "say something funny"],
          "Tell a joke")
def joke(ctx, query):
    try:
        import pyjokes

        ctx.say(pyjokes.get_joke())
    except ImportError:
        ctx.say(ctx.t("jokes_not_installed"))


#: Short original Hindi micro-stories (PETER 6.0 Phase 16, P4):
#: the Devanagari story request had no local content anywhere in
#: the repo and fell through to the LLM. ``random.choice`` rotates
#: them, the same fresh-each-time shape as ``random_quote``.
_STORIES = (
    "एक छोटे गाँव में एक लड़का रहता था, जिसका नाम मोहन था। "
    "उसने अपने घर के पीछे एक आम का बीज बोया और हर दिन उसे पानी दिया। "
    "सालों बाद जब पेड़ पर आम आए, तो पूरा गाँव उसके धैर्य की कहानी सुनाने लगा।",
    "एक छोटी चिड़िया बारिश से डरती थी और कभी उड़ने की कोशिश नहीं करती थी। "
    "एक दिन तेज़ हवा ने उसे घोंसले से गिरा दिया, और डर के मारे उसने पंख फड़फड़ाए। "
    "तब उसे पता चला कि वह उड़ सकती है — बस उसे एक बार कोशिश करनी थी।",
    "दो दोस्तों, राधा और सीमा, की पतंग एक दिन पेड़ में अटक गई। "
    "दोनों ने हार नहीं मानी और एक लंबी लकड़ी से उसे धीरे-धीरे नीचे उतारा। "
    "उस दिन उन्होंने सीखा कि मुश्किल काम भी दोस्ती से आसान हो जाता है।",
)


@command(["tell me a story"], "Tell a short story")
def story(ctx, query):
    # Full phrase trigger, NOT bare "story": bare "story" is a
    # substring of "history", and rw30 "show my history" must keep
    # reaching the history handler.
    ctx.say(random.choice(_STORIES))


@command(["take a note", "note"], "Save a note with date and time")
def take_note(ctx, query):
    # v3.4.0: "5 minute baad phir yaad dilana" becomes "phir note
    # dilana" after translation, so it lands here — it is a snooze,
    # not a note.
    if "snooze" in query or "phir note" in query or "baad phir" in query:
        return _snooze(ctx, query)
    # "yaad" becomes "note" in translation, so a deadline/exam spoken
    # as "... yaad rakhna" lands here — hand it to the right skill.
    if "assignment" in query or "deadline" in query:
        if parse_deadline(query):
            return deadline_add(ctx, query)
    if "exam" in query and parse_date(query) is not None:
        return exam_set(ctx, query)
    text = extract_topic(query, "take a note", "note")
    if not text:
        text = ctx.ask("What should I write down?")
    if not text:
        return
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    notes_path = os.path.join(ctx.project_root, "notes.txt")
    with open(notes_path, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {text}\n")
    ctx.say(ctx.t("note_saved"))


# ------------------------------------------------------------- system (Windows)

@command(["screenshot"], "Save a screenshot")
def screenshot(ctx, query):
    try:
        import pyautogui
    except ImportError:
        ctx.say(ctx.t("screenshot_not_installed"))
        return
    folder = os.path.join(ctx.project_root, "screenshots")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(
        folder, datetime.datetime.now().strftime("screenshot-%Y%m%d-%H%M%S.png")
    )
    pyautogui.screenshot(path)
    ctx.say(ctx.t("screenshot_saved"))


@command(["volume", "mute"], "Change the volume (up / down / mute)")
def volume(ctx, query):
    # "mute" is a keyword (not just a branch word): it keeps the
    # fuzzy normaliser from rewriting "mute" -> "mode", so the
    # mute branch below actually sees "mute" in the query.
    try:
        import pyautogui
    except Exception:
        # ImportError when pyautogui is absent, but also non-import
        # errors on headless machines (no DISPLAY / no X server):
        # either way the volume feature cannot run here.
        ctx.say(ctx.t("volume_not_installed"))
        return
    try:
        if "mute" in query:
            pyautogui.press("volumemute")
            ctx.say(ctx.t("volume_muted"))
        elif "up" in query:
            for _ in range(5):
                pyautogui.press("volumeup")
            ctx.say(ctx.t("volume_up"))
        elif "down" in query:
            for _ in range(5):
                pyautogui.press("volumedown")
            ctx.say(ctx.t("volume_down"))
    except Exception:
        # pyautogui imported but the key press failed (e.g. no
        # display server): answer honestly instead of letting the
        # generic error handler reply "something went wrong".
        ctx.say(ctx.t("volume_unavailable"))


@command(["lock"], "Lock the screen")
def lock(ctx, query):
    # Windows only; subprocess with an explicit argv (no shell).
    import subprocess

    subprocess.run(
        ["rundll32.exe", "user32.dll,LockWorkStation"], check=False
    )
    ctx.say(ctx.t("locking"))


@command(["system status", "battery"], "Battery, CPU and memory status")
def system_status(ctx, query):
    # v3.4.0: "battery saver ..." lives here — "battery" is this
    # skill's keyword, so it wins the routing for that phrase.
    if "saver" in query:
        return _battery_saver_command(ctx, query)
    try:
        import psutil
    except ImportError:
        ctx.say(ctx.t("system_needs_psutil"))
        return
    battery = psutil.sensors_battery()
    parts = []
    if battery is not None:
        parts.append(f"battery is at {round(battery.percent)} percent")
        if battery.power_plugged:
            parts.append("and charging")
    parts.append(f"CPU usage is {round(psutil.cpu_percent(interval=1))} percent")
    mem = psutil.virtual_memory()
    parts.append(f"memory usage is {round(mem.percent)} percent")
    disk = psutil.disk_usage("/")
    parts.append(f"disk usage is {round(disk.percent)} percent")
    ctx.say(ctx.t("system_status", parts=", ".join(parts)))


@command(["my ip", "ip address"], "Speak the public IP address")
def public_ip(ctx, query):
    try:
        import requests

        ip = requests.get("https://api.ipify.org", timeout=5).text.strip()
        if not ip:
            raise ValueError("empty IP reply")
        ctx.say(ctx.t("ip_is", ip=ip))
    except (ImportError, OSError, ValueError):
        ctx.say(ctx.t("ip_fail"))


@command(["restart"], "Restart the laptop (asks first)")
def restart(ctx, query):
    _power(ctx, restart=True)


@command(["shutdown", "shut down", "switch off"], "Shut the laptop down (asks first)")
def shutdown(ctx, query):
    _power(ctx, restart=False)


def _power(ctx, restart: bool):
    action = "restart" if restart else "shut down"
    answer = ctx.ask(
        ctx.t("power_confirm", action=action)
    ).lower().strip()
    if answer in ("yes", "confirm", "sure", "yes sure"):
        ctx.say(ctx.t("power_doing", action=action, name=ctx.config.display_name))
        import subprocess
        import time

        time.sleep(1)
        # Windows only; subprocess with an explicit argv (no shell).
        subprocess.run(
            ["shutdown", "/r", "/t", "5"] if restart else ["shutdown", "/s", "/t", "5"],
            check=False,
        )
        raise StopAssistant()
    ctx.say(ctx.t("power_cancelled"))


# ------------------------------------------------------------- greeting
# Registered last on purpose: "hello" appears inside other commands
# ("play hello", "open file hello.txt"), so specific skills must win.

@command(
    ["hello", "hi peter", "hey peter", "good evening", "good afternoon"],
    "Greet Peter",
)
def hello(ctx, query):
    part = daypart(datetime.datetime.now().hour, ctx.lang)
    ctx.say(ctx.t("hello", part=part, name=ctx.config.display_name))


# ------------------------------------------------------------- exit

@command(["stop", "bye", "good night", "goodnight"], "Exit Peter")
def stop(ctx, query):
    # "study stop" / "padhai band" (translated to "padhai stop") must
    # stop the focus timer, not exit Peter.
    if "study" in query or "padhai" in query:
        return study_stop(ctx, query)
    # v3.4.0: "nudges band karo" (translated to "nudges stop") only
    # switches the nudges off — it must not exit Peter.
    if "nudge" in query:
        return _nudges_toggle(ctx, query)
    # PETER 5.0 Phase 3 task 3.3: exit only as a whole command.
    # "stop" stays a legacy keyword (after the router gate drops the
    # stop tool for "study stop" / "nudges stop", the legacy path is
    # how those reach the special cases above), but "quit" and
    # "exit" were removed: find_handler matches substrings, so they
    # fired on content — "I quit my job", "exit interview", even
    # "meaning of ubiquitous" ("quit" inside "ubiquitous"). Bare
    # "quit" / "exit" are owned by the confidence router, gated by
    # router.is_exit_command. Anything else that reaches here
    # ("stop the music") is a "stop X" request, not an exit — say
    # so instead of shutting Peter down.
    from .router import is_exit_command

    if not is_exit_command(query):
        ctx.say(ctx.t("unknown"))
        return
    ctx.say(ctx.t("goodbye", name=ctx.config.display_name))
    raise StopAssistant()


# ------------------------------------------------------------- v3.2.0
# Good-morning routine + briefing, Gemini opt-in, offline mode, sync.
# No keyword overlap with the greeting/exit handlers above, so order
# here does not matter ("good morning" contains none of their words).

def _fetch_news_titles(limit: int = 3) -> list[str]:
    """Top news headlines, or [] when the feed is unreachable."""
    try:
        req = urllib.request.Request(
            "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:  # nosec B310 -- fixed https URL literal
            return parse_news_rss(resp.read().decode("utf-8", "replace"), limit=limit)
    except (OSError, ValueError):
        log.debug("news titles fetch failed", exc_info=True)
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
        log.debug("weather text fetch failed", exc_info=True)
        return None
    return None


def _briefing_parts(ctx) -> dict:
    """Time, weather, news, reminders, classes and deadlines for a briefing."""
    now = datetime.datetime.now()
    if ctx.lang == "hi":
        time_str = format_time_hindi(now)
        date_str = format_date_hindi(now)
    elif ctx.lang == "bho":
        time_str = format_time_bhojpuri(now)
        date_str = format_date_bhojpuri(now)
    else:
        time_str = now.strftime("%I:%M %p")
        date_str = now.strftime("%A, %d %B %Y")
    city = ctx.config.default_city
    weather = _fetch_weather_text(city) if city else None
    weather_part = (
        ctx.t("briefing_weather", city=city, condition=weather)
        if weather
        else (ctx.t("briefing_weather_fail") if city else "")
    )
    titles = _fetch_news_titles(limit=3)
    news_part = (
        ctx.t("briefing_news", titles=" ".join(titles))
        if titles
        else ctx.t("briefing_news_fail")
    )
    schedules = load_json_file(os.path.join(ctx.project_root, SCHEDULES_FILE))
    if isinstance(schedules, list) and schedules:
        items = "; ".join(
            f"{entry.get('time')} — {entry.get('task')}" for entry in schedules
        )
        reminders_part = ctx.t("briefing_reminders", items=items)
    else:
        reminders_part = ctx.t("briefing_no_reminders")
    timetable = load_timetable(os.path.join(ctx.project_root, TIMETABLE_FILE))
    if not timetable:
        classes_part = ctx.t("briefing_timetable_empty")
    else:
        classes = classes_today(timetable)
        if classes:
            classes_part = ctx.t(
                "briefing_classes", items=", ".join(
                    f"{entry['time']} {entry['subject']}" for entry in classes
                )
            )
        else:
            classes_part = ctx.t("briefing_no_classes")
    # v3.3.0: upcoming assignment deadlines + exam in the briefing.
    deadlines = upcoming_deadlines(
        os.path.join(ctx.project_root, DEADLINES_FILE),
        store=getattr(ctx, "store", None),
    )
    if deadlines:
        items = "; ".join(
            f"{d.get('subject')} ({d.get('date')})" for d in deadlines
        )
        deadlines_part = ctx.t("briefing_deadlines", items=items)
    else:
        deadlines_part = ctx.t("briefing_no_deadlines")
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
    ctx.say(ctx.t("good_morning", name=ctx.config.display_name, **parts))


@command(["morning briefing", "briefing", "my briefing", "aaj ka plan"], "Morning briefing: time, weather, news, reminders, classes")
def morning_briefing(ctx, query):
    parts = _briefing_parts(ctx)
    ctx.say(ctx.t("briefing", name=ctx.config.display_name, **parts))


@command(["timetable", "my timetable", "what is on my timetable today"],
         "What is on the timetable today")
def timetable_today(ctx, query):
    """Today's classes from timetable.json — real stored data only.

    PETER 6.0 Phase 7 (rw11): "what is on my timetable today" used
    to reach ``tell_time`` (the legacy matcher is substring-based,
    so "time" fires inside "timetable") and the answer was the clock,
    not the timetable. The longer trigger phrase wins in
    ``find_handler``, so this owns the timetable form. When nothing
    is stored the reply says so honestly instead of inventing
    classes; a stored timetable with no class today says that too.
    """
    timetable = load_timetable(os.path.join(ctx.project_root, TIMETABLE_FILE))
    if not timetable:
        ctx.say(ctx.t("briefing_timetable_empty"))
        return
    classes = classes_today(timetable)
    if not classes:
        ctx.say(ctx.t("timetable_none_today"))
        return
    items = ", ".join(
        f"{entry['time']} {entry['subject']}" for entry in classes
    )
    ctx.say(ctx.t("timetable_today", items=items))


@command(["gemini on", "turn gemini on", "enable gemini"], "Turn the optional Gemini AI fallback on (key stays on this device)")
def gemini_on(ctx, query):
    ctx.gemini_enabled = True
    if load_api_key(ctx.project_root) is None:
        ctx.say(ctx.t("gemini_no_key"))
        return
    ctx.say(ctx.t("gemini_on"))


@command(["gemini off", "turn gemini off", "disable gemini"], "Turn the Gemini AI fallback off")
def gemini_off(ctx, query):
    ctx.gemini_enabled = False
    ctx.say(ctx.t("gemini_off"))


@command(["llm on", "turn llm on", "on-device ai on", "ai brain on"],
         "Turn the on-device LLM brain on (model stays on this device)")
def llm_on(ctx, query):
    ctx.llm_enabled = True
    from .llm import LocalLLM

    llm = LocalLLM()
    if not llm.available():
        ctx.say(ctx.t("llm_no_model"))
        return
    ctx.say(ctx.t("llm_on"))


@command(["llm off", "turn llm off", "on-device ai off", "ai brain off"],
         "Turn the on-device LLM brain off")
def llm_off(ctx, query):
    ctx.llm_enabled = False
    ctx.say(ctx.t("llm_off"))


@command(["llm status", "ai brain status", "on-device ai status"],
         "Check whether the on-device LLM model is ready")
def llm_status(ctx, query):
    from .llm import LocalLLM

    llm = LocalLLM()
    model = llm.status().get("model_name") or "no model downloaded yet"
    if getattr(ctx, "llm_enabled", True):
        ctx.say(ctx.t("llm_status_on", model=model))
    else:
        ctx.say(ctx.t("llm_status_off", model=model))


@command(["offline mode on", "turn offline on", "go offline"], "Use on-device speech recognition (no internet needed for listening)")
def offline_on(ctx, query):
    recognizer = ctx.offline_recognizer()
    if recognizer is None or not recognizer.available():
        ctx.say(ctx.t("offline_no_model"))
        return
    ctx.offline = True
    ctx.say(ctx.t("offline_on"))


@command(["offline mode off", "turn offline off", "go online"], "Go back to Google speech recognition")
def offline_off(ctx, query):
    ctx.offline = False
    ctx.say(ctx.t("offline_off"))


@command(["sync export", "export sync"], "Save a sync file to move memory + reminders + expenses + deadlines to your phone (nothing uploaded)")
def sync_export(ctx, query):
    out_path = os.path.join(ctx.project_root, DEFAULT_SYNC_FILE)
    result = export_sync_file(
        ctx.project_root,
        os.path.join(ctx.project_root, MEMORY_FILE),
        os.path.join(ctx.project_root, SCHEDULES_FILE),
        None,
        out_path,
        expenses_path=os.path.join(ctx.project_root, EXPENSES_FILE),
        deadlines_path=os.path.join(ctx.project_root, DEADLINES_FILE),
        habits_path=os.path.join(ctx.project_root, HABITS_FILE),
        alarms_path=os.path.join(ctx.project_root, ALARMS_FILE),
    )
    if result:
        ctx.say(ctx.t("sync_exported", path=result))
    else:
        ctx.say(ctx.t("sync_failed"))


@command(["sync import", "import sync"], "Import a sync file moved from your phone (nothing uploaded)")
def sync_import(ctx, query):
    in_path = extract_topic(query, "sync import", "import sync").strip()
    if not in_path:
        in_path = os.path.join(ctx.project_root, DEFAULT_SYNC_FILE)
    counts = import_sync_file(
        os.path.join(ctx.project_root, MEMORY_FILE),
        os.path.join(ctx.project_root, SCHEDULES_FILE),
        None,
        in_path,
        expenses_path=os.path.join(ctx.project_root, EXPENSES_FILE),
        deadlines_path=os.path.join(ctx.project_root, DEADLINES_FILE),
        habits_path=os.path.join(ctx.project_root, HABITS_FILE),
        alarms_path=os.path.join(ctx.project_root, ALARMS_FILE),
    )
    if counts is None:
        ctx.say(ctx.t("sync_failed"))
        return
    ctx.say(
        ctx.t(
            "sync_imported",
            path=in_path,
            memory=counts["memory"],
            schedules=counts["schedules"],
        )
    )


# ============================================================ v3.3.0 ======
# Hotword model, did-you-mean (in assistant.handle), contacts, SMS,
# expenses, Bhojpuri, study mode + deadlines, Piper voice, web
# dashboard and speaker verification.
# ============================================================


def _require_pin(ctx) -> bool:
    """PIN gate for a sensitive skill handler (Phase 5.0, 6.2).

    The registry paths (agent loop + direct router) enforce the PIN
    gate before a handler runs, but a handler reached through the
    legacy ``skills.find_handler`` path bypasses them — the docs
    used to call that voiceprint-only. It is not any more: when the
    context is a real Assistant (it exposes ``pin_configured`` /
    ``pin_unlocked``) the PIN gate applies here too, fail closed —
    no PIN configured, or a locked session, refuses with the
    setup-wizard / unlock message and the handler does nothing. A
    context without PIN state (unit-test fakes, non-Assistant
    callers) has nothing to enforce against and is allowed through,
    exactly as before. A voice match is never consulted here.
    """
    configured = getattr(ctx, "pin_configured", None)
    if configured is None:
        return True
    if not configured:
        ctx.say(
            "No PIN is set. I cannot do that until a PIN is set — "
            "run the setup wizard (python main.py setup) and set a "
            "PIN, then unlock with it and try again."
        )
        return False
    if not getattr(ctx, "pin_unlocked", False):
        ctx.say(
            "This needs your PIN first. Unlock with your PIN, "
            "then try again."
        )
        return False
    return True


def _check_speaker(ctx) -> bool:
    """The voice check gate (True when no voiceprint is enrolled)."""
    check = getattr(ctx, "check_speaker", None)
    return check() if callable(check) else True


def _first_number(text: str):
    import re as _re

    match = _re.search(r"(\d+(?:\.\d{1,2})?)", text or "")
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


# ------------------------------------------------------------- language


def _set_language(ctx, lang: str) -> None:
    ctx.lang = lang
    code = {"en": "en-IN", "hi": "hi-IN", "bho": "bho-IN"}[lang]
    ctx.config.language = code
    # Bhojpuri has no Google recognition language; the Hindi one hears
    # Roman Bhojpuri well enough.
    ctx.config.recognition_language = "hi-IN" if lang == "bho" else ""
    ctx.say(ctx.t("lang_set", language=code))


@command(["bhojpuri", "speak bhojpuri", "bhojpuri mein bolo"], "Switch replies to Bhojpuri")
def switch_bhojpuri(ctx, query):
    _set_language(ctx, "bho")


@command(["speak hindi", "hindi mein bolo"], "Switch replies to Hindi")
def switch_hindi(ctx, query):
    _set_language(ctx, "hi")


@command(["speak english", "english mein bolo"], "Switch replies to English")
def switch_english(ctx, query):
    _set_language(ctx, "en")


# ------------------------------------------------------------- hotword


@command(["hotword on", "wake word on"], "Turn the Hey Peter wake word on")
def hotword_on(ctx, query):
    # Lazy import (v3.4.0 fast startup): hotword pulls in numpy +
    # onnxruntime, so it is only loaded when the wake word is used.
    from .hotword import HotwordDetector

    detector = HotwordDetector()
    if detector.available():
        ctx.wake_word = True
        ctx.say(ctx.t("hotword_on"))
    else:
        ctx.say(ctx.t("hotword_no_model"))


@command(["hotword off", "wake word off"], "Turn the Hey Peter wake word off")
def hotword_off(ctx, query):
    ctx.wake_word = False
    ctx.say(ctx.t("hotword_off"))


# ------------------------------------------------------------- contacts


@command(["call", "phone karo", "call karo", "ko call karo"], "Call a contact by name (laptop: shows the number)")
def call_contact(ctx, query):
    name = parse_contact_call(query)
    contacts = load_contacts(os.path.join(ctx.project_root, CONTACTS_FILE),
                             store=getattr(ctx, "store", None))
    if not contacts:
        ctx.say(ctx.t("contacts_empty"))
        return
    if not name:
        ctx.say(ctx.t("contacts_how"))
        return
    matches = find_contacts(name, contacts)
    if not matches:
        ctx.say(ctx.t("contact_no_contact", name=name))
        return
    if len(matches) > 1:
        names = ", ".join(str(m.get("name")) for m in matches)
        ctx.say(ctx.t("contact_which", names=names))
        return
    contact = matches[0]
    # Phase 5.0 item 6.2: PIN first (fail closed when no PIN is
    # configured), then the voice check. Either refusal reveals
    # nothing — the number is only spoken after both pass.
    if not _require_pin(ctx):
        return
    if not _check_speaker(ctx):
        return
    ctx.say(
        ctx.t(
            "contact_number_is",
            name=contact.get("name"),
            number=contact.get("number"),
        )
    )


# ------------------------------------------------------------- SMS (phone only)


@command(
    ["read my messages", "read my sms", "mere message", "my sms", "sms padho", "reply "],
    "Read or reply to SMS (phone only — the laptop has no SMS)",
)
def sms_laptop(ctx, query):
    ctx.say(ctx.t("sms_not_on_laptop"))


# ------------------------------------------------------------- expenses


#: Question words that turn an expense mention into a question
#: about what was spent ("kharcha kitna bhail" / "kitna kharcha
#: hua"), as opposed to an add ("kharcha 100 chai", which names an
#: amount instead).
_EXPENSE_QUESTION_WORDS = ("how much", "how many", "kitna", "kitne", "kitni")


def _is_expense_question(query: str) -> bool:
    """True for "how much did I spend" phrasings (no amount stated).

    The question names the expense topic plus a question word, and
    states no amount — so it is a report request, not an add. The
    "how much have i spent" phrase form ("kharcha kitna hua") is
    deliberately NOT caught: it carries no expense word, and the
    tuning set expects it to ask for the amount (rw22) — so this
    checks for the expense word itself, not "spent".
    """
    low = (query or "").lower()
    if "expense" not in low and "kharcha" not in low:
        return False
    if not any(word in low for word in _EXPENSE_QUESTION_WORDS):
        return False
    return parse_expense(low) is None


@command(["kharcha", "expense", "spent"], "Record or ask about expenses")
def expenses_handler(ctx, query):
    path = os.path.join(ctx.project_root, EXPENSES_FILE)
    if "delete" in query or "hatao" in query or "mitao" in query:
        amount = _first_number(query)
        if amount is None:
            ctx.say(ctx.t("expense_delete_how"))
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
            ctx.say(ctx.t("expense_not_found", amount=amount))
            return
        removed = delete_expense(path, index, store=getattr(ctx, "store", None))
        if removed is None:
            ctx.say(ctx.t("expense_not_found", amount=amount))
        else:
            ctx.say(
                ctx.t(
                    "expense_deleted",
                    amount=removed.get("amount", amount),
                    note=removed.get("note") or "",
                )
            )
        return
    if "aaj" in query or "today" in query:
        items = expenses_on(path, store=getattr(ctx, "store", None))
        ctx.say(ctx.t("expense_today", amount=total(items), count=len(items)))
        return
    if "mahine" in query or "month" in query:
        items = expenses_month(path, store=getattr(ctx, "store", None))
        ctx.say(ctx.t("expense_month", amount=total(items), count=len(items)))
        return
    if _is_expense_question(query):
        # "kharcha kitna bhail" (how much did I spend) is a report
        # request: answer with today's total instead of asking for
        # an amount (the add flow). No time scope was stated, so
        # today is the default — same as "aaj ka kharcha".
        items = expenses_on(path, store=getattr(ctx, "store", None))
        ctx.say(ctx.t("expense_today", amount=total(items), count=len(items)))
        return
    if "summary" in query:
        summary = expense_summary(path, store=getattr(ctx, "store", None))
        by_note = summary.get("by_note") or {}
        if not by_note:
            ctx.say(ctx.t("expense_empty"))
            return
        parts = ", ".join(
            f"{note}: {amt}"
            for note, amt in sorted(by_note.items(), key=lambda kv: -kv[1])[:5]
        )
        ctx.say(
            ctx.t(
                "expense_summary",
                amount=summary.get("month"),
                count=summary.get("month_count"),
                breakdown=parts,
            )
        )
        return
    if any(word in query for word in ("show", "list", "my expenses",
                                      "all expenses")):
        # PETER 6.0 Phase 7 (rw40): "show my expenses" is a list
        # request, not an add — it used to fall through to the
        # amount prompt. List what is recorded (most recent first,
        # capped at 5) with the total spent, or say honestly that
        # nothing is recorded yet. Runs after the delete / today /
        # month / question / summary branches above, so those scoped
        # forms keep their answers.
        entries = load_json_file(path)
        if not isinstance(entries, list):
            entries = []
        if not entries:
            ctx.say(ctx.t("expense_list_empty"))
            return
        amount = total(entries)
        items = ", ".join(
            f"{entry.get('note') or 'expense'}: {entry.get('amount')}"
            for entry in entries[-5:]
        )
        ctx.say(ctx.t("expense_list", amount=amount,
                      count=len(entries), items=items))
        return
    parsed = parse_expense(query)
    if parsed:
        amount, note = parsed
        note = note or ("kharcha" if ctx.lang in ("hi", "bho") else "expense")
        if add_expense(path, amount, note,
                      store=getattr(ctx, "store", None)) is not None:
            ctx.say(ctx.t("expense_saved", amount=amount, note=note))
        else:
            ctx.say(ctx.t("expense_how"))
        return
    ctx.say(ctx.t("expense_how"))


# Study + deadlines handlers live in skills_study (moved verbatim, P6 item 130).
# Re-exported (``as`` form) so ``skills.study_mode`` etc. keep working.
from . import skills_study  # noqa: F401,E402
from .skills_study import _study_break_done as _study_break_done
from .skills_study import _study_focus_done as _study_focus_done
from .skills_study import deadline_add as deadline_add
from .skills_study import deadline_list as deadline_list
from .skills_study import exam_countdown_handler as exam_countdown_handler
from .skills_study import exam_set as exam_set
from .skills_study import study_mode as study_mode
from .skills_study import study_stop as study_stop
from .skills_study import study_today as study_today


# ------------------------------------------------------------- Piper voice


@command(["piper voice", "use piper", "natural voice"], "Switch to the Piper Hindi voice")
def piper_on(ctx, query):
    # Lazy import (v3.4.0 fast startup): Piper loads its model files.
    from .piper_tts import PiperSpeaker

    speaker = PiperSpeaker(
        lang="hi" if ctx.lang in ("hi", "bho") else "en",
        project_root=ctx.project_root,
    )
    if not speaker.available():
        ctx.say(ctx.t("piper_no_model"))
        return
    ctx.config.tts_engine = "piper"
    ctx.say(ctx.t("piper_on"))


@command(["normal voice", "default voice"], "Switch back to the default voice")
def piper_off(ctx, query):
    ctx.config.tts_engine = "auto"
    ctx.say(ctx.t("piper_off"))


# ------------------------------------------------------------- web dashboard


@command(["dashboard on", "web dashboard", "peter dashboard"], "Open the local web dashboard")
def web_dashboard(ctx, query):
    starter = getattr(ctx, "start_web_dashboard", None)
    if starter is None:
        ctx.say(ctx.t("dashboard_web_open", url="http://127.0.0.1:8765"))
        return
    try:
        url = starter()
    except (OSError, RuntimeError, ValueError):
        ctx.say(ctx.t("dashboard_web_open", url="http://127.0.0.1:8765"))
        return
    ctx.say(ctx.t("dashboard_web_open", url=url))


# ------------------------------------------------------------- voice enrollment


@command(["meri awaaz seekho", "learn my voice", "remember my voice"], "Enroll your voice for speaker checks")
def voice_enroll(ctx, query):
    recorder = getattr(ctx, "record_voice_samples", None)
    if recorder is None:
        ctx.say(ctx.t("voice_enroll_start"))
        ctx.say(ctx.t("enroll_text_mode"))
        return
    ctx.say(ctx.t("voice_enroll_start"))
    samples = recorder(3)
    if len(samples) < 3:
        ctx.say(ctx.t("voice_enroll_failed"))
        return
    # Lazy import (v3.4.0 fast startup): voiceprint pulls in numpy.
    from .voiceprint import VOICEPRINT_FILE, Voiceprint, save_voiceprint

    vp = Voiceprint()
    if not vp.available():
        ctx.say(ctx.t("voice_no_model"))
        return
    embedding = vp.enroll(samples)
    if embedding is None:
        ctx.say(ctx.t("voice_enroll_failed"))
        return
    if save_voiceprint(
        os.path.join(ctx.project_root, VOICEPRINT_FILE), embedding
    ):
        ctx.say(ctx.t("voice_enroll_done"))
    else:
        ctx.say(ctx.t("voice_enroll_failed"))

# ============================================================ v3.4.0 ======
# Train status, quiz mode, photo OCR, emergency SOS, snooze +
# recurring alarms, habits + diary, proactive nudges, Telegram,
# YouTube stats, Gmail, fast startup (lazy heavy imports) and
# multi-turn conversation (handled in assistant.handle).
#
# Keyword-collision notes (checked against the handlers above):
# - "exam prep" is NOT a quiz keyword: the exam-date skill owns
#   "exam " and would win. Quiz uses "quiz" / "sawal poocho".
# - "nudges band karo" -> "nudges stop karo" hits stop(): stop()
#   delegates to _nudges_toggle. "battery saver" hits
#   system_status(): it delegates to _battery_saver_command.
# - "phir yaad dilana" -> "phir note dilana" hits take_note():
#   it delegates to _snooze. "roz ... alarm" / "mere alarm
#   dikhao" / "alarm band karo" hit set_alarm(): it delegates.
# - "emergency contact ..." must be registered before the bare
#   "emergency" handler below ("emergency" is a substring of it).
# - "habit list" must be registered before the bare "habit" add
#   handler for the same reason.
# ============================================================


# ------------------------------------------------------------- SOS


@command(["emergency contact"], "Save the emergency contact for SOS")
def sos_set_contact(ctx, query):
    parsed = parse_emergency_contact(query)
    if parsed is None:
        ctx.say(ctx.t("sos_contact_how"))
        return
    name, number = parsed
    if save_emergency_contact(
        os.path.join(ctx.project_root, SOS_FILE), name, number
    ):
        ctx.say(ctx.t("sos_contact_saved", name=name, number=number))
    else:
        ctx.say(ctx.t("sos_contact_how"))


@command(["emergency", "sos", "madad"], "Emergency SOS (phone: SMS + location to a saved contact)")
def sos_emergency(ctx, query):
    # The laptop has no SMS or GPS. The phone build sends the SMS
    # with the live location; this stays honest about that.
    ctx.say(ctx.t("sos_not_on_laptop"))


# ------------------------------------------------------------- habits


def _parse_habit_name(query: str) -> str:
    """Habit name from "habit exercise add karo" -> "exercise".

    A leading article is part of the command phrasing, not the
    name: "habit a reading add karo" -> "reading" (see
    ``habits.normalize_habit_name``) — the stored name and the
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


@command(["habit list", "meri habit", "my habits"], "List your habits and streaks")
def habits_list(ctx, query):
    path = os.path.join(ctx.project_root, HABITS_FILE)
    names = list_habits(path, store=getattr(ctx, "store", None))
    if not names:
        ctx.say(ctx.t("habit_list_empty"))
        return
    streaks = streaks_all(path, store=getattr(ctx, "store", None))
    items = ", ".join(
        f"{name} ({streaks.get(name, 0)}-day streak)" for name in names
    )
    ctx.say(ctx.t("habit_list", items=items))


@command(["streak", "meri streak"], "Show habit streaks")
def habits_streaks(ctx, query):
    streaks = streaks_all(os.path.join(ctx.project_root, HABITS_FILE),
                          store=getattr(ctx, "store", None))
    if not streaks:
        ctx.say(ctx.t("habit_list_empty"))
        return
    items = ", ".join(f"{name}: {days}" for name, days in streaks.items())
    ctx.say(ctx.t("habit_streaks", items=items))


@command(["ho gaya", "ho gya"], "Mark a habit done for today")
def habit_done(ctx, query):
    name = _parse_habit_done_name(query)
    if not name:
        name = normalize_habit_name(ctx.ask("Which habit is done?"))
    if not name:
        return
    result = mark_done(os.path.join(ctx.project_root, HABITS_FILE), name,
                       store=getattr(ctx, "store", None))
    if result is None:
        ctx.say(ctx.t("habit_unknown", name=name))
        return
    ctx.say(ctx.t("habit_done", name=name, streak=result))


@command(["habit", "aadat"], "Add a habit to track")
def habit_add(ctx, query):
    name = _parse_habit_name(query)
    if not name:
        name = normalize_habit_name(ctx.ask("Which habit should I add?"))
    if not name:
        return
    if add_habit(os.path.join(ctx.project_root, HABITS_FILE), name,
                store=getattr(ctx, "store", None)):
        ctx.say(ctx.t("habit_added", name=name))
    else:
        ctx.say(ctx.t("habit_exists", name=name))


# ------------------------------------------------------------- diary


@command(["diary", "din ka summary", "day summary", "aaj ka diary"], "Today's diary / day summary")
def diary_today(ctx, query):
    diary = build_diary(ctx.project_root, store=getattr(ctx, "store", None))
    # The diary has no per-part string keys by design: the parts are
    # plain fragments (mostly numbers and names), joined into the
    # diary_summary template.
    parts = []
    if diary["expense_count"]:
        total = diary["expenses_today"]
        total_text = f"{total:g}" if isinstance(total, (int, float)) else str(total)
        parts.append(f"kharcha ₹{total_text} ({diary['expense_count']})")
    if diary["pomodoros"]:
        parts.append(f"{diary['pomodoros']} pomodoro")
    if diary["habits_done"]:
        parts.append(f"habit: {', '.join(diary['habits_done'])}")
    if diary["reminders_fired"]:
        parts.append(f"{diary['reminders_fired']} reminder")
    if diary["deadlines_soon"]:
        items = ", ".join(
            f"{d.get('subject')} ({d.get('date')})" for d in diary["deadlines_soon"]
        )
        parts.append(f"deadline: {items}")
    if not parts:
        ctx.say(ctx.t("diary_empty"))
        return
    ctx.say(ctx.t("diary_summary", parts=", ".join(parts)))


# ------------------------------------------------------------- train


@command(["train", "pnr", "meri train", "my train"], "Train running status / PNR status (needs a provider API key)")
def train_status(ctx, query):
    # Save first: "my train pnr 1234567890" / "my train 14006" need no key.
    pnr_match = PNR_RE.search(query)
    if pnr_match and ("save" in query or "my train" in query or "meri train" in query):
        try:
            saved = save_my_train(ctx.project_root, pnr=pnr_match.group(1))
        except OSError:
            ctx.say(ctx.t("train_set_how"))
            return
        if saved.get("pnr"):
            ctx.say(ctx.t("train_pnr_saved", pnr=pnr_match.group(1)))
        else:
            ctx.say(ctx.t("train_set_how"))
        return
    train_match = TRAIN_NO_RE.search(query)
    if train_match and ("save" in query or "my train" in query or "meri train" in query):
        try:
            saved = save_my_train(ctx.project_root, train_no=train_match.group(1))
        except OSError:
            ctx.say(ctx.t("train_set_how"))
            return
        if saved.get("train_no"):
            ctx.say(ctx.t("train_no_saved", train_no=train_match.group(1)))
        else:
            ctx.say(ctx.t("train_set_how"))
        return
    key = load_train_key(ctx.project_root)
    if not key:
        ctx.say(ctx.t("train_no_key"))
        return
    if pnr_match:
        status = fetch_pnr_status(pnr_match.group(1), key)
        if status is None:
            ctx.say(ctx.t("train_fail"))
            return
        lines = pnr_reply_lines(status)
        ctx.say(
            ctx.t(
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
            ctx.say(ctx.t("train_fail"))
            return
        lines = " ".join(
            part for part in (
                status.get("train_name"),
                status.get("train_no"),
                status.get("position"),
                status.get("current_station"),
            ) if part
        )
        ctx.say(ctx.t("train_live", lines=lines or "no details"))
        return
    saved = load_my_train(ctx.project_root)
    if saved.get("pnr"):
        status = fetch_pnr_status(saved["pnr"], key)
        if status is None:
            ctx.say(ctx.t("train_fail"))
            return
        lines = pnr_reply_lines(status)
        ctx.say(
            ctx.t(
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
            ctx.say(ctx.t("train_fail"))
            return
        lines = " ".join(
            part for part in (
                status.get("train_name"),
                status.get("train_no"),
                status.get("position"),
                status.get("current_station"),
            ) if part
        )
        ctx.say(ctx.t("train_live", lines=lines or "no details"))
        return
    ctx.say(ctx.t("train_my_train_empty"))


# Quiz handler lives in skills_quiz (moved verbatim, P6 item 130).
# Re-exported (``as`` form) so ``skills.quiz_mode`` keeps working.
from . import skills_quiz  # noqa: F401,E402
from .skills_quiz import quiz_mode as quiz_mode


# ------------------------------------------------------------- OCR


def _extract_image_path(query: str) -> str | None:
    """A file path mentioned in the query, when it exists."""
    import re

    match = re.search(r"([~\w\-/\\.]+\.(?:jpg|jpeg|png|bmp|webp))", query)
    if not match:
        return None
    path = os.path.expanduser(match.group(1))
    return path if os.path.isfile(path) else None


def _photo_search_folders(ctx) -> list[str]:
    home = os.path.expanduser("~")
    return [
        os.path.join(home, "Pictures"),
        os.path.join(home, "Downloads"),
        os.path.join(ctx.project_root, "screenshots"),
        "/sdcard/DCIM/Camera",
    ]


@command(["read this photo", "is photo me kya", "photo me kya likha", "ocr", "photo padho", "read the photo"], "Read the text in a photo (Tesseract)")
def ocr_photo(ctx, query):
    if not tesseract_available():
        ctx.say(ctx.t("ocr_no_tesseract"))
        return
    path = _extract_image_path(query)
    if path is None:
        # A file name in the query ("ocr note.jpg")?
        name = query
        for word in ("read this photo", "is photo me kya", "photo me kya likha", "photo padho", "read the photo", "ocr", "photo", "me", "kya", "likha", "hai", "padho", "read", "this"):
            name = name.replace(word, " ")
        name = " ".join(name.split()).strip()
        if name:
            path = find_image_file(
                name, [ctx.project_root] + _photo_search_folders(ctx)
            )
    if path is None:
        path = latest_photo(_photo_search_folders(ctx))
    if path is None:
        ctx.say(ctx.t("ocr_no_photo"))
        return
    result = ocr_image(path)
    if result is None or not result.strip():
        ctx.say(ctx.t("ocr_empty"))
        return
    text = result.strip()
    ctx._last_ocr_text = text
    ctx.say(ctx.t("ocr_result", text=text))


@command(["translate it", "iska translate", "translate this text"], "Translate the last OCR text")
def ocr_translate(ctx, query):
    text = getattr(ctx, "_last_ocr_text", None)
    if not text:
        ctx.say(ctx.t("ocr_translate_no_text"))
        return
    has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in text)
    src, dst = ("hi", "en") if has_devanagari else ("en", "hi")
    try:
        with urllib.request.urlopen(  # nosec B310 -- fixed https host; src/dst are fixed literals, text URL-encoded
            "https://api.mymemory.translated.net/get?q="
            f"{quote_plus(text[:500])}&langpair={src}|{dst}",
            timeout=10,
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        translated = parse_mymemory_response(data)
    except (OSError, ValueError, KeyError, TypeError):
        ctx.say(ctx.t("translate_fail"))
        return
    if not translated:
        ctx.say(ctx.t("translate_fail"))
        return
    ctx.say(ctx.t("ocr_translated", text=translated))


# Service handlers live in skills_services (moved verbatim, P6 item 130).
# Re-exported (``as`` form) so ``skills.snooze`` etc. keep working.
from . import skills_services  # noqa: F401,E402


# ------------------------------------------------------------- YouTube stats


@command(["subscriber", "channel stats"], "YouTube channel stats (needs a YouTube API key)")
def youtube_stats(ctx, query):
    key = load_youtube_api_key(ctx.project_root)
    if not key:
        ctx.say(ctx.t("youtube_no_key"))
        return
    stats = fetch_channel_stats(CHANNEL_ID, key)
    if stats is None:
        ctx.say(ctx.t("youtube_fail"))
        return
    subs = stats.get("subscribers")
    views = stats.get("views")
    videos = stats.get("videos")
    def fmt(value):
        return f"{value:,}" if isinstance(value, int) else "unknown"
    title = stats.get("title") or "alex-plays"
    if subs is None:
        ctx.say(
            ctx.t(
                "youtube_stats_hidden",
                title=title,
                views=fmt(views),
                videos=fmt(videos),
            )
        )
        return
    ctx.say(
        ctx.t(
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
    creds = load_gmail_creds(ctx.project_root)
    if creds is None:
        ctx.say(ctx.t("gmail_no_creds"))
        return
    client = GmailClient(creds["email"], creds["app_password"])
    try:
        count = client.unread_count()
        if count is None:
            ctx.say(ctx.t("gmail_fail"))
            return
        if count == 0:
            ctx.say(ctx.t("gmail_none"))
            return
        if "dikhao" in query or "show" in query or "latest" in query:
            latest = client.latest_unread(3) or []
            items = "; ".join(
                f"{m.get('from')} — {m.get('subject')}" for m in latest
            )
            ctx.say(ctx.t("gmail_latest", items=items or "none"))
        else:
            ctx.say(ctx.t("gmail_unread", count=count))
    finally:
        client.close()
from .skills_services import _battery_saver_command as _battery_saver_command
from .skills_services import _nudges_toggle as _nudges_toggle
from .skills_services import _snooze as _snooze
from .skills_services import nudges_toggle as nudges_toggle
from .skills_services import snooze as snooze
from .skills_services import telegram_toggle as telegram_toggle


# ------------------------------------------------------------- v3.8.0 (Worker E)
# Extra small skills live in peter/extras.py; importing it registers
# them into COMMANDS above (priority ones at the front, the rest
# appended). No existing handler is touched.
from . import extras  # noqa: F401,E402
