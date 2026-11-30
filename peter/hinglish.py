"""Real Hinglish / code-mixing understanding (Phase 2, A2.10).

Hindi and English are mixed freely in one sentence ("time batao",
"mera kharcha kitna hua", "weather kaisa hai Delhi ka") — Peter must
understand the *intent* of the mixed sentence, not just pure English
or pure Roman Hindi. The existing translators
(``peter.features.translate_hindi`` / ``translate_bhojpuri``) already
swap whole Roman-Hindi words for English ones; this module is the
layer on top of them that handles what word-swap alone misses:

- **Code-mixed verbs and verb phrases** — "batao", "sunao", "karo",
  "lagao", "dikhao", "bata" attach to an English noun ("time batao",
  "joke sunao", "alarm lagao") and name the intent together.
- **Mixed possessives and questions** — "mera naam kya hai",
  "aaj ka mausam kaisa hai", "mera kharcha kitna hua" — the question
  word and the topic word are in different languages.
- **Roman-Hindi number/time words** — "paanch minute", "saat baje",
  "do ghante" — digits the tool layer needs.
- **Language detection** — ``detect`` reports whether a query is
  English, Roman Hindi, Bhojpuri, or mixed, so replies and evals can
  say what was actually understood.

:func:`normalize` returns the English-enriched query the router and
the agent loop score. It is deterministic and purely lexical: no
model is involved, so it works offline and is testable without one.
The model-side Hinglish understanding (the 1.5B model answering
mixed prompts) is measured separately by the model evals (A2.10,
``scripts/run_model_eval.py``) — this module is the routing side.
"""

from __future__ import annotations

import re

#: Roman-Hindi / Bhojpuri words -> the English word Peter routes on.
#: Extends the ``HINDI_WORDS`` / ``BHOJPURI_WORDS`` tables in
#: ``peter.features`` with the words that appear in mixed sentences
#: (verbs, question words, time words) rather than pure-Hindi ones.
MIXED_WORDS = {
    # Verbs — the intent carrier in "X batao / sunao / karo".
    "batao": "tell", "bata": "tell", "bataiye": "tell",
    "sunao": "tell", "suna": "tell", "sunaoo": "tell",
    "karo": "do", "kar": "do", "karna": "do", "karke": "do",
    "lagao": "set", "lagana": "set", "laga": "set", "lagade": "set",
    "dikhao": "show", "dikha": "show", "dikhaao": "show",
    "khol": "open", "kholo": "open", "kholna": "open",
    "band": "stop", "band karo": "stop",
    "rakhna": "remember", "rakho": "remember", "yaad": "remember",
    "likh": "note", "likho": "note", "likh lo": "note",
    "bulao": "call", "bula": "call",
    "bhejo": "send", "bhej": "send",
    "mitao": "delete", "hatao": "delete", "delete karo": "delete",
    "badlo": "change", "badal": "change",
    # Question words.
    "kya": "what", "kaisa": "how", "kaisi": "how", "kaise": "how",
    "kab": "when", "kahan": "where",
    "kaun": "who", "kis": "whose", "kitna": "how much",
    "kitne": "how many", "kitni": "how many",
    "kyun": "why", "kyon": "why",
    # Possessives / pronouns.
    "mera": "my", "meri": "my", "mere": "my", "meraa": "my",
    "hamara": "our", "hamari": "our", "tumhara": "your",
    "tumhari": "your", "tera": "your", "teri": "your",
    "uska": "his", "uski": "her", "uske": "his",
    "mujhe": "me", "mujhko": "me", "mujhse": "from me",
    "tujhe": "you", "tumko": "you",
    "isko": "this", "usko": "that", "yeh": "this", "woh": "that",
    "wahi": "same", "wahi wala": "same",
    # Nouns that name the topic in a mixed sentence.
    "samay": "time", "waqt": "time", "baje": "o'clock",
    # "tareekh" (date) — regression (30 Nov 2026): unmapped, so
    # "aaj ki tareekh batao" normalized to "today ki tareekh tell",
    # matched no tool, and the suggestion misfired on the lone word
    # "tell" ("tell me about me") instead of giving the date.
    "tareekh": "date", "tarikh": "date",
    "mausam": "weather", "kharcha": "expense", "kharche": "expense",
    "kharch": "expense", "paise": "money", "rupay": "rupees",
    # "din" is deliberately NOT mapped: the date tool's keyword IS
    # "din" ("aaj ka din kya hai"), and the diary tool's phrase is
    # "din ka summary" — mapping it to "day" breaks both.
    "aaj": "today", "kal": "tomorrow",
    "subah": "morning", "shaam": "evening", "raat": "night",
    "naam": "name", "gaana": "song", "geet": "song",
    "kitaab": "book", "photo": "photo", "tasveer": "photo",
    "sawaal": "question", "jawab": "answer",
    "kaam": "work", "padhai": "study", "pariksha": "exam",
    "train": "train", "gaadi": "train",
    "ghar": "home", "sheher": "city", "gaon": "village",
    "dost": "friend", "parivaar": "family",
    "tabiyat": "health", "sehat": "health",
    "bhojan": "food", "khana": "food",
    "paani": "water", "bijli": "electricity",
    # Politeness / fillers that carry no intent.
    "please": "", "zara": "", "thoda": "", "bhai": "",
    "yaar": "", "na": "", "toh": "", "bhi": "",
}

