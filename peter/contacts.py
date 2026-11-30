"""Call contacts by name (v3.3.0).

Laptop: contacts live in a local ``contacts.json`` (gitignored, never
pushed) next to the project — ``contacts.example.json`` shows the
format. Phone: the same matching runs over the contacts returned by
Termux:API ``termux-contact-list`` (see ``android/peter_android.py``).

Matching is fuzzy (``difflib``) so "mom", "mummy" and "mama" can all
find the same contact when they are close enough; an exact-name match
always wins. Nothing here ever dials by itself — the caller still
opens the dialler and the user presses Call.
"""

from __future__ import annotations

import difflib
import json
import os
import re

CONTACTS_FILE = "contacts.json"
CONTACTS_EXAMPLE_FILE = "contacts.example.json"

MIN_RATIO = 0.55


def load_contacts(path: str, store=None) -> list[dict]:
    """Contacts from a JSON file: [{"name": ..., "number": ...}].

    Returns [] when the file is missing or broken. Entries without a
    name or a number are dropped.

    Phase 2 (A2.11): with ``store`` the contacts come from
    ``peter.db`` once it holds them (or the JSON file is gone);
    otherwise the JSON file is read, exactly as before.
    """
    if store is not None:
        from .store import table_has_rows

        if table_has_rows(store, "contacts") or not os.path.exists(path):
            rows = store.conn.execute(
                "SELECT name, phone FROM contacts ORDER BY name"
            ).fetchall()
            return [
                {"name": r["name"], "number": r["phone"]} for r in rows
            ]
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    contacts = []
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        entries = [
            {"name": name, "number": number}
            for name, number in data.items()
        ]
    else:
        return []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name", "")).strip()
        number = str(entry.get("number", "")).strip()
        if name and number:
            contacts.append({"name": name, "number": number})
    return contacts


def _score(name: str, needle: str) -> float:
    """How well ``needle`` matches a contact ``name`` (0..1)."""
    name = name.strip().lower()
    needle = needle.strip().lower()
    if not name or not needle:
        return 0.0
    if needle == name:
        return 1.0
    if needle in name or name in needle:
        return 0.9
    best = difflib.SequenceMatcher(None, needle, name).ratio()
    for token in name.split():
        best = max(best, difflib.SequenceMatcher(None, needle, token).ratio())
    return best


def find_contact(name: str, contacts: list[dict]) -> dict | None:
    """Best matching contact for ``name``, or None when nothing is close."""
    needle = (name or "").strip().lower()
    if not needle or not contacts:
        return None
    scored = sorted(
        ((entry, _score(entry.get("name", ""), needle)) for entry in contacts),
        key=lambda item: item[1],
        reverse=True,
    )
    best, score = scored[0]
    return best if score >= MIN_RATIO else None


def find_contacts(name: str, contacts: list[dict]) -> list[dict]:
    """All contacts close to ``name``, best first (for "which one?" asks)."""
    needle = (name or "").strip().lower()
    if not needle or not contacts:
        return []
    scored = sorted(
        ((entry, _score(entry.get("name", ""), needle)) for entry in contacts),
        key=lambda item: item[1],
        reverse=True,
    )
    return [entry for entry, score in scored if score >= MIN_RATIO]


def add_contact(store, name: str, number: str) -> bool:
    """Store one contact in ``peter.db`` (Phase 2, A2.11).

    Contacts were previously hand-edited JSON only; the store is the
    place new contacts go once the domain is migrated. False when
    the name/number is empty.
    """
    name = (name or "").strip()
    number = (number or "").strip()
    if not name or not number:
        return False
    store.conn.execute(
        "INSERT INTO contacts(name, phone) VALUES (?, ?)", (name, number)
    )
    store.conn.commit()
    return True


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
