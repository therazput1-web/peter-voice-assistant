"""
JARVIS - Voice Assistant for Windows
=====================================
Speak a command, JARVIS listens and acts.

Setup:
    pip install -r requirements.txt
    pip install pipwin && pipwin install pyaudio   (Windows microphone support)
    python jarvis.py

Say "stop", "bye" or "good night" to exit.
"""

import datetime
import json
import os
import re
import subprocess
import sys
import time
import webbrowser
from urllib.parse import quote_plus

import pyttsx3
import requests
import speech_recognition as sr

try:
    import pyautogui
except Exception:  # pragma: no cover - optional dependency
    pyautogui = None

try:
    import pyjokes
except Exception:  # pragma: no cover - optional dependency
    pyjokes = None

try:
    import wikipedia
except Exception:  # pragma: no cover - optional dependency
    wikipedia = None


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
NOTES_PATH = os.path.join(BASE_DIR, "notes.txt")


def load_config():
    defaults = {
        "user_name": "Alex",
        "assistant_name": "JARVIS",
        "voice_rate": 175,
        "language": "en-IN",
        "default_city": "Example City",
    }
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            defaults.update(json.load(f))
    except Exception:
        pass
    return defaults


CONFIG = load_config()
USER = CONFIG.get("user_name", "Alex")
NAME = CONFIG.get("assistant_name", "JARVIS")


def init_voice():
    try:
        engine = pyttsx3.init("sapi5")  # Windows built-in voice
    except Exception:
        engine = pyttsx3.init()
    voices = engine.getProperty("voices")
    if voices:
        engine.setProperty("voice", voices[0].id)
    engine.setProperty("rate", CONFIG.get("voice_rate", 175))
    return engine


ENGINE = init_voice()


def speak(text):
    """Say the text out loud and print it too."""
    print(f"{NAME}: {text}")
    ENGINE.say(text)
    ENGINE.runAndWait()


def greet():
    hour = datetime.datetime.now().hour
    if 5 <= hour < 12:
        part = "Good morning"
    elif 12 <= hour < 17:
        part = "Good afternoon"
    else:
        part = "Good evening"
    speak(
        f"{part}, {USER}. I am {NAME}, your personal assistant. "
        "How can I help you?"
    )


def listen():
    """Listen once on the microphone and return the recognised text."""
    recogniser = sr.Recognizer()
    with sr.Microphone() as source:
        print("Listening...")
        recogniser.pause_threshold = 0.8
        recogniser.energy_threshold = 300
        recogniser.adjust_for_ambient_noise(source, duration=0.5)
        audio = recogniser.listen(source, phrase_time_limit=10)
    try:
        query = recogniser.recognize_google(
            audio, language=CONFIG.get("language", "en-IN")
        )
        print(f"You said: {query}")
        return query.lower()
    except sr.UnknownValueError:
        return ""
    except sr.RequestError:
        speak("Sorry, I could not reach the internet. Please check your connection.")
        return ""
    except Exception:
        return ""


def confirm(question):
    """Ask a yes/no question by voice and return True for yes."""
    speak(question)
    answer = listen()
    return "yes" in answer or "confirm" in answer or "sure" in answer


# ---------------------------------------------------------------- commands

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


def tell_time():
    now = datetime.datetime.now().strftime("%I:%M %p")
    speak(f"It is {now}.")


def tell_date():
    today = datetime.datetime.now().strftime("%A, %d %B %Y")
    speak(f"Today is {today}.")


def open_site(query):
    for name, url in SITES.items():
        if name in query:
            webbrowser.open(url)
            speak(f"Opening {name}.")
            return True
    return False


def open_app(query):
    for name, exe in APPS.items():
        if name in query:
            try:
                subprocess.Popen(exe)
                speak(f"Opening {name}.")
            except Exception:
                speak(f"Sorry, I could not open {name}.")
            return True
    return False


def search_web(query):
    topic = query.replace("search", "", 1).replace("for", "", 1).strip()
    if not topic:
        speak("What should I search for?")
        topic = listen()
    if topic:
        webbrowser.open(f"https://www.google.com/search?q={quote_plus(topic)}")
        speak(f"Searching Google for {topic}.")


def play_on_youtube(query):
    song = query.replace("play", "", 1).strip()
    if not song:
        speak("What should I play?")
        song = listen()
    if song:
        webbrowser.open(
            f"https://www.youtube.com/results?search_query={quote_plus(song)}"
        )
        speak(f"Playing {song} on YouTube.")


def wiki_lookup(query):
    if not wikipedia:
        speak("The Wikipedia feature is not installed.")
        return
    topic = (
        query.replace("wikipedia", "", 1)
        .replace("who is", "", 1)
        .replace("what is", "", 1)
        .strip()
    )
    if not topic:
        speak("What should I look up on Wikipedia?")
        topic = listen()
    if not topic:
        return
    try:
        summary = wikipedia.summary(topic, sentences=2)
        speak(summary)
    except Exception:
        speak(f"Sorry, I could not find anything about {topic} on Wikipedia.")


