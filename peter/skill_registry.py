"""Command-handler registry (moved verbatim from ``peter/skills.py``).

The shared ``COMMANDS`` list plus the ``@command`` decorator,
``find_handler`` / ``list_commands`` lookups and ``StopAssistant``.
``peter/skills.py`` and the split-out skill modules (``peter/extras.py``,
``peter/skills_services.py``, ...) all register into this one list, so
handler order — first match wins — is unchanged by the split.
"""

from __future__ import annotations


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
