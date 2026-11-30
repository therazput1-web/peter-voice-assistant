"""First-run setup wizard (Phase 1, F1.4 / D2).

Asks a new user for their name and basic preferences and creates
their own local profile (``config.json`` + ``knowledge.json`` under
``~/.peter/profile/`` or a named profile). Nothing about any other
user is ever the default: an unset name stays empty and Peter falls
back to the generic greeting ("friend") until setup runs.

Run it with ``python main.py setup`` (or ``--profile <name>`` for a
named profile). The prompt/answer functions are injectable so the
wizard is unit-testable without a terminal.
"""

from __future__ import annotations

import json
import os
from typing import Callable

from .profiles import profile_dir

LANGUAGES = {"en": "en-IN", "hi": "hi-IN", "bho": "bho-IN"}


def _ask(prompt: str, input_fn: Callable[[str], str], print_fn: Callable[[str], None]) -> str:
    try:
        return (input_fn(prompt) or "").strip()
    except (EOFError, KeyboardInterrupt):
        print_fn("")
        return ""


def run_setup_wizard(
    profile_name: str | None = None,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
    base_dir: str | None = None,
) -> dict:
    """Run the wizard; write the profile; return what was created.

    ``base_dir`` overrides the profile location (tests). Returns
    ``{"profile_dir": ..., "config": {...}, "knowledge": {...}}``.
    """
    directory = base_dir or profile_dir(profile_name)
    os.makedirs(directory, exist_ok=True)
    print_fn("Welcome to Peter — let's set you up (30 seconds).")
    print_fn("Everything you enter stays on this device, in your own profile.")
    print_fn("Press Enter to skip anything optional.")

    name = _ask("Your name: ", input_fn, print_fn)
    if not name:
        print_fn("No name given — Peter will just call you 'friend' until you set one.")
    lang = _ask("Reply language — en (English), hi (Hindi), bho (Bhojpuri) [en]: ",
                input_fn, print_fn).lower() or "en"
    if lang not in LANGUAGES:
        print_fn(f"Unknown language {lang!r}; using English.")
        lang = "en"
    city = _ask("Your default city for weather (optional): ", input_fn, print_fn)
    assistant = _ask("What should I call myself? [Peter]: ", input_fn, print_fn) or "Peter"

    config = {
        "user_name": name,
        "assistant_name": assistant,
        "language": LANGUAGES[lang],
        "default_city": city,
        "voice_rate": 175,
        "vad_enabled": True,
        "offline": False,
        "gemini_enabled": False,
        "tts_engine": "auto",
        "battery_saver": False,
        "llm_enabled": True,
        "peter_files_dir": "",
        "setup_completed": True,
    }
    knowledge = {
        "name": name,
        "college": "",
        "course": "",
        "semester": "",
        "section": "",
        "hometown": city,
        "career_goal": "",
        "interests": [],
        "youtube_channel": {"name": "", "handle": ""},
        "telegram_bot": "",
        "training": {"name": "", "dates": "", "time": ""},
        "gemini_ambassador_gid": "",
        "github_daily_repo": "",
    }
    with open(os.path.join(directory, "config.json"), "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    with open(os.path.join(directory, "knowledge.json"), "w", encoding="utf-8") as f:
        json.dump(knowledge, f, indent=2, ensure_ascii=False)
    display = name or "friend"
    print_fn(f"Done, {display} — your profile is saved in {directory}.")
    print_fn("You can change it any time by running: python main.py setup")
    return {"profile_dir": directory, "config": config, "knowledge": knowledge}
