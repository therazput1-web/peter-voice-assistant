"""Moved verbatim from android/peter_android.py (Phase 7.1).

Extracted with extract.py (AST source segments); behaviour
unchanged. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations

import hashlib
import json
import re
from pa_core.pin import verify_pin as _verify_pin_new



def pin_sha256(pin: str) -> str:
    """Legacy unsalted SHA-256 (kept for migration checks only).

    New PINs are stored with :func:`hash_pin` (salted scrypt /
    Argon2id). Do not use this for new hashes.
    """

    return hashlib.sha256(pin.encode("utf-8")).hexdigest()


def verify_pin(pin: str, expected_hash: str) -> bool:
    """Verify against a new salted hash or a legacy SHA-256 hash."""
    return _verify_pin_new(pin, expected_hash)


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


def build_sos_message(user_name: str, location_text: str | None) -> str:
    """The SOS text: who, what, and where (when location is known)."""
    text = (
        f"EMERGENCY SOS from {user_name}: I need help. "
        "Please call me as soon as you can."
    )
    if location_text:
        text += f" My location: {location_text}."
    return text
