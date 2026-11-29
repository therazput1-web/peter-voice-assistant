"""Emergency SOS (v3.4.0).

"emergency" / "SOS" / "madad" — sends an SMS with Alex's live
location to a saved emergency contact he sets himself with
"emergency contact mom 9876543210" (local-only
``emergency_contact.json``, gitignored, never pushed).

SOS is deliberately NOT PIN-gated and NOT voice-checked: asking for a
PIN in an emergency would defeat its purpose. That tradeoff is stated
plainly in the README and in Peter's reply. By default Peter asks
once ("emergency SMS bheju?") — "emergency abhi bhejo" skips the
confirmation. On the laptop there is no SMS or GPS, so the skill
says so in help.
"""

from __future__ import annotations

import json
import os
import re

SOS_FILE = "emergency_contact.json"

_NUMBER_RE = re.compile(r"(\+?\d[\d\s\-]{8,14}\d)")


def load_emergency_contact(path: str) -> dict | None:
    """Saved {"name", "number"} or None when unset."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    name = str(data.get("name") or "").strip()
    number = re.sub(r"[\s\-]", "", str(data.get("number") or ""))
    if not name or not number:
        return None
    return {"name": name, "number": number}


def save_emergency_contact(path: str, name: str, number: str) -> dict | None:
    """Save the emergency contact. None when the number looks invalid."""
    number = re.sub(r"[\s\-]", "", (number or "").strip())
    name = (name or "").strip()
    if not name or not re.fullmatch(r"\+?\d{10,15}", number):
        return None
    contact = {"name": name, "number": number}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(contact, f, indent=2)
    except OSError:
        return None
    return contact


def parse_emergency_contact(text: str) -> tuple[str, str] | None:
    """Parse "emergency contact mom 9876543210" -> ("mom", "9876543210")."""
    low = (text or "").strip().lower()
    match = _NUMBER_RE.search(low)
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


def build_sos_message(user_name: str, location_text: str | None) -> str:
    """The SOS text: who, what, and where (when location is known)."""
    text = (
        f"EMERGENCY SOS from {user_name}: I need help. "
        "Please call me as soon as you can."
    )
    if location_text:
        text += f" My location: {location_text}."
    return text
