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
    answer_from_memory,
    build_directions_url,
    convert_units,
    find_file_by_name,
    find_music_file,
    format_currency,
    format_duration,
    format_help,
    format_speed,
    greeting_for_hour,
    load_json_file,
    open_file,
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
)
from .knowledge import answer_about_user, short_bio
from .utils import extract_topic, safe_calculate

log = logging.getLogger(__name__)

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


def list_commands():
    """(trigger words, description) for every registered skill."""
    return [(entry["keywords"], entry["description"]) for entry in COMMANDS]


class StopAssistant(Exception):
    """Raised by a handler when Peter should exit."""


# ------------------------------------------------------------- small talk

@command(["your name", "who are you", "about yourself"], "Introduce Peter")
def introduce(ctx, query):
    bio = short_bio(ctx.knowledge)
    text = (
        f"I am {ctx.config.assistant_name}, your personal voice assistant. "
        f"I was built for {ctx.config.user_name} to control this laptop by voice."
    )
    if bio:
        text += f" {bio}"
    ctx.say(text)


@command(["thank you", "thanks"], "Say you are welcome")
def thanks(ctx, query):
    ctx.say("You are welcome, sir.")


# ------------------------------------------------------------- about Alex

@command(
    ["mera naam", "my name", "who is alex", "tell me about alex", "alex kaun",
     "mera college", "my college", "kahan padhta",
     "mera youtube", "my youtube", "mera channel", "my channel",
     "mera goal", "my goal", "mere bots", "my bots", "mera telegram",
     "kahan se", "mera interest", "my interests",
     "mera repo", "my repo",
     "phone number", "mera number", "my number", "mobile number",
     "date of birth", "dob", "mera birthday", "my birthday",
     "mera email", "my email", "meri email", "email id", "mail id"],
    "Answer questions about Alex from his profile",
)
def about_user(ctx, query):
    answer = answer_about_user(query, ctx.knowledge, ctx.private_info)
    if answer:
        ctx.say(answer)
        return
    # Fall back to things Alex taught Peter ("remember that ...").
    memory = load_json_file(os.path.join(ctx.project_root, MEMORY_FILE))
    if isinstance(memory, dict):
        taught = answer_from_memory(query, memory)
        if taught:
            ctx.say(taught)
            return
    ctx.say("Sorry, I don't know that about Alex.")


# ------------------------------------------------------------- timers, news, converters
# Registered BEFORE the time & date section on purpose: "set a timer"
# contains the word "time", so the timer handler must win over tell_time.

ACTIVE_TIMERS: list[dict] = []


def _timer_fired(ctx, label: str) -> None:
    ctx.say(f"Timer finished — {label}.")


@command(["set a timer", "set timer", "timer for", "timer", "alarm"], "Set a timer (spoken alert when it fires)")
def set_timer(ctx, query):
    seconds = parse_timer(query)
    if not seconds:
        ctx.say("For how long? Say, for example, set a timer for 5 minutes.")
        return
    label = format_duration(seconds)
    timer = threading.Timer(seconds, _timer_fired, args=(ctx, label))
    timer.daemon = True  # never block exiting the program
    timer.start()
    ACTIVE_TIMERS.append({"label": label, "seconds": seconds})
    ctx.say(f"Timer set for {label}. I will tell you when it finishes.")


