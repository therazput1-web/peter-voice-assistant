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
#: Word-level matches need a stricter bar than whole phrases: difflib
#: rewards substring containment, so "unknown" scores 0.73 against
#: "know" and "fizzle" 0.80 against "file" — any three-word gibberish
#: then "suggests" a real command, including destructive ones
#: ("delete everything you know about me"). A real typo changes
#: one or two letters, so the lengths stay within one: that guard
#: plus ratio >= 0.75 keeps "tine" -> "time" (0.75) and "wether" ->
#: "weather" (0.92) while gibberish suggests nothing.


MIN_WORD_RATIO = 0.75
MAX_WORD_LEN_DIFF = 1

#: Function words the word-level matcher must not "correct" on. A
#: lone generic word exactly matches a token in half the command
#: phrases — "tell" in "tell me about me", "how" in "how many
#: words" — so an unrouted query ("today ki date tell",
#: "5 plus 3 how much") gets a confident wrong suggestion instead
#: of falling through honestly (b24/b26, 30 Nov 2026). Typo
#: correction ("tine" -> "time", "wether" -> "weather") only needs
#: content words, so these are skipped at the word level; the
#: whole-phrase match above is untouched.
_WORD_STOPWORDS = frozenset({
    "tell", "how", "what", "is", "are", "was", "were", "me", "my",
    "the", "a", "an", "do", "you", "your", "to", "in", "on", "for",
    "please", "it", "its", "this", "that",
})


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
    # Stricter than the whole-phrase cutoff: a typo is one or two
    # changed letters, so the word and the token must be near the
    # same length, or substring containment ("unknown" has "know"
    # inside it) suggests nonsense — see MIN_WORD_RATIO above.
    best: tuple[float, str] | None = None
    for word in query.split():
        if len(word) < 3:
            continue
        if word in _WORD_STOPWORDS:
            continue
        for phrase in phrases:
            for token in phrase.split():
                if abs(len(word) - len(token)) > MAX_WORD_LEN_DIFF:
                    continue
                ratio = difflib.SequenceMatcher(None, word, token).ratio()
                if ratio >= MIN_WORD_RATIO and (best is None or ratio > best[0]):
                    best = (ratio, phrase)
    return best[1] if best else None
