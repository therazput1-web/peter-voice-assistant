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
    """Return the handler for ``query``.

    First match wins — except when a later handler's trigger phrase
    strictly contains the first matched phrase: the longer phrase is
    the more specific form of the same intent, so it wins.
    ("delete everything you know about me" contains "about me", so
    the wipe handler wins over ``about_user``; "what is the time"
    still reaches ``tell_time`` because no longer trigger contains
    "time" — "what is" does not contain it. The same rule fixes
    the whole shadowing family: "my deadlines" lists instead of
    adding, "exam kitne din" counts down instead of telling the
    date, "din ka summary" opens the diary.)
    """
    first_handler = None
    first_keyword: str | None = None
    best_handler = None
    best_keyword: str | None = None
    for entry in COMMANDS:
        for keyword in entry["keywords"]:
            if not keyword or keyword not in query:
                continue
            if first_handler is None:
                first_handler = entry["handler"]
                first_keyword = keyword
            if (
                first_keyword is not None
                and len(keyword) > len(first_keyword)
                and first_keyword in keyword
                and (best_keyword is None or len(keyword) > len(best_keyword))
            ):
                best_handler = entry["handler"]
                best_keyword = keyword
    if best_handler is not None:
        return best_handler
    return first_handler


def list_commands():
    """(trigger words, description) for every registered skill."""
    return [(entry["keywords"], entry["description"]) for entry in COMMANDS]


class StopAssistant(Exception):
    """Raised by a handler when Peter should exit."""