@command(["news", "headlines"], "Latest news headlines (Google News RSS, no key)")
def news(ctx, query):
    try:
        req = urllib.request.Request(
            "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            titles = parse_news_rss(resp.read().decode("utf-8", "replace"))
    except Exception:
        ctx.say("Sorry, I could not fetch the news right now. Check your internet and try again.")
        return
    if not titles:
        ctx.say("Sorry, I could not fetch the news right now.")
        return
    ctx.say("Here are the latest headlines: " + " ".join(titles) + ".")


@command(["convert"], "Convert units or currency (e.g. convert 5 km to miles, convert 100 usd to inr)")
def convert(ctx, query):
    parsed = parse_unit_command(query)
    if parsed is not None:
        value, src, dst = parsed
        result = convert_units(value, src, dst)
        if result is None:
            ctx.say(f"Sorry, I cannot convert {src} to {dst}.")
            return
        ctx.say(f"{value:g} {src} is {result:,.2f} {dst}.")
        return
    currency = parse_currency_command(query)
    if currency is None:
        ctx.say("Tell me what to convert — for example, convert 5 km to miles, or convert 100 usd to inr.")
        return
    amount, src, dst = currency
    try:
        with urllib.request.urlopen(
            f"https://open.er-api.com/v6/latest/{src}", timeout=10
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = format_currency(amount, src, dst, data.get("rates", {}))
    except Exception:
        ctx.say("Sorry, I could not reach the currency service right now.")
        return
    if text is None:
        ctx.say(f"Sorry, I do not know the rate for {dst}.")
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
    except Exception:
        ctx.say(f"Sorry, I could not look up {word} right now.")
        return
    if not definition:
        ctx.say(f"Sorry, I could not find a definition for {word}.")
        return
    ctx.say(f"{word}: {definition}")


@command(["motivate me", "quote", "inspire", "motivation"], "A motivational quote")
def quote(ctx, query):
    ctx.say(random_quote())


@command(["open file", "open folder", "find file"], "Open a file by name (Desktop, Documents, Downloads)")
def open_file_by_name(ctx, query):
    name = extract_topic(query, "open file", "open folder", "find file").strip()
    if not name:
        name = ctx.ask("Which file should I open?").strip()
    if not name:
        return
    path = find_file_by_name(name)
    if not path:
        ctx.say(f"Sorry, I could not find a file named {name} in Desktop, Documents or Downloads.")
        return
    if open_file(path):
        ctx.say(f"Opening {os.path.basename(path)}.")
    else:
        ctx.say(f"Found it at {path}, but I could not open it here.")


# ------------------------------------------------------------- memory, help, history, schedules

@command(["remember that", "remember my", "remember the"], "Teach Peter a fact about you")
def remember(ctx, query):
    parsed = parse_remember(query)
    if not parsed:
        ctx.say("Tell me what to remember — for example, remember that my favourite colour is blue.")
        return
    key, value = parsed
    path = os.path.join(ctx.project_root, MEMORY_FILE)
    memory = load_json_file(path)
    if not isinstance(memory, dict):
        memory = {}
    memory[key] = value
    if save_json_file(path, memory):
        label = key[3:] if key.startswith("my ") else key
        ctx.say(f"Okay, I will remember that your {label} is {value}.")
    else:
        ctx.say("Sorry, I could not save that.")


@command(["what do you remember", "what did i tell you", "recall"], "Recall what Peter was taught")
def recall(ctx, query):
    memory = load_json_file(os.path.join(ctx.project_root, MEMORY_FILE))
    if not isinstance(memory, dict):
        memory = {}
    ctx.say(recall_memory(memory))


@command(["what can you do", "help", "show commands", "list commands"], "List everything Peter can do")
def help_command(ctx, query):
    ctx.say(format_help(list_commands()))


@command(["show my history", "my history", "show history"], "Show recent commands")
def show_history(ctx, query):
    entries = read_history(os.path.join(ctx.project_root, HISTORY_FILE))
    if not entries:
        ctx.say("No history yet. Give me a command first.")
        return
    lines = [f"{entry['time']}: {entry['command']}" for entry in entries]
    ctx.say("Your recent commands: " + "; ".join(lines) + ".")


@command(["remind me every day"], "Set a daily reminder (fires while Peter runs)")
def schedule_reminder(ctx, query):
    parsed = parse_schedule(query)
    if not parsed:
        ctx.say("Say, for example: remind me every day at 7 am to study.")
        return
    when, task = parsed
    path = os.path.join(ctx.project_root, SCHEDULES_FILE)
    schedules = load_json_file(path)
    if not isinstance(schedules, list):
        schedules = []
    schedules.append({"time": when, "task": task, "last_fired": ""})
    if save_json_file(path, schedules):
        ctx.say(f"Okay, I will remind you every day at {when} to {task} — while I am running.")
    else:
        ctx.say("Sorry, I could not save that reminder.")


@command(["show my reminders", "list my reminders", "my reminders"], "List daily reminders")
def list_reminders(ctx, query):
    schedules = load_json_file(os.path.join(ctx.project_root, SCHEDULES_FILE))
    if not isinstance(schedules, list) or not schedules:
        ctx.say("You have no daily reminders set.")
        return
    lines = [f"{entry.get('time')} — {entry.get('task')}" for entry in schedules]
    ctx.say("Your daily reminders: " + "; ".join(lines) + ".")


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
    except Exception:
        return None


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
    except Exception:
        ctx.say("Sorry, I could not measure your internet speed. Check your connection.")
        return
    if speed is None:
        ctx.say("Sorry, I could not measure your internet speed.")
        return
    text = f"Your download speed is about {speed}."
    ping = _measure_ping()
    if ping is not None:
        text += f" Ping is {ping:g} milliseconds."
    ctx.say(text)


@command(["brightness"], "Change screen brightness (Windows only)")
def brightness(ctx, query):
    try:
        import screen_brightness_control as sbc
    except ImportError:
        ctx.say("Brightness control needs the screen-brightness-control package, which is not installed.")
        return
    try:
        current_list = sbc.get_brightness()
        current = current_list[0] if current_list else None
    except Exception:
        current = None
    target = parse_brightness(query, current)
    if target is None:
        ctx.say("Tell me a brightness level — for example, brightness 70 percent, or brightness up.")
        return
    try:
        sbc.set_brightness(target)
        ctx.say(f"Brightness set to {target} percent.")
    except Exception:
        ctx.say("Sorry, I could not change the brightness on this computer. Brightness control works on Windows.")


@command(["minimise window", "minimize window", "switch to", "close window"], "Manage windows (Windows only)")
def window_command(ctx, query):
    parsed = parse_window_command(query)
    if parsed is None:
        ctx.say("Say, for example: minimise window, switch to Chrome, or close window.")
        return
    action, app = parsed
    try:
        import pygetwindow as gw
    except Exception:
        ctx.say("Window management is not available on this computer. It works on Windows.")
        return
    try:
        if action == "minimise":
            window = gw.getActiveWindow()
            if window is None:
                ctx.say("I could not find an active window.")
                return
            window.minimize()
            ctx.say("Window minimised.")
        elif action == "close":
            window = gw.getActiveWindow()
            if window is None:
                ctx.say("I could not find an active window.")
                return
            window.close()
            ctx.say("Window closed.")
        else:  # switch
            if not app:
                ctx.say("Switch to which app?")
                return
            matches = [w for w in gw.getAllWindows() if app.lower() in w.title.lower()]
            if not matches:
                ctx.say(f"I could not find a window for {app}.")
                return
            matches[0].activate()
            ctx.say(f"Switched to {matches[0].title}.")
    except Exception:
        ctx.say("Sorry, I could not manage windows on this computer. Window management works on Windows.")


# ------------------------------------------------------------- directions, translate, cricket, wifi

@command(["directions to", "directions"], "Google Maps directions to a place")
def directions(ctx, query):
    place = extract_topic(query, "directions to", "directions").strip()
    if not place:
        place = ctx.ask("Directions to where?").strip()
    if not place:
        return
    webbrowser.open(build_directions_url(place))
    ctx.say(f"Opening directions to {place}.")


@command(["translate"], "Translate text (MyMemory, no key)")
def translate(ctx, query):
    parsed = parse_translate_command(query)
    if parsed is None:
        ctx.say("Say, for example: translate hello to Hindi.")
        return
    text, lang_name = parsed
    code = LANG_CODES.get(lang_name)
    if code is None:
        ctx.say(f"Sorry, I do not know the language {lang_name}. Try Hindi, Spanish or French.")
        return
    try:
        url = (
            "https://api.mymemory.translated.net/get"
            f"?q={quote_plus(text)}&langpair=en|{code}"
        )
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        translated = parse_mymemory_response(data)
    except Exception:
        ctx.say("Sorry, I could not reach the translation service right now.")
        return
    if translated is None:
        ctx.say("Sorry, the translation service is busy right now. Try again later.")
        return
    ctx.say(f"In {lang_name}: {translated}")


@command(["cricket score", "cricket"], "Live cricket scores (Cricinfo RSS, no key)")
def cricket(ctx, query):
    try:
        req = urllib.request.Request(
            "https://static.cricinfo.com/rss/livescores.xml",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            titles = parse_news_rss(resp.read().decode("utf-8", "replace"), limit=3)
    except Exception:
        ctx.say("Sorry, I could not fetch the cricket scores right now.")
        return
    if not titles:
        ctx.say("Sorry, there are no live cricket scores right now.")
        return
    ctx.say("Live cricket scores: " + " ".join(titles) + ".")


@command(["which wifi", "wifi am i on", "wifi status"], "Which Wi-Fi network you are on (Windows)")
def wifi_status(ctx, query):
    if os.name != "nt":
        ctx.say("Wi-Fi status needs Windows (netsh). On this computer I cannot check it.")
        return
    try:
        result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True, text=True, timeout=10,
        )
        info = parse_netsh_wlan(result.stdout)
    except Exception:
        ctx.say("Sorry, I could not check the Wi-Fi status.")
        return
    if info is None:
        ctx.say("You do not seem to be connected to Wi-Fi.")
        return
    text = f"You are on Wi-Fi {info['ssid']}."
    if info.get("signal"):
        text += f" Signal strength {info['signal']}."
    ctx.say(text)


# ------------------------------------------------------------- voice, notes search, dashboard

@command(["change your voice", "change voice", "next voice"], "Switch to another installed voice")
def change_voice(ctx, query):
    if ctx.speaker is None:
        ctx.say("Voice changing needs voice mode — in text mode there is no voice to change.")
        return
    name = ctx.speaker.cycle_voice()
    if name:
        ctx.say(f"This is my new voice: {name}.")
    else:
        ctx.say("Sorry, I could not change my voice. Only one voice seems to be installed.")


@command(["find in my notes", "search my notes", "search notes"], "Search your notes")
def search_my_notes(ctx, query):
    word = extract_topic(query, "find in my notes", "search my notes", "search notes").strip()
    if not word:
        word = ctx.ask("What should I search for in your notes?").strip()
    if not word:
        return
    matches = search_notes(os.path.join(ctx.project_root, "notes.txt"), word)
    if not matches:
        ctx.say(f"I did not find {word} in your notes.")
        return
    shown = matches[-5:]
    ctx.say(f"Found {len(matches)} note(s) with {word}: " + " ".join(shown) + ".")


@command(["stop talking", "be quiet", "quiet"], "Stop Peter mid-sentence")
def stop_talking(ctx, query):
    from .speech import request_stop_speaking

    request_stop_speaking()
    ctx.say("Okay, I will stop talking.")


@command(["show dashboard", "open dashboard", "open hud", "show hud"], "Open the HUD dashboard window")
def dashboard(ctx, query):
    from . import hud

    if hud.show_hud(ctx):
        ctx.say("Dashboard open.")
    else:
        ctx.say("Sorry, I could not open the dashboard here — it needs a screen. It works on your Windows laptop.")


# ------------------------------------------------------------- time & date

@command(["time"], "Tell the current time")
def tell_time(ctx, query):
    ctx.say(f"It is {datetime.datetime.now().strftime('%I:%M %p')}.")


@command(["date", "day is it"], "Tell today's date")
def tell_date(ctx, query):
    ctx.say(f"Today is {datetime.datetime.now().strftime('%A, %d %B %Y')}.")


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
    for name, url in SITES.items():
        if name in query:
            webbrowser.open(url)
            ctx.say(f"Opening {name}.")
            return
    for name, exe in APPS.items():
        if name in query:
            try:
                subprocess.Popen(exe)
                ctx.say(f"Opening {name}.")
            except Exception:
                ctx.say(f"Sorry, I could not open {name}.")
            return
    ctx.say("Sorry, I do not know how to open that yet.")


@command(["search"], "Google search")
def search_web(ctx, query):
    topic = extract_topic(query, "search", "for")
    if not topic:
        topic = ctx.ask("What should I search for?")
    if topic:
        webbrowser.open(f"https://www.google.com/search?q={quote_plus(topic)}")
        ctx.say(f"Searching Google for {topic}.")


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
            ctx.say(f"Playing {song} from your music.")
        else:
            ctx.say(f"Found {os.path.basename(music)} in your music, but I could not play it here.")
        return
    webbrowser.open(
        f"https://www.youtube.com/results?search_query={quote_plus(song)}"
    )
    ctx.say(f"Playing {song} on YouTube.")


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
    except Exception:
        # Wikipedia is not installed or found nothing — ask the web instead.
        if hasattr(ctx, "_ask_web") and ctx._ask_web(query):
            return
        ctx.say(f"Sorry, I could not find anything about {topic}.")


@command(["weather"], "Current weather for a city (no API key needed)")
def weather(ctx, query):
    city = extract_topic(query, "weather in", "weather", "of") or ctx.config.default_city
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
    notes_path = os.path.join(ctx.project_root, "notes.txt")
    with open(notes_path, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {text}\n")
    ctx.say("Note saved.")


# ------------------------------------------------------------- system (Windows)

@command(["screenshot"], "Save a screenshot")
def screenshot(ctx, query):
    try:
        import pyautogui
    except ImportError:
        ctx.say("The screenshot feature is not installed.")
        return
    folder = os.path.join(ctx.project_root, "screenshots")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(
        folder, datetime.datetime.now().strftime("screenshot-%Y%m%d-%H%M%S.png")
    )
    pyautogui.screenshot(path)
    ctx.say("Screenshot saved.")


@command(["volume"], "Change the volume (up / down / mute)")
def volume(ctx, query):
    try:
        import pyautogui
    except ImportError:
        ctx.say("The volume feature is not installed.")
        return
    if "mute" in query:
        pyautogui.press("volumemute")
        ctx.say("Volume muted.")
    elif "up" in query:
        for _ in range(5):
            pyautogui.press("volumeup")
        ctx.say("Volume increased.")
    elif "down" in query:
        for _ in range(5):
            pyautogui.press("volumedown")
        ctx.say("Volume decreased.")


@command(["lock"], "Lock the screen")
def lock(ctx, query):
    os.system("rundll32.exe user32.dll,LockWorkStation")
    ctx.say("Locking the screen.")


@command(["system status", "battery"], "Battery, CPU and memory status")
def system_status(ctx, query):
    try:
        import psutil
    except ImportError:
        ctx.say("System status needs the psutil package, which is not installed.")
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
    ctx.say("System status: " + ", ".join(parts) + ".")


@command(["my ip", "ip address"], "Speak the public IP address")
def public_ip(ctx, query):
    try:
        import requests

        ip = requests.get("https://api.ipify.org", timeout=5).text.strip()
        ctx.say(f"Your public IP address is {ip}.")
    except Exception:
        ctx.say("Sorry, I could not find your IP address.")


@command(["restart"], "Restart the laptop (asks first)")
def restart(ctx, query):
    _power(ctx, restart=True)


@command(["shutdown", "shut down", "switch off"], "Shut the laptop down (asks first)")
def shutdown(ctx, query):
    _power(ctx, restart=False)


def _power(ctx, restart: bool):
    action = "restart" if restart else "shut down"
    answer = ctx.ask(
        f"Are you sure you want to {action} the laptop? Say yes to confirm."
    ).lower().strip()
    if answer in ("yes", "confirm", "sure", "yes sure"):
        ctx.say(f"Okay, {action}ing now. Goodbye, {ctx.config.user_name}.")
        import time

        time.sleep(1)
        os.system("shutdown /r /t 5" if restart else "shutdown /s /t 5")
        raise StopAssistant()
    ctx.say("Okay, cancelled.")


# ------------------------------------------------------------- greeting
# Registered last on purpose: "hello" appears inside other commands
# ("play hello", "open file hello.txt"), so specific skills must win.

@command(["hello", "hi peter"], "Greet Peter")
def hello(ctx, query):
    part = greeting_for_hour(datetime.datetime.now().hour)
    ctx.say(f"{part}, {ctx.config.user_name}. How can I help you?")


# ------------------------------------------------------------- exit

@command(["stop", "bye", "good night", "goodnight", "exit", "quit"], "Exit Peter")
def stop(ctx, query):
    ctx.say(f"Goodbye, {ctx.config.user_name}. Have a great day.")
    raise StopAssistant()