#: Roman-Hindi number words -> digits (the tool layer needs digits).
NUMBER_WORDS = {
    "ek": "1", "do": "2", "teen": "3", "chaar": "4", "paanch": "5",
    "chhah": "6", "chhe": "6", "saat": "7", "aath": "8", "nau": "9",
    "das": "10", "gyaarah": "11", "baarah": "12", "pandrah": "15",
    "bees": "20", "tees": "30", "chaalees": "40", "pachaas": "50",
    "saath": "60", "sattar": "70", "assi": "80", "nabbe": "90",
    "sau": "100", "hazaar": "1000",
}

_WORD_RE = re.compile(r"[a-z']+")

#: Mixed verb phrases that name an intent outright, before word-swap.
#: Phrases map to BARE topic forms ("time", "weather"), never to
#: "what is the X": the "what is" wording ties with the wiki tool
#: (both 0.9) and the legacy router then answers from Wikipedia.
#: ("time batao" -> the time tool; "alarm lagao" -> the alarm tool.)
_PHRASES = {
    "time batao": "time",
    "samay batao": "time",
    "time kya hai": "time",
    "samay kya hai": "time",
    "mausam kaisa hai": "weather",
    "mausam batao": "weather",
    "weather kaisa hai": "weather",
    "joke sunao": "tell me a joke",
    "ek joke sunao": "tell me a joke",
    # "mujhe hasao" (make me laugh) is the Hinglish joke request.
    # Regression (30 Nov 2026): the pronoun map below turned it into
    # "me hasao" while "hasao" had no mapping at all, so the hybrid
    # matched no tool and no suggestion, and the prompt fell through
    # to the LLM. The verb needs its own mapping, like "joke sunao".
    "mujhe hasao": "tell me a joke",
    "hasao": "tell me a joke",
    "mujhe hansao": "tell me a joke",
    "hansao": "tell me a joke",
    "alarm lagao": "set alarm",
    "timer lagao": "set timer",
    "kharcha kitna hua": "how much have i spent",
    "mera kharcha kitna hua": "how much have i spent",
    "aaj ka kharcha": "spent today",
    "mera naam kya hai": "what is my name",
    "mera naam batao": "what is my name",
    "tum kaun ho": "who are you",
    "apna naam batao": "what is your name",
    "call karo": "call",
    "usko call karo": "call",
    "yaad rakhna": "remember",
    "yaad rakh": "remember",
}

#: Words that prove a query is (partly) Roman Hindi. Used only to
#: gate the "do" -> "2" number mapping: "do" is also the English
#: auxiliary ("what do you remember"), and mapping it unconditionally
#: corrupts every English "do" question. These gate words are Hindi
#: postpositions/particles with no English meaning.
_HINDI_GATE_WORDS = frozenset({
    "ka", "ke", "ki", "ko", "se", "mein", "par", "aur", "ghante",
    "baje", "kya", "hai", "mera", "meri", "mere", "aaj", "kal",
})


def normalize(query: str) -> str:
    """English-enriched form of a Hinglish query, for routing.

    Whole-phrase matches first ("time batao" -> "what is the time"),
    then word-by-word swap (numbers + mixed words), then the
    existing ``translate_hindi`` pass for anything left. Pure
    English passes through unchanged.
    """
    from .features import translate_hindi

    low = (query or "").strip().lower()
    if not low:
        return ""
    # Longest phrase first: "mera kharcha kitna hua" must win over
    # its substring "kharcha kitna hua", or "mera" survives as "my".
    for phrase, english in sorted(_PHRASES.items(), key=lambda kv: -len(kv[0])):
        if phrase in low:
            low = low.replace(phrase, english)
    # Number words first (they are also in MIXED_WORDS' neighbourhood).
    # "do" is gated: it is the Hindi number 2 AND the English
    # auxiliary — map it only when another Hindi word proves the
    # query is (partly) Hindi.
    words = set(_WORD_RE.findall(low))
    hindi_present = bool(words & _HINDI_GATE_WORDS
                         or words & set(MIXED_WORDS)
                         or words & (set(NUMBER_WORDS) - {"do"}))

    def _swap_number(match):
        word = match.group(0)
        if word == "do" and not hindi_present:
            return word
        return NUMBER_WORDS.get(word, word)

    low = _WORD_RE.sub(_swap_number, low)
    low = _WORD_RE.sub(
        lambda m: MIXED_WORDS.get(m.group(0), m.group(0)), low
    )
    low = translate_hindi(low)
    return " ".join(low.split())


def detect(query: str) -> str:
    """Language of a query: "en" | "hi" (Roman Hindi) | "bho" | "mixed".

    "mixed" means both English topic words and Roman-Hindi words are
    present — the case this module exists for. "bho" is reported only
    when a Bhojpuri marker word is present ("ba", "kaisan", "hamar").
    """
    low = (query or "").strip().lower()
    if not low:
        return "en"
    words = set(_WORD_RE.findall(low))
    # Number words ("paanch", "saat") are Hindi too.
    hindi = words & (set(MIXED_WORDS) | set(NUMBER_WORDS))
    bho_markers = {"ba", "kaisan", "hamar", "tohar", "bajal", "khabar"}
    if words & bho_markers:
        return "bho"
    english_topic = words & {
        "time", "weather", "joke", "alarm", "timer", "call", "news",
        "expense", "date", "music", "photo", "train", "quiz",
    }
    if hindi and english_topic:
        return "mixed"
    if hindi:
        return "hi"
    return "en"


def mixed_intent(query: str) -> str | None:
    """The intent phrase a mixed query names, or None.

    Returns the normalized English form when the query is mixed
    (``detect`` == "mixed") and normalization changed it; None
    otherwise. The router/agent loop uses this to know a mixed
    query was understood as a mixed query, not as plain English.
    """
    if detect(query) != "mixed":
        return None
    normalized = normalize(query)
    if normalized == (query or "").strip().lower():
        return None
    return normalized