def weather(query):
    city = (
        query.replace("weather in", "", 1)
        .replace("weather", "", 1)
        .replace("of", "", 1)
        .strip()
        or CONFIG.get("default_city", "Example City")
    )
    try:
        resp = requests.get(
            f"https://wttr.in/{quote_plus(city)}?format=%C+%t", timeout=10
        )
        if resp.ok and resp.text.strip():
            speak(f"In {city}, the weather is {resp.text.strip()}.")
        else:
            speak(f"Sorry, I could not get the weather for {city}.")
    except Exception:
        speak("Sorry, I could not reach the weather service.")


def tell_joke():
    if not pyjokes:
        speak("The jokes feature is not installed.")
        return
    speak(pyjokes.get_joke())


def calculate(query):
    expr = query.replace("calculate", "", 1).replace("what is", "", 1).strip()
    if not re.fullmatch(r"[\d\s\+\-\*\/\(\)\.\%]+", expr or ""):
        speak("Sorry, I can only calculate simple arithmetic.")
        return
    try:
        result = eval(expr, {"__builtins__": {}}, {})  # noqa: S307 - digits only
        speak(f"The answer is {result}.")
    except Exception:
        speak("Sorry, I could not calculate that.")


def take_note(query):
    text = query.replace("take a note", "", 1).replace("note", "", 1).strip()
    if not text:
        speak("What should I write down?")
        text = listen()
    if not text:
        return
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(NOTES_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {text}\n")
    speak("Note saved.")


def take_screenshot():
    if not pyautogui:
        speak("The screenshot feature is not installed.")
        return
    folder = os.path.join(BASE_DIR, "screenshots")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(
        folder, datetime.datetime.now().strftime("screenshot-%Y%m%d-%H%M%S.png")
    )
    pyautogui.screenshot(path)
    speak("Screenshot saved.")


def set_volume(query):
    if not pyautogui:
        speak("The volume feature is not installed.")
        return
    if "mute" in query or "unmute" in query:
        pyautogui.press("volumemute")
        speak("Volume muted.")
    elif "up" in query:
        for _ in range(5):
            pyautogui.press("volumeup")
        speak("Volume increased.")
    elif "down" in query:
        for _ in range(5):
            pyautogui.press("volumedown")
        speak("Volume decreased.")


def lock_screen():
    os.system("rundll32.exe user32.dll,LockWorkStation")
    speak("Locking the screen.")


def shutdown(restart=False):
    action = "restart" if restart else "shut down"
    if confirm(f"Are you sure you want to {action} the laptop? Say yes to confirm."):
        speak(f"Okay, {action}ing now. Goodbye, {USER}.")
        time.sleep(1)
        os.system("shutdown /r /t 5" if restart else "shutdown /s /t 5")
        return True
    speak("Okay, cancelled.")
    return False


# ---------------------------------------------------------------- main loop

def handle(query):
    """Run one command. Returns True when JARVIS should exit."""
    if any(word in query for word in ("stop", "bye", "good night", "goodnight", "exit", "quit")):
        speak(f"Goodbye, {USER}. Have a great day.")
        return True

    if "your name" in query or "who are you" in query:
        speak(
            f"I am {NAME}, your personal voice assistant. "
            f"I was built for {USER} to control this laptop by voice."
        )
    elif "thank you" in query or "thanks" in query:
        speak("You are welcome, sir.")
    elif "time" in query:
        tell_time()
    elif "date" in query or "day is it" in query:
        tell_date()
    elif "wikipedia" in query or query.startswith("who is") or query.startswith("what is"):
        wiki_lookup(query)
    elif "weather" in query:
        weather(query)
    elif "joke" in query:
        tell_joke()
    elif "calculate" in query or "what is" in query and any(c in query for c in "+-*/"):
        calculate(query)
    elif "play" in query:
        play_on_youtube(query)
    elif "search" in query:
        search_web(query)
    elif "screenshot" in query:
        take_screenshot()
    elif "note" in query:
        take_note(query)
    elif "volume" in query:
        set_volume(query)
    elif "lock" in query:
        lock_screen()
    elif "restart" in query:
        shutdown(restart=True)
    elif "shutdown" in query or "shut down" in query or "switch off" in query:
        shutdown()
    elif "open" in query:
        if not open_site(query) and not open_app(query):
            speak("Sorry, I do not know how to open that yet.")
    elif "hello" in query or "hi jarvis" in query or query.strip() == "jarvis":
        speak(f"Hello, {USER}. How can I help you?")
    else:
        speak("Sorry, I did not understand that. Try asking for the time, "
              "or say open YouTube.")
    return False


def main():
    print(f"{NAME} starting... make sure your microphone is connected.")
    greet()
    while True:
        try:
            query = listen()
        except KeyboardInterrupt:
            speak(f"Goodbye, {USER}.")
            break
        if not query:
            continue
        try:
            if handle(query):
                break
        except Exception as exc:  # keep listening after any single failure
            print(f"Error: {exc}")
            speak("Sorry, something went wrong. Please try again.")
    sys.exit(0)


if __name__ == "__main__":
    main()
