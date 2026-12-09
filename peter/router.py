"""Confidence-based router (Phase 1, F1.9).

Replaces the keyword-order router (``skills.find_handler``: first
keyword match wins, order of ``COMMANDS`` decides everything). Every
registered tool is SCORED against the query and the best-scoring tool
wins — a new keyword can no longer shadow an old command silently.

Scoring (deterministic, no model): each matched keyword contributes
by kind — an exact multi-word phrase scores 0.9, a single word 0.6,
or 0.9 when it is the bare topic word of a short query ("time" in
"time ka ba") — plus 0.1 per additional distinct matched keyword,
capped at 1.0. Single words match on word boundaries ("time" does
not fire on "sometimes").
``route`` returns the best tool when its confidence clears
``CONFIDENCE_THRESHOLD``; when the top two tools are within
``AMBIGUITY_MARGIN`` the result is ambiguous and the caller falls
back to the legacy router (Phase 2 adds the ask-before-guessing
clarification flow, A2.5).

Phonetic / fuzzy normalisation (PETER 5.0, Phase 3, task 3.3):
before scoring, the query passes through :func:`fuzzy_normalize`,
which corrects misspelled command words ("tyme" -> "time", "calculet"
-> "calculate", "convirt" -> "convert") by edit distance + Soundex
against the known command vocabulary. A high-confidence correction
EXECUTES the skill: the query arrives at the router already fixed,
so it never falls through to a "Did you mean …?" suggestion (which
the benchmark scores as a failure). Words that are already known —
the command vocabulary plus common English words — are never
"corrected", so real words ("sun", "new", "top") are left alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .tools.registry import Tool, all_tools

#: Route only when the best tool is at least this confident.
CONFIDENCE_THRESHOLD = 0.5
#: Top-two gap below this means "ambiguous, do not guess".
AMBIGUITY_MARGIN = 0.1

# ---------------------------------------------------------------------------
# Phonetic / fuzzy normalisation (PETER 5.0, Phase 3, task 3.3)
# ---------------------------------------------------------------------------

#: Extra vocabulary the dynamic builders cannot see: unit words,
#: spoken-operator words, time words and command verbs that appear
#: in queries but are not (only) tool/skill keywords. These are
#: correction TARGETS, never words to correct away.
_EXTRA_VOCABULARY = frozenset({
    # Units (length / weight / temperature, incl. abbreviations).
    "mm", "millimetre", "millimetres", "millimeter", "millimeters",
    "cm", "centimetre", "centimetres", "centimeter", "centimeters",
    "m", "metre", "metres", "meter", "meters",
    "km", "kilometre", "kilometres", "kilometer", "kilometers",
    "inch", "inches", "foot", "feet", "ft",
    "yard", "yards", "yd", "mile", "miles", "mi",
    "mg", "milligram", "milligrams", "g", "gram", "grams", "gm",
    "kg", "kilogram", "kilograms", "oz", "ounce", "ounces",
    "lb", "lbs", "pound", "pounds",
    "celsius", "fahrenheit", "kelvin",
    # Spoken operators / maths words.
    "plus", "minus", "times", "multiply", "multiplied", "divide",
    "divided", "over", "squared", "cubed", "percent", "percentage",
    "square", "cube", "root", "sqrt", "prime", "power",
    # Time words.
    "today", "tomorrow", "yesterday", "morning", "afternoon",
    "evening", "night", "midnight", "noon",
    # Calendar words (month / weekday names are routing targets so
    # a misspelled month corrects instead of landing on a near
    # command word: "mach" -> "march", not "make"; "febuary" ->
    # "february", "janury" -> "january". The date skill answers
    # "days in February 2028" / "what day is 1 January 2027" once
    # the month name is right.)
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november",
    "december",
    "monday", "tuesday", "wednesday", "thursday", "friday",
    "saturday", "sunday",
    # Command verbs / nouns that name an intent on their own.
    "calculate", "convert", "flip", "coin", "joke", "weather",
    "alarm", "timer", "hello", "namaste", "time", "date", "day",
})

#: Common English words that must NEVER be typo-corrected. A short
#: real word can sit one or two edits from a command word ("sun" is
#: two edits from "sunao", "new" one from "news", "top" one from
#: "stop") — without this list the corrector would mangle ordinary
#: queries. Only words in the command vocabulary are ever corrected
#: towards; everything here is left exactly as the user said it.
_COMMON_WORDS = frozenset({
    "a", "an", "the", "i", "you", "he", "she", "it", "we", "they",
    "me", "him", "her", "us", "them", "my", "your", "his", "its",
    "our", "their", "this", "that", "these", "those", "there",
    "here", "who", "whom", "whose", "which", "what", "when",
    "where", "why", "how", "is", "am", "are", "was", "were", "be",
    "been", "being", "do", "does", "did", "have", "has", "had",
    "can", "could", "will", "would", "shall", "should", "may",
    "might", "must", "and", "or", "but", "if", "then", "so", "as",
    "at", "by", "for", "from", "in", "into", "of", "on", "to",
    "with", "about", "over", "under", "not", "no", "yes", "please",
    "thanks", "thank", "sorry", "ok", "okay",
    "one", "two", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten", "eleven", "twelve", "twenty", "thirty",
    "hundred", "thousand", "first", "second", "third",
    "monday", "tuesday", "wednesday", "thursday", "friday",
    "saturday", "sunday", "january", "february", "march", "april",
    "june", "july", "august", "september", "october", "november",
    "december", "week", "month", "year",
    "get", "got", "give", "take", "make", "say", "said", "tell",
    "know", "think", "see", "saw", "come", "came", "go", "went",
    "want", "need", "like", "love", "work", "live", "look", "find",
    "ask", "put", "show", "send", "call", "buy", "sell", "pay",
    "run", "walk", "eat", "drink", "sleep", "read", "write",
    "speak", "talk", "listen", "watch", "learn", "teach", "help",
    "open", "close", "start", "stop", "play",
    "sun", "moon", "star", "sky", "rain", "snow", "wind", "water",
    "food", "house", "home", "school", "book", "song", "music",
    "movie", "game", "phone", "computer", "car", "bus", "train",
    "city", "country", "world", "people", "person", "man", "woman",
    "madam", "madame", "sir", "gentleman", "lady",
    "child", "friend", "family", "mother", "father", "brother",
    "sister", "boy", "girl", "dog", "cat", "bird", "fish",
    "new", "old", "big", "small", "good", "bad", "hot", "cold",
    "fast", "slow", "long", "short", "high", "low", "happy", "sad",
    "red", "blue", "green", "black", "white", "yellow",
    "day", "way", "top", "far", "all", "any", "some", "more",
    "most", "other", "same", "only", "own", "very", "just",
    "also", "than", "too", "now", "once", "again",
    "something", "anything", "everything", "nothing", "someone",
    "anyone", "everyone", "nobody",
    "don't", "can't", "won't", "isn't", "aren't", "wasn't",
    "weren't", "didn't", "doesn't", "couldn't", "shouldn't",
    "wouldn't", "it's", "that's", "what's", "i'm", "you're",
    "we're", "they're", "here's", "there's", "let's", "i've",
    "you've", "we've", "i'll", "you'll", "he'll", "she'll",
    "we'll", "they'll", "i'd", "you'd", "he'd", "she'd",
    "london", "paris", "delhi", "mumbai", "france", "india",
    "england", "america", "tokyo", "japan", "china", "berlin",
    "germany", "italy", "spain", "york",
    # Real English words the google-10000 list misses (same gap
    # "madam"/"madame" fill above): "dune" was corrected to "din"
    # (the date keyword) and "trays" to "track" — both two-edit
    # Soundex matches that rewrote ordinary words ("remember my
    # favourite movie is dune" stored "din"). "maths" and "poses"
    # are the same class ("maths" -> "mass", "poses" -> "ports").
    # "hobbit" is a dictionary noun (Tolkien's race) and a famous
    # book title: it was corrected to "habit" (the habit-tracker
    # keyword), so "remember my favourite book is the hobbit"
    # stored "the habit".
    "dune", "maths", "poses", "trays", "hobbit",
})

#: Hinglish pronouns that are known words but never correction
#: targets (see :func:`_build_vocabulary`).
_NON_TARGET_WORDS = frozenset({"tum", "ho"})

#: Indian-English loanwords and everyday words that the google-10000
#: list misses. They are real words — mostly food, drink and transport
#: nouns that show up as expense categories ("kharcha 100 chai") —
#: and the corrector must never rewrite them: "chai" sits two edits
#: from the Hindi number word "chhe" with the same Soundex, so it
#: was "corrected" to "chhe" and then number-swapped to "6"
#: ("Saved 100.0 rupees for 6."). The same class mangled "roti" ->
#: "root", "daal" -> "daily", "chaat" -> "chaar" (4), "sari" ->
#: "share" and "paan" -> "paani" before this set existed. These are
#: never-correct words only, never correction targets.
_INDIAN_WORDS = frozenset({
    "adrak", "aloo", "appam", "auto", "baingan", "barfi", "bhel",
    "bhaji", "bhindi", "biryani", "bhatura", "chaat", "chai",
    "chivda", "chole", "daal", "dal", "dhaba", "dhania", "dhaniya",
    "dhokla", "dosa", "elaichi", "falooda", "farsan", "ghee",
    "gobi", "gulab", "haldi", "halwa", "idli", "jalebi", "jamun",
    "jeera", "karela", "kebab", "khakra", "khandvi", "kheer",
    "kulfi", "kurta", "ladoo", "lassi", "lehsun", "masala",
    "methi", "misal", "naan", "nimbu", "paan", "palak", "paneer",
    "paratha", "pav", "poha", "poori", "pudina", "puri", "puttu",
    "pyaaz", "rabri", "rajma", "rasam", "rasgulla", "rickshaw",
    "roti", "sabji", "sabzi", "sambar", "samosa", "sari", "sev",
    "tamatar", "thali", "thepla", "upma", "usal", "uttapam",
    "vada",
})

#: Cached command vocabulary (built lazily; None until first use).
_COMMAND_VOCABULARY: frozenset | None = None
#: Cached known-words set (vocabulary + phrase words + common words).
_KNOWN_WORDS: frozenset | None = None
#: Words from Hinglish intent phrases: known, but never targets.
_PHRASE_WORDS: frozenset = frozenset()


def _build_vocabulary() -> tuple[frozenset, frozenset]:
    """(correction targets, phrase-only words), from keyword tables.

    Targets are the content words Peter routes on: tool keywords +
    skill/extras COMMANDS keywords (phrases split into words) + the
    Hinglish word tables + the Hindi word table + the static extras
    above. Function words ("with", "can", "same", "what") stay
    targets — excluding them once broke "wut" -> "what" (the only
    soundex-matching candidate left was "web"). They are kept in
    check by the other rules instead: a real word never reaches
    word-level correction at all (the wordlist guard), the
    Soundex preference separates "plus" from "plan", and the
    phrase-completion tier separates "coin" from "can". The one
    group deliberately NOT targets is :data:`_NON_TARGET_WORDS` —
    the Hinglish pronouns "tum"/"ho", which name no tool on their
    own and attract typos of topic words ("tym" is "time", not
    "tum"). Hindi NUMBER words are likewise known but not targets
    (see :func:`number_words`): "chae" is one edit from "chhe"
    (6) and "char" (4), so a typo must never correct into one.

    Anything in the target set is a legal correction target;
    anything outside the known set is a candidate for correction.
    Import failures fall back to the static tables alone — routing
    must never break because a vocabulary source failed to load.
    The fallback catches only ``(ImportError, AttributeError,
    TypeError, KeyError)`` — the realistic failure modes of an
    import plus a dict/attribute walk — never a bare ``Exception``
    (PETER 5.0 Phase 3: the 12 broad handlers the normaliser
    originally shipped with were narrowed to these types so
    ``tests/test_wave6.py`` keeps passing and real bugs are not
    swallowed).
    """
    words: set[str] = set(_EXTRA_VOCABULARY)
    phrase_words: set[str] = set()
    try:
        from . import tools as _tools_pkg  # noqa: F401

        for tool in all_tools():
            for keyword in tool.keywords:
                words.update(keyword.lower().split())
    except (ImportError, AttributeError, TypeError, KeyError):
        pass
    try:
        # Importing skills + extras registers every handler into
        # skill_registry.COMMANDS (extras registers on import).
        from . import extras as _extras_pkg  # noqa: F401
        from . import skills as _skills_pkg  # noqa: F401
        from .skill_registry import COMMANDS as _COMMANDS

        for entry in _COMMANDS:
            for keyword in entry["keywords"]:
                words.update(keyword.lower().split())
    except (ImportError, AttributeError, TypeError, KeyError):
        pass
    try:
        from .features import HINDI_WORDS as _HINDI_WORDS

        words.update(_HINDI_WORDS)
        words.update(v for v in _HINDI_WORDS.values() if v)
    except (ImportError, AttributeError, TypeError, KeyError):
        pass
    try:
        from .hinglish import _PHRASES, MIXED_WORDS, NUMBER_WORDS

        words.update(MIXED_WORDS)
        words.update(v for v in MIXED_WORDS.values() if v)
        words.update(NUMBER_WORDS)
        words.update(v for v in NUMBER_WORDS.values() if v)
        for phrase in _PHRASES:
            phrase_words.update(phrase.split())
    except (ImportError, AttributeError, TypeError, KeyError):
        pass
    targets = frozenset(
        w for w in words
        if w and w.isalpha() and w not in _NON_TARGET_WORDS
        and w not in number_words()
    )
    return targets, frozenset(
        w for w in phrase_words if w and w.isalpha())


def known_command_words() -> frozenset:
    """Cached command vocabulary (correction targets)."""
    global _COMMAND_VOCABULARY, _PHRASE_WORDS
    if _COMMAND_VOCABULARY is None:
        _COMMAND_VOCABULARY, _PHRASE_WORDS = _build_vocabulary()
    return _COMMAND_VOCABULARY


#: Cached Hindi number words (built lazily; None until first use).
_NUMBER_WORDS: frozenset | None = None


def number_words() -> frozenset:
    """Hindi number words ("ek", "do", "paanch", "chhe", "char", ...).

    Known words — a correctly typed number word is never
    "corrected" — but NOT correction targets. A typo must never be
    corrected INTO a number: "chae" is one edit from "chhe" (6)
    and from "char" (4), so "kharcha 100 chae" became "expense
    100 6" (mp77); "chai" itself was the same failure one letter
    earlier. No benchmark prompt needs a fuzzy correction into a
    number word — they are always typed exactly ("paanch plas
    teen", "aath times saat") — and a typo'd number word degrades
    gracefully (the timer asks "For how long?") instead of
    inventing a different number.
    """
    global _NUMBER_WORDS
    if _NUMBER_WORDS is None:
        try:
            from .hinglish import NUMBER_WORDS as _NW

            _NUMBER_WORDS = frozenset(
                w for w in _NW if w and w.isalpha())
        except (ImportError, AttributeError, TypeError, KeyError):
            _NUMBER_WORDS = frozenset()
    return _NUMBER_WORDS


#: Cached English wordlist (built lazily; None until first use).
_ENGLISH_WORDS: frozenset | None = None


def english_words() -> frozenset:
    """The 10,000 most common English words (:mod:`peter.wordlist`).

    This is the "real word" guard: a token in here is genuine
    English and is never typo-corrected, however close it sits to a
    command word ("cab" is two edits from "cube", "booking" splits
    into "book"+"ing", "prepare" into "par"+"par" — all three are
    real words and must survive normalisation untouched). When the
    wordlist module cannot be imported, the built-in
    :data:`_COMMON_WORDS` is the fallback — the guard degrades to
    the most common words instead of disappearing.
    """
    global _ENGLISH_WORDS
    if _ENGLISH_WORDS is None:
        try:
            from .wordlist import ENGLISH_WORDS as _WORDS

            _ENGLISH_WORDS = frozenset(_WORDS)
        except (ImportError, AttributeError, TypeError, KeyError):
            _ENGLISH_WORDS = _COMMON_WORDS
    return _ENGLISH_WORDS


def known_words() -> frozenset:
    """Cached never-correct set: targets + phrase words + English.

    A word in here is already valid — a command word, a Hinglish
    word, or a genuine English word — and the corrector leaves it
    exactly as the user said it.
    """
    global _KNOWN_WORDS
    if _KNOWN_WORDS is None:
        _KNOWN_WORDS = (
            known_command_words() | _PHRASE_WORDS | _COMMON_WORDS
            | english_words() | _INDIAN_WORDS | number_words()
        )
    return _KNOWN_WORDS


#: Cached Hindi-word target set (built lazily; None until first use).
_HINDI_TARGETS: frozenset | None = None


def _hindi_targets() -> frozenset:
    """Hindi words that may be correction targets (HINDI_WORDS +
    MIXED_WORDS + NUMBER_WORDS keys only — the Romanized Hindi
    spellings, not their English translations). Corrections INTO
    these are capped at one edit (see :func:`correction_candidates`):
    short Hindi words attract near-miss real words — "chai" is two
    edits from "chhe" (6) — and a one-letter typo is the only
    Hindi-word correction the benchmark ever needs ("samae" ->
    "samay", "tareek" -> "tareekh", "namste" -> "namaste"). The
    English values must NOT be in here: "samay" translates to
    "time", so including values would cap "tym" -> "time" (two
    edits) and break the benchmark's core typo cases.
    """
    global _HINDI_TARGETS
    if _HINDI_TARGETS is None:
        words: set[str] = set()
        try:
            from .features import HINDI_WORDS as _HINDI_WORDS

            words.update(_HINDI_WORDS)
        except (ImportError, AttributeError, TypeError, KeyError):
            pass
        try:
            from .hinglish import MIXED_WORDS, NUMBER_WORDS

            words.update(MIXED_WORDS)
            words.update(NUMBER_WORDS)
        except (ImportError, AttributeError, TypeError, KeyError):
            pass
        _HINDI_TARGETS = frozenset(
            w for w in words if w and w.isalpha())
    return _HINDI_TARGETS


#: Cached multi-word command phrases (built lazily).
_KNOWN_PHRASES: frozenset | None = None


def known_phrases() -> frozenset:
    """Cached multi-word command phrases ("flip a coin", "what is
    the time", "square root"). Used by the phrase-completion tier
    of :func:`fuzzy_normalize`: a real English word is only ever
    corrected when the correction completes one of these phrases.
    """
    global _KNOWN_PHRASES
    if _KNOWN_PHRASES is None:
        phrases: set[str] = set()

        def _add(raw: str) -> None:
            # Normalised: single spaces, no leading/trailing space,
            # at least two words. A keyword with a trailing space
            # ("tip " in extras.py) would otherwise match as a
            # one-word "phrase" and license nonsense corrections.
            clean = " ".join((raw or "").lower().split())
            if len(clean.split()) >= 2:
                phrases.add(clean)

        try:
            from . import tools as _tools_pkg  # noqa: F401

            for tool in all_tools():
                for keyword in tool.keywords:
                    _add(keyword)
        except (ImportError, AttributeError, TypeError, KeyError):
            pass
        try:
            from . import extras as _extras_pkg  # noqa: F401
            from . import skills as _skills_pkg  # noqa: F401
            from .skill_registry import COMMANDS as _COMMANDS

            for entry in _COMMANDS:
                for keyword in entry["keywords"]:
                    _add(keyword)
        except (ImportError, AttributeError, TypeError, KeyError):
            pass
        try:
            from .hinglish import _PHRASES as _HINGLISH_PHRASES

            for phrase, english in _HINGLISH_PHRASES.items():
                _add(phrase)
                _add(english)
        except (ImportError, AttributeError, TypeError, KeyError):
            pass
        _KNOWN_PHRASES = frozenset(phrases)
    return _KNOWN_PHRASES


#: Soundex letter -> code (American Soundex; vowels, h, w, y = none).
_SOUNDEX_CODES = {
    "b": "1", "f": "1", "p": "1", "v": "1",
    "c": "2", "g": "2", "j": "2", "k": "2", "q": "2", "s": "2",
    "x": "2", "z": "2",
    "d": "3", "t": "3",
    "l": "4",
    "m": "5", "n": "5",
    "r": "6",
}


def soundex(word: str) -> str:
    """Simplified American Soundex code (first letter + 3 digits).

    A vowel resets adjacency (so "bab" codes differently from
    "bb"); "h" and "w" do not (so "ash" and "ashe" agree). Only
    used as a tie-break / phonetic check for typo correction, never
    as the sole signal.
    """
    word = (word or "").strip().lower()
    if not word:
        return ""
    first = word[0].upper()
    prev = _SOUNDEX_CODES.get(word[0], "")
    digits: list[str] = []
    for ch in word[1:]:
        code = _SOUNDEX_CODES.get(ch, "")
        if code and code != prev:
            digits.append(code)
        # A vowel resets; h/w are transparent (prev unchanged).
        if code or ch not in "hw":
            prev = code
    return (first + "".join(digits) + "000")[:4]


def edit_distance(a: str, b: str) -> int:
    """Damerau-Levenshtein distance (optimal string alignment).

    An adjacent transposition counts as ONE edit ("daet" -> "date",
    "sqaure" -> "square"), which plain Levenshtein scores as two
    and would lose to the wrong word ("data", "share"). Returns 3
    when the words differ by more than 2 edits (the only thing
    callers need: "too far to be a typo"). Length difference alone
    settles most pairs without running the table.
    """
    if a == b:
        return 0
    if abs(len(a) - len(b)) > 2:
        return 3
    if not a:
        return len(b)
    if not b:
        return len(a)
    # Full table (words here are short, so clarity wins over the
    # rolling-row optimisation — and the transposition term needs
    # the cell two rows back, which a single previous row cannot
    # provide).
    rows = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for j in range(len(b) + 1):
        rows[0][j] = j
    for i in range(1, len(a) + 1):
        rows[i][0] = i
    for i, ca in enumerate(a, 1):
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            value = min(
                rows[i - 1][j] + 1,
                rows[i][j - 1] + 1,
                rows[i - 1][j - 1] + cost,
            )
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                # Adjacent transposition: one edit, not two.
                value = min(value, rows[i - 2][j - 2] + 1)
            rows[i][j] = value
    result = rows[len(a)][len(b)]
    return result if result <= 2 else 3


#: Longest word the corrector will touch (edit distance is capped).
_MAX_CORRECTION_DISTANCE = 2


def correction_candidates(
    word: str, vocabulary: frozenset | None = None, *,
    phrase_tier: bool = False,
) -> list[tuple[int, int, str]]:
    """Near-miss command words for ``word``, best first.

    A candidate passes every filter:

    - same first letter (typos rarely change the first letter);
    - Damerau distance <= 2 — except into a Hindi word, where the
      cap is 1 edit (short Hindi words attract near-miss real words
      at distance two: "chai" -> "chhe" -> 6);
    - length difference <= 1 for words of length <= 4, else <= 2.

    Soundex is a PREFERENCE, not a filter: within one distance,
    candidates whose Soundex matches the word come first ("plas"
    is "plus" P420, not "plan" P450). A non-matching candidate is
    still allowed when it is ONE edit away from a word of 4+
    letters — a single inserted coded consonant changes the
    Soundex completely ("mach" is one edit from "march", but M200
    vs M620, so Soundex alone would pick "make"; "calulate" is
    one edit from "calculate", C443 vs C424). At distance TWO a
    non-matching candidate is NEVER trusted: two edits is enough
    to turn one real word into another ("gmail" -> "goal",
    "patna" -> "patch", "sharma" -> "shared", "maths" -> "mass",
    "poses" -> "ports", "trays" -> "track", "tuhar" -> "that",
    "theek" -> "thank"), while every genuine two-edit typo the
    benchmark needs is a Soundex match ("wut" -> "what",
    "calculet" -> "calculate", "motivait" -> "motivate") and
    still corrects through the matching list.
    Three-letter tokens never take a non-matching correction:
    currency codes are three letters, and "inr" is one edit from
    "in" (which broke "convert 50 usd to inr"). A short token with
    no phonetic resemblance at distance two is an acronym, not a
    typo ("dbms" is two edits from "days", "sql" from "sun").

    With ``phrase_tier=True`` (correcting a REAL word by phrase
    completion only) the strict Soundex rule applies instead: a
    distance-1 candidate that merely looks alike must not rewrite
    a real word on phrase evidence alone ("boss" is one edit from
    "bots", which would complete "my bots" — but "my boss" is the
    real reading). The distance-1 allowance is for typos (words
    that are not words at all), not for real words.

    Results are ordered (distance, length difference, alphabetical),
    so the first entry is the deterministic best. Words shorter
    than 3 letters never have candidates ("do", "ki").
    """
    word = (word or "").strip().lower()
    if not word or len(word) < 3 or not word.isalpha():
        return []
    vocab = vocabulary if vocabulary is not None else known_command_words()
    target_soundex = soundex(word)
    found: list[tuple[int, int, str]] = []
    for candidate in vocab:
        if not candidate or candidate[0] != word[0]:
            continue
        length_diff = abs(len(word) - len(candidate))
        if length_diff > (1 if len(word) <= 4 else 2):
            continue
        distance = edit_distance(word, candidate)
        if distance > _MAX_CORRECTION_DISTANCE:
            continue
        # A correction into a Hindi word must be one edit away.
        # Short Hindi words attract near-miss real words at distance
        # two ("chai" -> "chhe", then number-swapped to "6"), while
        # every genuine Hindi-word typo is a single missing, added
        # or doubled letter ("samae" -> "samay", "namste" ->
        # "namaste").
        if distance > 1 and candidate in _hindi_targets():
            continue
        found.append((distance, length_diff, candidate))
    found.sort()
    matching = [c for c in found if soundex(c[2]) == target_soundex]
    if phrase_tier:
        # Strict Soundex rule for real words (see docstring): only
        # sound-alike candidates, with the long-word fallback.
        if matching:
            return matching
        if len(word) >= 5:
            return found
        return []
    # A non-matching candidate is allowed ONLY at distance 1 from a
    # word of 4+ letters (one inserted coded consonant changes the
    # Soundex: "mach" vs "march", "calulate" vs "calculate").
    # Three-letter tokens never take a non-matching correction
    # ("inr" is one edit from "in"). At distance 2 a non-matching
    # candidate is never trusted (see the docstring): two edits
    # turns one real word into another, while every genuine
    # two-edit typo is a Soundex match and corrects anyway.
    # Distance rules overall, so "mach" is "march" (1 edit) and not
    # "make" (2 edits); within one distance the Soundex match wins,
    # so "plas" is "plus" (P420) and not "plan" (P450).
    extra = [c for c in found
             if soundex(c[2]) != target_soundex
             and c[0] <= 1 and len(word) >= 4]
    if not matching and not extra:
        return []
    return sorted(matching + extra,
                  key=lambda c: (c[0],
                                 0 if soundex(c[2]) == target_soundex else 1,
                                 c[1], c[2]))


def fuzzy_correct_word(word: str,
                       vocabulary: frozenset | None = None) -> str | None:
    """Best correction for a misspelled command word, or None.

    A word is correctable only when it is NOT already known — a
    known word (command word, Hinglish word, or genuine English
    word from :func:`english_words`) is never "corrected" — and a
    candidate passes every filter in :func:`correction_candidates`.
    The deterministic best wins: smallest distance, then smallest
    length difference, then alphabetical (ties among spelling
    variants of one word — "kilometers" / "kilometres" / "kilometre"
    for "kilometrs" — are routing-equivalent, so any of them is a
    correct answer).
    """
    word = (word or "").strip().lower()
    if not word or len(word) < 3 or not word.isalpha():
        return None
    if word in known_words():
        return None
    # A token one edit from a loanword is probably a typo OF the
    # loanword, not of a command word: "chae" is one edit from
    # "chai" (tea) and from "char" (the char-code skill), and the
    # correct answer for "kharcha 100 chae" is to leave the note
    # alone (mp77), not to "correct" it to "char" or "chhe" (6).
    # Loanwords are never correction targets, so without this guard
    # the typo lands on the nearest command word. Genuine typos are
    # unaffected — no loanword sits within one edit of "samae",
    # "tareek", "mach" or "calculet", so they still correct.
    for loan in _INDIAN_WORDS:
        if loan[0] == word[0] and edit_distance(word, loan) <= 1:
            return None
    # A token one edit from a NUMBER word is probably a typo OF the
    # number word, not of a command word: "paach" is one edit from
    # "paanch" (5) and from "patch", and the correct answer is to
    # leave it alone — never to invent an unrelated English word
    # ("dass" is one edit from "das" (10) and from "days"). Number
    # words are never correction targets, so without this guard the
    # typo lands on the nearest command word. The cap is one edit,
    # like the loanword guard above: at two edits the token is
    # genuinely ambiguous ("pach" could be "paanch" or "patch"),
    # and a two-edit typo of a command word ("dayz" -> "days") must
    # still correct.
    for number in number_words():
        if number[0] == word[0] and edit_distance(word, number) <= 1:
            return None
    candidates = correction_candidates(word, vocabulary)
    return candidates[0][2] if candidates else None


#: A token that may be two command words run together ("squareroot").
_MIN_COMPOUND_LEN = 7


def _split_compound(token: str) -> str | None:
    """Split a run-together token into two command words, or None.

    BOTH halves must already be exact command words — no correction
    inside a split. Correcting inside a split invents words:
    "booking" split as "book"+"ing" with "ing" corrected to "inch",
    and "prepare" as "par"+"par", are both real words mangled by a
    guess. The benchmark case is exact halves ("squareroot" ->
    "square"+"root"), so nothing is lost. Prefers the longest left
    half. A token that is already a known word never reaches here.
    """
    if len(token) < _MIN_COMPOUND_LEN:
        return None
    vocab = known_command_words()
    best: tuple[int, str] | None = None
    for i in range(3, len(token) - 2):
        left, right = token[:i], token[i:]
        if len(right) < 3:
            continue
        if left in vocab and right in vocab:
            candidate = (-len(left), f"{left} {right}")
            if best is None or candidate < best:
                best = candidate
    return best[1] if best else None


def _short_phrase_candidates(word: str) -> list[tuple[int, int, str]]:
    """Distance-1 near-misses for a 2-letter token, phrase use only.

    Word-level correction of 2-letter tokens stays forbidden — two
    letters carry too little signal ("do" is a word, "od" is a typo
    of "odd", and only a known phrase can tell them apart). But
    inside phrase completion the phrase IS the disambiguator, so a
    2-letter token may correct there, and only at distance 1 with a
    matching Soundex (so "od" offers "odd" O300, not "or" O600).
    """
    word = (word or "").strip().lower()
    if not word or len(word) != 2 or not word.isalpha():
        return []
    target_soundex = soundex(word)
    found: list[tuple[int, int, str]] = []
    for candidate in known_command_words():
        if not candidate or candidate[0] != word[0]:
            continue
        if abs(len(word) - len(candidate)) > 2:
            continue
        if soundex(candidate) != target_soundex:
            continue
        distance = edit_distance(word, candidate)
        if distance > 1:
            continue
        found.append((distance, abs(len(word) - len(candidate)), candidate))
    found.sort()
    return found


def _phrase_correct(query: str, token: str, start: int, end: int) -> str | None:
    """Correct a REAL English word, but only by phrase completion.

    Some typos are real words in their own right ("con" is English
    for a scam — but "flip a con" means "flip a coin"). A real word
    is corrected only when exactly one candidate completes a known
    multi-word command phrase that OVERLAPS the corrected word
    ("flip a coin" spans the corrected "coin"). A phrase sitting
    elsewhere in the query does not count: in "what is the capital
    of france", "what is" must not license "the" -> "toh". Any
    other context leaves the word exactly as the user said it
    ("con artist" stays "con artist"). Returns the correction, or
    None when no single candidate completes an overlapping phrase.
    The same rule also covers 2-letter tokens ("even or od 7" ->
    "even or odd 7"): word-level correction refuses them, but a
    phrase completion at distance 1 is unambiguous.
    """
    candidates = correction_candidates(token, phrase_tier=True)
    if not candidates and len(token) == 2:
        candidates = _short_phrase_candidates(token)
    if not candidates:
        return None
    phrases = known_phrases()
    hits: list[str] = []
    for _distance, _length_diff, candidate in candidates:
        trial = query[:start] + candidate + query[end:]
        token_end = start + len(candidate)
        for phrase in phrases:
            at = trial.find(phrase)
            while at != -1:
                # The phrase must cover the corrected word itself.
                if at < token_end and at + len(phrase) > start:
                    if candidate not in hits:
                        hits.append(candidate)
                    break
                at = trial.find(phrase, at + 1)
    if len(hits) != 1:
        return None
    return hits[0]


_TOKEN_RE = re.compile(r"[a-z']+")


def _tion_correction(token: str, targets: frozenset) -> str | None:
    """ASR phonetic spelling: "direcshuns" for "directions".

    The "ti" in "-tion" is heard as "sh", so a spoken "directions"
    arrives as "direcshuns" — three edits away, past the fuzzy
    corrector's distance-2 cap. A token ending in "shun"/"shuns"
    is tried with "tion"/"tions"; it only counts when the result
    is a known command word, so a real word ending the same way
    ("fashion", "passion") is never rewritten — real words never
    reach this branch anyway — and a nonsense token ("shuns" ->
    "tions") stays untouched. PETER 6.0 Phase 6, mp75.
    """
    if token.endswith("shuns"):
        candidate = token[:-5] + "tions"
    elif token.endswith("shun"):
        candidate = token[:-4] + "tion"
    else:
        return None
    return candidate if candidate in targets else None


def fuzzy_normalize(query: str) -> str:
    """Correct misspelled command words in a query (idempotent).

    Three tiers, in order, per Latin token:

    1. **Already valid — untouched.** A command word, a Hinglish
       word, or a genuine English word passes through exactly as
       written. A normaliser that rewrites valid input ("cab" ->
       "cube") is worse than no normaliser.
    2. **Real word, phrase completion only.** A genuine English
       word is corrected only when the correction completes a known
       command phrase ("flip a con" -> "flip a coin").
    3. **Not a word — fuzzy correction.** A token that is no known
       word is corrected to its best near-miss command word, or
       split into two exact command words ("squareroot" ->
       "square root"). A phonetic "-shun" ending is first tried as
       "-tion" when that is a command word ("direcshuns" ->
       "directions").

    Numbers, operators, punctuation and Devanagari text pass through
    untouched, and correcting an already-correct query changes
    nothing — so running this twice (router + normalizer) is safe.
    """
    if not query:
        return query
    lowered = query.lower()
    known = known_words()
    targets = known_command_words()
    # Walk the tokens left to right, rebuilding the query as we go,
    # so the phrase-completion tier judges a token against the query
    # as corrected so far (not the raw query) when an earlier token
    # was already fixed.
    out: list[str] = []
    last = 0
    for match in _TOKEN_RE.finditer(lowered):
        token = match.group(0)
        out.append(lowered[last:match.start()])
        if token in targets or token in _PHRASE_WORDS:
            out.append(token)
        elif token in known:
            # Genuine English word: phrase completion only.
            prefix = "".join(out)
            fixed = _phrase_correct(
                prefix + lowered[match.start():], token,
                len(prefix), len(prefix) + len(token),
            )
            out.append(fixed if fixed is not None else token)
        else:
            fixed = None
            if len(token) == 2:
                # Two-letter tokens never get word-level correction
                # (too little signal), but they may complete a known
                # phrase: "even or od 7" -> "even or odd 7". The
                # phrase is the disambiguator; without one the token
                # is left exactly as said ("bm" has no phrase to
                # complete, so "bm 70 kg 175 cm" stays "bm").
                prefix = "".join(out)
                fixed = _phrase_correct(
                    prefix + lowered[match.start():], token,
                    len(prefix), len(prefix) + len(token),
                )
            if fixed is None:
                fixed = _tion_correction(token, targets)
            if fixed is None:
                fixed = fuzzy_correct_word(token)
            if fixed is not None:
                out.append(fixed)
            else:
                split = _split_compound(token)
                out.append(split if split is not None else token)
        last = match.end()
    out.append(lowered[last:])
    return "".join(out)


@dataclass(frozen=True)
class RouteResult:
    tool: Tool | None
    confidence: float
    ambiguous: bool
    candidates: tuple[tuple[Tool, float], ...] = ()


#: Articles carry no intent. A phrase keyword matches with an
#: article between its words — "add a habit" names the same tool
#: as "add habit", "record the task" the same as "record task"
#: (PETER 6.0 Phase 7). Only articles may sit in the gap: any
#: other word breaks the match, so "add a new habit" still does
#: not match "add habit", and a phrase never matches across a
#: topic word. Single-word keywords are untouched.
_ARTICLE_WORDS = frozenset({"a", "an", "the"})


def _phrase_match_start(query: str, keyword: str) -> int | None:
    """Char offset where phrase ``keyword`` starts in ``query``.

    Articles carry no intent on either side, so they are ignored
    in both the keyword and the query: "add a habit", "add habit"
    and "add the habit" all match the "add habit" keyword, and
    "add goal" matches "add a goal". The phrase's remaining words
    must appear in order and contiguously — any other word between
    them breaks the match, so "add a new habit" still does not
    match "add habit" (it matches "new habit" instead). Returns
    None when the phrase does not match.
    """
    words = [word for word in keyword.split()
             if word not in _ARTICLE_WORDS]
    if len(words) < 2:
        # A phrase that is only an article plus one content word
        # ("remember the") must NOT degenerate into a bare-word
        # match: "remember" alone would claim every recall question
        # ("what do you remember" tied recall 0.9 with remember
        # 0.9). Such keywords match by plain substring only (see
        # _keyword_matches) — "remember the meeting" still matches,
        # "what do you remember" does not.
        return None
    # (word, char offset) pairs, surrounding punctuation stripped
    # so a trailing full stop or comma does not break a match
    # ("what is the time?").
    tokens: list[tuple[str, int]] = []
    for match in re.finditer(r"\S+", query):
        word = match.group(0).strip(".,!?;:'\"()[]")
        if word:
            tokens.append((word, match.start()))
    start = None
    for index, (word, _at) in enumerate(tokens):
        if word == words[0]:
            start = index
            break
    if start is None:
        return None
    pos = start + 1
    for word in words[1:]:
        while pos < len(tokens) and tokens[pos][0] in _ARTICLE_WORDS:
            pos += 1
        if pos >= len(tokens) or tokens[pos][0] != word:
            return None
        pos += 1
    return tokens[start][1]


def _keyword_matches(query: str, keyword: str) -> bool:
    """Phrase or whole-word match for one keyword.

    Phrases match either as a plain substring — the historical
    behaviour, which also covers plural spill-over ("meri habit"
    inside "meri habits dikhao") — or word-by-word with articles
    ignored on both sides (see :func:`_phrase_match_start`):
    "add a habit" matches "add habit" and "add goal" matches
    "add a goal". Whole-word matching stops "time" firing on
    "sometimes". A single word does NOT match inside a dotted
    token ("hello" in "hello.py" is a filename, not a greeting —
    10.14: "hello.py" used to route to ``hello``; "generate file
    hello.py" only worked because the phrase tie-break rescued
    it). A trailing full stop ("hello.") is ordinary punctuation,
    not a dotted token, so only a dot followed by a letter
    disqualifies the match.
    """
    if " " in keyword:
        return (keyword in query
                or _phrase_match_start(query, keyword) is not None)
    match = re.search(r"\b" + re.escape(keyword) + r"\b", query)
    if match is None:
        return False
    after = match.end()
    if (after + 1 < len(query) and query[after] == "."
            and query[after + 1].isalpha()):
        return False
    before = match.start()
    return not (before >= 2 and query[before - 1] == "."
                and query[before - 2].isalnum())


def _first_match_pos(query: str, keywords: list[str]) -> int:
    """Earliest start index of any of ``keywords`` in ``query``.

    Used by the weak-tie rule in :func:`_route_attempt`: in a voice
    command the intent verb comes first ("translate hello to
    hindi" — "translate" at 0 is the command, "hello" at 10 is its
    content), so when two tools tie weakly the one named first
    wins. Returns ``len(query)`` when nothing matches (never
    happens for a scored tool).
    """
    best = len(query)
    for keyword in keywords:
        if " " in keyword:
            at = _phrase_match_start(query, keyword)
            if at is None:
                # Substring-only match (e.g. "meri habit" inside
                # "meri habits dikhao"): keep the old position.
                found = query.find(keyword)
                at = found if found != -1 else None
            if at is not None:
                best = min(best, at)
        else:
            match = re.search(r"\b" + re.escape(keyword) + r"\b", query)
            if match is not None:
                best = min(best, match.start())
    return best


#: Question-word phrases that name no topic of their own. A tool
#: that matched ONLY one of these must not outrank a tool that
#: matched a real topic word, and must not fire at all on a personal
#: question (where the answer has to come from the guard, not the web).
_GENERIC_QUESTION = frozenset({"what is", "who is"})


def _score(query: str, tool: Tool) -> tuple[float, list[str]]:
    """Score + the matched keywords (the demotion rule needs them)."""
    matched = [kw for kw in tool.keywords if kw and _keyword_matches(query, kw)]
    if not matched:
        return 0.0, []
    short_query = len(query.split()) <= 4
    best = 0.0
    for kw in matched:
        if " " in kw:
            value = 0.9
        elif short_query:
            # A bare topic word ("time") in a short query names the
            # tool as surely as a phrase does; scoring it lower let
            # the generic "what is" (wiki) win "time ka ba".
            value = 0.9
        else:
            value = 0.6
        best = max(best, value)
    extra = 0.1 * (len(set(matched)) - 1)
    # Rounded so a 0.1 gap is exactly 0.1 (float 1.0 - 0.9 is 0.0999…).
    return round(min(1.0, best + extra), 2), matched


def _is_personal(query: str) -> bool:
    """True when the query asks about the user (guard, not the web)."""
    from .grounding import is_personal_question

    return is_personal_question(query)


#: Words that may appear in a bare exit command. The exit intent
#: ("quit", "exit", "stop", "bye") is a whole-command intent: when
#: any OTHER word is present, the exit word is content, not the
#: command — "I quit my job", "quit smoking", "exit interview",
#: "stop the timer", "send an email to my boss saying I quit" must
#: never exit Peter. The fuzzy normaliser runs before this check,
#: so "goodbye" arrives as "good bye" and "quitt" as "quit".
_EXIT_WORDS = frozenset({
    "stop", "bye", "good", "night", "goodnight", "goodbye",
    "exit", "quit", "please", "now", "peter", "ok", "okay",
    "thanks", "thank", "you",
})


#: Things "stop <noun>" can stop: a timer or an alarm. Any other bare
#: word after "stop" ("stop time", "stop the news") names a topic,
#: not something stoppable — see :func:`_route_attempt`
#: (PETER 6.0 Phase 5, offline-eval #184).
_STOPPABLE_WORDS = frozenset({"timer", "alarm"})


def is_exit_command(query: str) -> bool:
    """True only when ``query`` is (essentially) just an exit command.

    Every token must be an exit word (see :data:`_EXIT_WORDS`);
    a single other word disqualifies it. Empty input is not an
    exit command.
    """
    words = re.findall(r"[a-z']+", (query or "").lower())
    return bool(words) and all(word in _EXIT_WORDS for word in words)


#: Common ISO 4217 currency codes, for the convert fallback below.
#: A bare "100 usd to inr" is a conversion by shape; the code set
#: (not a word test) is what tells "usd" from "the" — both sit in
#: the top-10000 word list, so a word test cannot separate them.
_CURRENCY_CODES = frozenset({
    "usd", "eur", "gbp", "inr", "jpy", "aud", "cad", "chf", "cny",
    "nzd", "sek", "nok", "dkk", "sgd", "hkd", "krw", "mxn", "brl",
    "zar", "rub", "try", "aed", "sar", "thb", "myr", "idr", "php",
    "pln", "czk", "huf", "ils", "kes", "ngn", "egp", "pkr", "bdt",
    "lkr", "npr", "vnd", "twd", "ron", "uah",
})


def _convert_fallback(query: str, tools: list[Tool]) -> tuple[Tool, float] | None:
    """Convert tool for a unit/currency-shaped query, or None.

    The convert tool's only keyword is "convert", so a bare
    "5 km to miles" or "100 usd to inr" scores nothing and falls
    through to a suggestion — yet the query IS a conversion by
    shape. The pattern is trusted only for real units or known
    currency codes, so "5 km to the store" (destination "the"),
    "5 minutes to call" (a reminder) and "5 apples to give" do
    not match.
    """
    try:
        from .features import (
            _LENGTH_TO_METRE,
            _TEMPERATURE,
            _WEIGHT_TO_GRAM,
            parse_unit_command,
        )
    except ImportError:
        return None
    parsed = parse_unit_command(query)
    if parsed is None:
        return None
    _, src, dst = parsed
    units = set(_LENGTH_TO_METRE) | set(_WEIGHT_TO_GRAM) | set(_TEMPERATURE)

    def _is_unit_or_code(word: str) -> bool:
        # A currency code must be a known ISO 4217 code: the
        # wordlist cannot tell "usd" (a code) from "the" (a word) —
        # both sit in the top-10000 list — so the check is a
        # code set, not a word test.
        return word in units or word in _CURRENCY_CODES

    if not (_is_unit_or_code(src) and _is_unit_or_code(dst)):
        return None
    for tool in tools:
        if tool.name == "convert":
            return (tool, 0.9)
    return None


#: The remainder of a "remind me ..." request, if any.
_REMIND_ME_RE = re.compile(r"remind me(?:\s+to)?\s+(.+)", re.IGNORECASE)


def _remind_me_has_content(query: str) -> bool:
    """True when a "remind me ..." request names something to do.

    Bare "remind me" (no remainder) counts as content: the handler
    asks what to remind about. A remainder that parses to a reminder
    counts too. A remainder that does not parse — "remind me at
    6 pm", whose only "content" is the time phrase itself — does
    not: there is nothing to be reminded about, so the router must
    not fire the tool. When the parser cannot be imported the check
    is skipped and routing is unchanged.
    """
    match = _REMIND_ME_RE.search(query or "")
    if match is None:
        return True
    if not match.group(1).strip():
        return True
    try:
        from .proactive.service import parse_reminder_request
    except (ImportError, AttributeError, TypeError, KeyError):
        return True
    return parse_reminder_request(query) is not None


# Grammatical glue for :func:`_legacy_shadow`: words that attach to a
# phrase without adding a topic — Hindi postpositions ("me"/"mein" =
# "in", "par" = "on", "ko", "se", "ka"/"ki"/"ke") and English
# prepositions / articles. A legacy phrase that extends a tool's
# phrase only with these names the same intent, not a more specific
# one, so it never shadows the tool.
_SHADOW_GLUE_WORDS = frozenset({
    # Hindi postpositions (incl. common Roman spellings).
    "me", "mein", "main", "men", "par", "ko", "se", "ka", "ki", "ke",
    "ne", "tak", "liye", "bina", "sath", "saath", "andar", "bahar",
    "upar", "neeche",
    # English prepositions / articles.
    "in", "on", "at", "of", "to", "for", "from", "with", "the", "a",
    "an",
})


def _legacy_shadow(query: str, tool: Tool,
                   matched_phrases: list[str]) -> bool:
    """True when a legacy skill phrase matching ``query`` strictly
    contains one of the winning tool's ``matched_phrases``.

    The confidence router only scores the declarative tools, so a
    legacy-only skill whose trigger phrase contains a tool's phrase
    keyword would otherwise lose to the tool: "delete everything
    you know about me" contains the about_user tool's "about me",
    so the tool would answer a wipe request from the user's profile.
    When that happens the router defers (returns no tool) and the
    legacy router — whose own matcher prefers the longer phrase —
    answers instead. A phrase belonging to the tool's own handler
    never shadows it ("tell me about me" contains "about me", but
    both are the about_user skill). Only phrase keywords are
    considered (callers pass those): a single word ("time") also
    sits inside unrelated legacy phrases ("time in"), and deferring
    on those would break the agent loop, which has no legacy
    fallback. Importing the skills package is lazy (same pattern as
    :func:`_build_vocabulary`): when it cannot load, the check is
    skipped and routing is unchanged.

    A legacy phrase is NOT a shadow when it extends the tool's
    phrase only with grammatical glue — Hindi postpositions
    ("mere notes me" is "mere notes" + "me", "in") or English
    prepositions / articles ("what time is it in" is "what time
    is it" + "in"). Those add no topical words, so the legacy
    phrase names the SAME intent, not a more specific one: the
    tool keeps the query. Only extra content words ("delete
    everything you know", "forget everything", "voice") make the
    legacy phrase a different, more specific intent.
    """
    if not matched_phrases:
        return False
    try:
        from . import extras as _extras_pkg  # noqa: F401
        from . import skills as _skills_pkg  # noqa: F401
        from .skill_registry import COMMANDS as _COMMANDS
    except (ImportError, AttributeError, TypeError, KeyError):
        return False
    for entry in _COMMANDS:
        if entry["handler"] is tool.handler:
            continue
        for phrase in entry["keywords"]:
            if not phrase or phrase not in query:
                continue
            for keyword in matched_phrases:
                if not keyword or keyword == phrase:
                    continue
                if keyword not in phrase:
                    continue
                extra = phrase.replace(keyword, "").split()
                if extra and all(word in _SHADOW_GLUE_WORDS for word in extra):
                    # Same intent plus glue ("mere notes me") —
                    # not a shadow; keep checking other phrases.
                    continue
                return True
    return False


def route(query: str, tools: list[Tool] | None = None) -> RouteResult:
    """Score every tool against ``query``; return the best (or none).

    The query as spoken is tried FIRST, and the fuzzy-normalised
    form only when the original matches no tool. Normalisation is
    a fallback for misspellings, not a rewrite: a word that was
    already right must never be "corrected" away from its tool.
    "run diag" normalises to "run dice" (diag is not in the
    wordlist, dice is 2 edits away with the same Soundex), which
    broke the execute-permission flow — the exact keyword "run
    diag" no longer matched. A misspelled command word ("tyme",
    "convirt") still corrects, because the original matches
    nothing and the normalised form is then tried. An ambiguous
    original (two tools tied) is NOT re-tried normalised — the
    user must clarify; the router must not guess between tools.
    """
    query = (query or "").strip().lower()
    if not query:
        return RouteResult(None, 0.0, False)
    if tools is None:
        # Importing the package registers the built-in tools.
        from . import tools as _tools_pkg  # noqa: F401

        tools = all_tools()
    result = _route_attempt(query, tools)
    if result.tool is not None or result.ambiguous:
        return result
    normalized = fuzzy_normalize(query)
    if normalized != query:
        return _route_attempt(normalized, tools)
    return result


def _route_attempt(query: str, tools: list[Tool]) -> RouteResult:
    """Score one query form against every tool; return the best.

    Shared by :func:`route` for the as-spoken query and, as a
    fallback, its fuzzy-normalised form. ``query`` arrives already
    lower-cased and stripped.
    """
    scored: list[tuple[Tool, float]] = []
    matched: dict[str, list[str]] = {}
    for tool in tools:
        score, keywords = _score(query, tool)
        if score > 0:
            scored.append((tool, score))
            matched[tool.name] = keywords
    scored.sort(key=lambda item: (-item[1], item[0].name))
    if not scored:
        # A unit-conversion query needs no "convert" word: "5 km
        # to miles" (cm13) and "100 usd to inr" are conversions by
        # shape. Only when nothing else matched — a query that
        # already names a tool ("remind me in 5 minutes to call
        # mom") keeps its tool.
        fallback = _convert_fallback(query, tools)
        if fallback is not None:
            scored.append(fallback)
            matched["convert"] = ["unit-pattern"]
    if not scored:
        return RouteResult(None, 0.0, False)
    # Exit only as a command, never as content: "quit" / "stop" /
    # "exit" inside a longer sentence ("I quit my job", "stop the
    # timer", "send an email ... saying I quit") must not fire the
    # stop tool — drop it and let the real tool, or the
    # suggestion/recovery path, take the query instead.
    if (any(tool.name == "stop" for tool, _ in scored)
            and not is_exit_command(query)):
        scored = [(tool, score) for tool, score in scored
                  if tool.name != "stop"]
        matched.pop("stop", None)
        if not scored:
            return RouteResult(None, 0.0, False)
    # "stop <topic>" is a stop command, not a topic question:
    # "stop time" is two-way (stop the timer? what time is it?)
    # and must not fire a topic tool on its bare word. Only a
    # stoppable thing keeps its tool ("stop the timer" -> timer,
    # "stop the alarm" -> alarm); a phrase match is a specific
    # intent and keeps the query too. Anything else abstains and
    # the recovery path asks for clarification. PETER 6.0 Phase 5,
    # offline-eval #184.
    if query.startswith("stop "):
        scored = [(tool, score) for tool, score in scored
                  if any(" " in kw for kw in matched.get(tool.name, []))
                  or any(kw in _STOPPABLE_WORDS
                         for kw in matched.get(tool.name, []))]
        if not scored:
            return RouteResult(None, 0.0, False)
    # A reminder needs content: "remind me at 6 pm" names a time
    # but nothing to be reminded about, so the smart_reminder tool
    # must not fire on it — the recovery path asks for
    # clarification instead. A bare "remind me" (no remainder)
    # still routes: its handler asks "Tell me what to remind you
    # about and when". Management forms ("snooze reminder 2", "my
    # smart reminders") never contain "remind me" and are
    # untouched. PETER 6.0 Phase 5, offline-eval #114.
    if any(tool.name == "smart_reminder" for tool, _ in scored):
        if not _remind_me_has_content(query):
            scored = [(tool, score) for tool, score in scored
                      if tool.name != "smart_reminder"]
            matched.pop("smart_reminder", None)
            if not scored:
                return RouteResult(None, 0.0, False)
    # Generic-question demotion (see _GENERIC_QUESTION): wiki matched
    # only "what is"/"who is" while another tool matched a topic word
    # ("weather" in "what is the weather in London") — drop wiki so
    # the topic tool wins. With no topic match, a personal question
    # ("what is my favourite colour") drops wiki too: the guard, not
    # the web, must answer it. Otherwise wiki keeps the query.
    top_tool = scored[0][0]
    if top_tool.name == "wiki" and set(matched["wiki"]) <= _GENERIC_QUESTION:
        has_topic = any(
            set(matched[tool.name]) - _GENERIC_QUESTION
            for tool, _ in scored[1:]
        )
        if has_topic or _is_personal(query):
            scored = [c for c in scored if c[0].name != "wiki"]
            if not scored:
                return RouteResult(None, 0.0, False)
    # A web search names its OBJECT, not a topic tool (PETER 6.0
    # Phase 3): "search for weather today" is a Google search, but
    # the weather tool reads "weather" and treats "search for" as
    # the city (wttr.in about "search for"), and the train tool
    # answers a status request it cannot fulfil without an API key.
    # When the query starts with "search for" / "search the web
    # for", those two tools are dropped so the legacy search
    # handler answers; every other tool keeps the query ("search
    # for latest news" still reaches the news tool, whose headlines
    # are the answer).
    if re.match(r"search\s+(for|the web for)\b", query):
        scored = [c for c in scored
                  if c[0].name not in ("weather", "train")]
        if not scored:
            return RouteResult(None, 0.0, False)
    # "open X" is an open command, never a Wikipedia question:
    # "open wikipedia" matched the wiki tool ("wikipedia"), which
    # looked up "open" and found nothing, while the legacy open
    # handler would have said "Opening wikipedia.".
    if re.match(r"open\s", query):
        scored = [c for c in scored if c[0].name != "wiki"]
        if not scored:
            return RouteResult(None, 0.0, False)
    best_tool, best_score = scored[0]
    ambiguous = (
        len(scored) > 1
        # Rounded: float 1.0 - 0.9 is 0.0999…, not 0.1.
        and round(best_score - scored[1][1], 2) < AMBIGUITY_MARGIN
    )
    if ambiguous:
        # Tie-breaks (10.14 — a tie is resolved ONLY when one side is
        # clearly weaker; two maximally confident matches mean two
        # real intents, and the router abstains instead of guessing):
        #
        # 1. Two phrase matches — resolve ONLY when one matched
        #    phrase strictly contains the other (Phase 6, 3E.33).
        # 2. Phrase vs bare single word — the phrase wins ONLY when
        #    the single word is a WEAK match (< 0.9). A bare topic
        #    word at full confidence (0.9, short query) is a second
        #    real intent, not noise: "who are you time" stays
        #    ambiguous (benchmark #185) instead of guessing
        #    ``introduce``. (Phase 3's "generate file hello.py"
        #    case no longer needs this rule: "hello" does not match
        #    inside the filename "hello.py" at all.)
        # 3. Weak tie, no phrase advantage — the tool named FIRST in
        #    the query is the command verb; a later word is its
        #    content ("translate hello to hindi" -> ``translate``,
        #    not ``hello``).
        def _has_phrase(name: str) -> bool:
            return any(" " in kw for kw in matched.get(name, []))

        if _has_phrase(best_tool.name) and _has_phrase(scored[1][0].name):
            # Phase 6 (3E.33): two phrase matches — resolve ONLY when
            # one matched phrase strictly contains the other, so the
            # longer one is unambiguously the more specific form of
            # the same phrase ("what should i do next" contains
            # "what should i do"; "remind me every day" contains
            # "remind me"). Unrelated phrases ("your name" vs
            # "what is") stay ambiguous, as before.
            def _longest_phrase(name: str) -> str:
                phrases = [kw for kw in matched.get(name, [])
                           if " " in kw]
                return max(phrases, key=len, default="")

            first = _longest_phrase(best_tool.name)
            second = _longest_phrase(scored[1][0].name)
            if first and second and first != second:
                if second in first:
                    ambiguous = False
                elif first in second:
                    scored = [scored[1], scored[0]] + list(scored[2:])
                    best_tool, best_score = scored[0]
                    ambiguous = False
        elif _has_phrase(best_tool.name) and not _has_phrase(
                scored[1][0].name):
            # The phrase wins over a bare word when the word is a
            # WEAK match (< 0.9) — or when the word is inside the
            # phrase itself, so the phrase is the more specific form
            # of the SAME intent ("phone ki battery" contains
            # "battery": device_health, not system_status). A bare
            # topic word at full confidence (0.9) that is NOT in the
            # phrase is a second real intent: "who are you time"
            # stays ambiguous (benchmark #185).
            second_words = {
                kw for kw in matched.get(scored[1][0].name, [])
                if " " not in kw
            }
            best_phrase_words = {
                word
                for kw in matched.get(best_tool.name, [])
                if " " in kw
                for word in kw.split()
            }
            if scored[1][1] < 0.9 or second_words <= best_phrase_words:
                ambiguous = False
        elif (not _has_phrase(best_tool.name)
                and not _has_phrase(scored[1][0].name)
                and len(query.split()) >= 3):
            # Weak tie between two bare words: the tool named by the
            # FIRST word of the query is the command verb; a later
            # word is its content ("translate hello to hindi" ->
            # ``translate``, not ``hello``). Requires a 3+ word
            # query — in a two-word query ("time weather") both
            # words are topics, so it stays ambiguous.
            first_pos = _first_match_pos(
                query, matched.get(best_tool.name, []))
            second_pos = _first_match_pos(
                query, matched.get(scored[1][0].name, []))
            if first_pos == 0 and second_pos > 0:
                ambiguous = False
            elif second_pos == 0 and first_pos > 0:
                scored = [scored[1], scored[0]] + list(scored[2:])
                best_tool, best_score = scored[0]
                ambiguous = False
    if best_score < CONFIDENCE_THRESHOLD:
        return RouteResult(None, best_score, ambiguous, tuple(scored))
    if not ambiguous and _legacy_shadow(
        query, best_tool,
        # Only multi-word (phrase) tool keywords can be shadowed:
        # a single word ("time") also sits inside unrelated legacy
        # phrases ("time in"), and deferring on those would break
        # the agent loop, which has no legacy fallback ("time in
        # London" must still reach the time tool's city dispatch).
        [kw for kw in matched.get(best_tool.name, []) if " " in kw],
    ):
        # A legacy-only skill phrase that matches the query and
        # strictly contains the winning tool's phrase keyword — and
        # adds topical words beyond grammatical glue — is the more
        # specific intent ("delete everything you know about me"
        # contains the about_user tool's "about me") — the router
        # defers and the legacy router answers instead. Glue-only
        # extensions ("mere notes me") are the same intent and do
        # not shadow; see _legacy_shadow.
        return RouteResult(None, best_score, False, tuple(scored))
    return RouteResult(
        None if ambiguous else best_tool,
        best_score,
        ambiguous,
        tuple(scored),
    )
