"""Did-you-mean suggestions for unrecognised commands (v3.3.0).

When Peter does not understand a command, guessing the closest known
command is much friendlier than a flat "I did not understand". The
matcher is pure ``difflib`` over the registered trigger phrases, so it
works in ``--text`` mode and in tests without a microphone.

A suggestion is only offered when it is close enough (ratio >= 0.6);
otherwise the caller falls back to the plain "unknown" reply.
"""

from __future__ import annotations

import difflib

MIN_RATIO = 0.6


def _normalise(text: str) -> str:
    return " ".join(text.strip().lower().split())


def suggest_command(query: str, commands) -> str | None:
    """Closest known command phrase for ``query``, or None.

    ``commands`` is an iterable of (keywords, description) pairs like
    :func:`peter.skills.list_commands` returns, or a plain iterable of
    trigger phrases. Matching is done per phrase and per word, so both
    "wether" (a typo of "weather") and "tine" (a typo of "time") find
    their command.
    """
    query = _normalise(query)
    if not query:
        return None
    phrases: list[str] = []
    for entry in commands:
        if isinstance(entry, (list, tuple)) and entry and isinstance(entry[0], (list, tuple)):
            phrases.extend(_normalise(word) for word in entry[0] if word)
        elif isinstance(entry, str):
            phrases.append(_normalise(entry))
        elif isinstance(entry, (list, tuple)):
            phrases.extend(_normalise(word) for word in entry if isinstance(word, str))
    if not phrases:
        return None
    # Whole-phrase match first ("set a timr" -> "set a timer").
    close = difflib.get_close_matches(query, phrases, n=1, cutoff=MIN_RATIO)
    if close:
        return close[0]
    # Word-level match ("wether" -> "weather", "tine" -> "time").
    best: tuple[float, str] | None = None
    for word in query.split():
        for phrase in phrases:
            for token in phrase.split():
                ratio = difflib.SequenceMatcher(None, word, token).ratio()
                if ratio >= MIN_RATIO and (best is None or ratio > best[0]):
                    best = (ratio, phrase)
    return best[1] if best else None
