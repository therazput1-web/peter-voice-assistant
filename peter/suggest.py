"""Did-you-mean suggestions for unrecognised commands (v3.3.0).

When Peter does not understand a command, guessing the closest known
command is much friendlier than a flat "I did not understand". The
matcher is pure ``difflib`` over the registered trigger phrases, so it
works in ``--text`` mode and in tests without a microphone.

A suggestion is only offered when it is close enough; otherwise the
caller falls back to the plain "unknown" reply.

PETER 6.0 Phase 2, F1 (held-out findings): the suggester used to fire
on legitimate commands, so both tiers are gated at the root:

* Phrase tier: the ratio is computed in *query-first* order
  (``SequenceMatcher(None, query, phrase)``). ``difflib.
  get_close_matches`` scores phrase-first, which inflates
  containment ("tell me another one" scores 0.743 against "tell me
  about me" phrase-first, but only 0.686 query-first). The bar is
  0.70: "set a thing" -> "set a timer" (0.727) and "rember this" ->
  "remember the" (0.783) still suggest, while "tell me another one"
  (0.686), "pranam" (0.667) and "ram ram" (0.625) do not. A phrase
  whose words already appear, in order, inside a longer query is
  never a suggestion either: "tu kaun ba" contains "tu kaun" (0.824)
  but the user said something more, not a mistyped "tu kaun".
* Word tier: it exists to correct *typos* in short commands, so it
  never fires on a word that is already a real word, already a
  command token, or part of a longer sentence. An exact word/token
  match is therefore skipped outright ("have", "and", "one", "kaun",
  "date" and "email" are all real words that happen to be command
  tokens), and a near-miss needs ratio >= 0.88 — that admits only a
  one-letter insertion/deletion in a word of four or more letters
  ("quit" -> "quiet", 0.889; "wether" -> "weather", 0.923) and
  excludes three-letter collisions ("car" -> "char", "pay" ->
  "play", "and" -> "band", "pen" -> "open", all 0.857). Single-word
  typos ("tine" -> "time", 0.75) are caught by the phrase tier.
"""

from __future__ import annotations

import difflib

#: Phrase-tier bar (query-first ratio, see module docstring).
MIN_RATIO = 0.70
#: Word-tier bar for near-misses only; exact matches are skipped
#: outright (see :func:`suggest_command`). 0.88 admits a
#: one-letter insertion/deletion in a 4+ letter word ("quit" ->
#: "quiet" is 0.889) and excludes 3-letter collisions ("car" ->
#: "char", "pay" -> "play", "and" -> "band" are all 0.857).
MIN_WORD_RATIO = 0.88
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


def _phrase_words_contained(phrase_words: list[str],
                            query_words: list[str]) -> bool:
    """True when every word of the phrase appears, in order, in the
    query. The user then already said the whole suggested command
    (plus more) — they did not mistype it."""
    idx = 0
    for word in query_words:
        if idx < len(phrase_words) and word == phrase_words[idx]:
            idx += 1
    return idx == len(phrase_words)


def suggest_command(query: str, commands) -> str | None:
    """Closest known command phrase for ``query``, or None.

    ``commands`` is an iterable of (keywords, description) pairs like
    :func:`peter.skills.list_commands` returns, or a plain iterable of
    trigger phrases. Matching is done per phrase and per word, so both
    "wether" (a typo of "weather") and "tine" (a typo of "time") find
    their command — while a legitimate command, a longer sentence, or
    a word that is already a real word / command token never gets a
    suggestion (F1, see the module docstring).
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
    query_words = query.split()
    # Whole-phrase match first ("set a timr" -> "set a timer").
    # The ratio is computed query-first on purpose: difflib's
    # get_close_matches scores phrase-first, which inflates
    # containment ("tell me another one" vs "tell me about me" is
    # 0.743 phrase-first but 0.686 query-first — below the bar).
    # Candidates are ranked by that ratio; a candidate is skipped
    # when the query already contains its words in order and says
    # more ("tu kaun ba" contains "tu kaun").
    ranked = sorted(
        ((difflib.SequenceMatcher(None, query, phrase).ratio(), phrase)
         for phrase in phrases),
        key=lambda item: item[0],
        reverse=True,
    )
    for ratio, phrase in ranked:
        if ratio < MIN_RATIO:
            break
        phrase_words = phrase.split()
        if (len(query_words) > len(phrase_words)
                and _phrase_words_contained(phrase_words, query_words)):
            continue
        return phrase
    # Word-level match ("wether" -> "weather", "quit" -> "quiet").
    # Near-misses only: a word that exactly equals a token is a
    # real word (or already a command word), not a typo, so exact
    # matches are skipped outright. The 0.88 bar admits only a
    # one-letter insertion/deletion in a 4+ letter word.
    best: tuple[float, str] | None = None
    for word in query_words:
        if len(word) < 3:
            continue
        if word in _WORD_STOPWORDS:
            continue
        for phrase in phrases:
            for token in phrase.split():
                if word == token:
                    continue
                if abs(len(word) - len(token)) > MAX_WORD_LEN_DIFF:
                    continue
                ratio = difflib.SequenceMatcher(None, word, token).ratio()
                if ratio >= MIN_WORD_RATIO and (best is None or ratio > best[0]):
                    best = (ratio, phrase)
    return best[1] if best else None
