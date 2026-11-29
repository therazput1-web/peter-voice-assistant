"""Command handlers ("skills").

Each handler is registered with the words that trigger it and receives the
running :class:`~jarvis.assistant.Assistant` plus the recognised query.
Handlers speak through ``ctx.say`` and ask follow-ups through ``ctx.ask``,
so the same code works in voice mode and in ``--text`` mode.

To add a new skill, write a function and decorate it with ``@command`` —
no other file needs to change.
"""

from __future__ import annotations

import datetime
import logging
import os
import subprocess
import webbrowser
from urllib.parse import quote_plus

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
    """Raised by a handler when JARVIS should exit."""


# ------------------------------------------------------------- small talk

@command(["your name", "who are you"], "Introduce JARVIS")
def introduce(ctx, query):
    ctx.say(
        f"I am {ctx.config.assistant_name}, your personal voice assistant. "
        f"I was built for {ctx.config.user_name} to control this laptop by voice."
    )


@command(["thank you", "thanks"], "Say you are welcome")
def thanks(ctx, query):
    ctx.say("You are welcome, sir.")


@command(["hello", "hi jarvis"], "Greet JARVIS")
def hello(ctx, query):
    ctx.say(f"Hello, {ctx.config.user_name}. How can I help you?")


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


@command(["play"], "Play something on YouTube")
def play(ctx, query):
    song = extract_topic(query, "play")
    if not song:
        song = ctx.ask("What should I play?")
    if song:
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
    except ImportError:
        ctx.say("The Wikipedia feature is not installed.")
    except Exception:
        ctx.say(f"Sorry, I could not find anything about {topic} on Wikipedia.")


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


# ------------------------------------------------------------- exit

@command(["stop", "bye", "good night", "goodnight", "exit", "quit"], "Exit JARVIS")
def stop(ctx, query):
    ctx.say(f"Goodbye, {ctx.config.user_name}. Have a great day.")
    raise StopAssistant()
