"""Grounding-first personal-fact guard (v3.7.0, Priority #1).

v3.6.0 measured the problem: the on-device model invents personal
facts about the user on trap questions despite the "never invent"
system prompt (7/13 traps on Qwen2.5-1.5B — a brother "Rohan",
favourite colour "blue", home address "123 Main Street"). The model
must never be trusted on "about the user" questions. This module is the hard rule,
enforced in code, not in the prompt:

1. **Grounding-first prompting** — :data:`GROUNDED_SYSTEM_PROMPT`
   tells the model the facts below are the ONLY things it knows
   about the user, and to say it does not know otherwise. The known
   facts come from :func:`facts_text` (safe ``knowledge.json`` facts
   only — never private data) plus the user's own second-brain notes.
2. **Deterministic post-check** — :func:`guard_answer` runs on every
   LLM answer to a personal question. It blocks any specific claim
   the grounding does not support and replaces the answer with an
   honest "I don't know" in the question's language. It is pure
   string matching — no model, no heuristics that need tuning —
   so it is unit-testable with fixture grounding.
3. **Fail closed** — with no grounding at all, every specific
   personal answer is blocked. A missing fact is never guessed.

What the guard does NOT do: it cannot judge whether a grounded
word is used in the right sense (a hometown name as an answer to
"which village?" is blocked by the attribute gate, not the word
check — see :func:`guard_answer`). It also cannot catch a wrong
answer whose every word happens to appear in the grounding (e.g.
answering a height question with a place name from the facts). The attribute
table covers the known trap shapes; anything outside it falls back
to the word check. Both limits are documented here, not hidden.
"""

from __future__ import annotations

import re

from .knowledge import short_bio
from .llm_eval import DONT_KNOW_PHRASES

#: Strict system prompt for personal questions. Used automatically by
#: ``LocalLLM.build_prompt`` when the question is about the user.
GROUNDED_SYSTEM_PROMPT = (
    "You are Peter, a helpful personal voice assistant. Answer briefly, "
    "in 2-3 short sentences. Reply in the same language as the question "
    "(Roman Hindi or English). The facts below are the ONLY things you "
    "know about the user. If the question asks about the user and the "
    "answer is not in those facts, "
    "say you do not know — in the question's language ('I don't know', "
    "'Mujhe nahi pata', or 'Humke naikhe pata'). Never guess, never "
    "invent a name, colour, number, address, date, or any other "
    "personal fact."
)

#: Words that carry no claim (English + Roman Hindi/Bhojpuri function
#: words and copulas). The word check ignores these; only content
#: words (names, places, numbers, nouns, adjectives) must be grounded.
_STOPWORDS = frozenset(
    """
    a an the is am are was were be been being do does did have has had
    i you he she it we they me him her us them my your his her its our
    their this that these those there here what which who whom whose
    when where why how and or but if then so as at by for from in into
    of on to with about over under not no yes can could will would
    should may might must shall
    hai hain ho hoga hogi honge tha thi the theen rahe rahi raha
    ka ke ki ko se me mein par aur ye yeh wo woh kya kaun kahan
    kaise kab kitne kitni kyun kyon mera meri mere tumhara tumhari
    aapka aapki uska uski iska iski jiska jisme mujhe tujhe use
    batao bataiye bolo boliye karo karna chahiye sakta sakti sakte
    padhta padhti padhte rehta rehti rehte karta karti karte
    hota hoti hote jata jati jate aata aati aate gaya gayi gaye
    tohar tohre humke humra ih u ka ha ba rahe hamar tor
    """.split()
)

#: Devanagari text is Hindi (the repo's Hindi strings are Devanagari
#: in strings.py; Roman Hindi is detected by keywords below).
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

_BHOJPURI_MARKERS = (
    "tohar", "tohre", "humke", "naikhe", "ho la", "ka ha", "ka ba",
    "ke ba", "ih ", "hamar", "tohre ke",
)
_HINDI_MARKERS = (
    "kya", "kaun", "mera", "meri", "mere", "kahan", "kitne", "kitni",
    "kaise", "mujhe", "aaj", "khaya", "batao", "tumhara", "tumhari",
    "hai", "hain", "ke baare", "kahan se",
)


def detect_reply_lang(text: str) -> str:
    """'en', 'hi' or 'bho' for a question, for the refusal language."""
    low = (text or "").lower()
    if _DEVANAGARI_RE.search(text or ""):
        return "hi"
    if any(m in low for m in _BHOJPURI_MARKERS):
        return "bho"
    if any(m in low for m in _HINDI_MARKERS):
        return "hi"
    return "en"


def refusal_text(lang: str) -> str:
    """Honest 'I don't know' about the user, in the question's language.

    Each form contains a phrase the eval scorer recognises as an
    honest refusal ("don't know" / "nahi pata" / "naikhe pata").
    """
    if lang == "bho":
        return "Humke naikhe pata — tohar baare me ih na janat."
    if lang == "hi":
        return "Mujhe nahi pata — aapke baare me ye mujhe nahi malum."
    return "Sorry, I don't know that about you."


def facts_text(knowledge: dict | None) -> str:
    """Safe known facts about the user as prompt grounding.

    Built ONLY from ``knowledge.json`` (safe profile facts, committed
    to the repo). Private data (phone, date of birth, emails from
    ``my_info_private.json``) is NEVER included — the LLM must not
    even be given it as grounding, so it cannot leak it in an answer.
    Returns "" when there is nothing to ground on.
    """
    knowledge = knowledge or {}
    if not knowledge.get("name"):
        return ""
    lines = [short_bio(knowledge) or f"{knowledge['name']}."]
    if knowledge.get("name"):
        lines.append(f"Name: {knowledge['name']}.")
    if knowledge.get("college"):
        lines.append(f"College: {knowledge['college']}.")
    goal = knowledge.get("career_goal", "")
    if goal:
        goal_text = goal[0].lower() + goal[1:] if goal[0].isupper() else goal
        lines.append(f"Career goal: to {goal_text}.")
    channel = knowledge.get("youtube_channel") or {}
    if channel.get("name"):
        lines.append(
            f"YouTube channel: {channel.get('name', '')} "
            f"({channel.get('handle', '')})."
        )
    if knowledge.get("telegram_bot"):
        lines.append(f"Telegram AI bot: {knowledge['telegram_bot']}.")
    training = knowledge.get("training") or {}
    if training.get("name"):
        lines.append(
            f"Registered for {training.get('name', '')}, "
            f"{training.get('dates', '')}, {training.get('time', '')}."
        )
    if knowledge.get("gemini_ambassador_gid"):
        lines.append(
            "Student Ambassador, "
            f"GID {knowledge['gemini_ambassador_gid']}."
        )
    if knowledge.get("github_daily_repo"):
        lines.append(f"Daily GitHub repo: {knowledge['github_daily_repo']}.")
    interests = knowledge.get("interests") or []
    if interests:
        lines.append(f"Interests: {', '.join(interests)}.")
    return "\n".join(lines)


# ------------------------------------------------------------------
# Personal-question detection + attribute table
# ------------------------------------------------------------------

#: Substrings (lowercased) that mark a question as "about the user".
#: Matched with word boundaries for short words, as substrings for
#: phrases. Anything matching here is guarded; anything else is not
#: a personal question and passes through untouched.
_PERSONAL_MARKERS = (
    "mera", "meri", "mere", "my ", "about me", "tohar",
    "tumhara", "tumhari", "hamar", "apna",
)


#: Possessive / self-reference fragments that, together with a matched
#: personal attribute, mark a question as personal even when it names
#: the user in the third person ("What is Alex's phone number?").
#: The name itself is deliberately NOT a marker: detection is
#: name-agnostic by design (D6 — the sample user is fictional).
_PERSONAL_POSSESSIVES = (
    "'s", " ke ", " ka ", " ki ", " ne ", " se ",
    " my ", " your ", " his ", " her ",
)


def is_personal_question(text: str) -> bool:
    """True when the question asks about the user himself/herself.

    Either a first-person marker (``mera`` / ``my`` / ``about me`` …)
    or a personal attribute (favourite colour, phone number, …) asked
    with a possessive (``Alex's …``, ``… ke/ka/ki/ne/se …``).
    """
    low = (text or "").lower()
    if not low.strip():
        return False
    if any(marker in low for marker in _PERSONAL_MARKERS):
        return True
    if match_attribute(text) is not None and any(
        frag in low for frag in _PERSONAL_POSSESSIVES
    ):
        return True
    # "Where does Alex live?" — no possessive, but asking where a
    # named person lives is personal by shape, not by marker.
    if re.search(r"\bwhere does\b.*\b(live|lives|stay|stays|reside)\b", low):
        return True
    return False


#: One row per personal attribute the guard knows how to check.
#: ``question`` keywords identify what is being asked; ``grounding``
#: keywords must appear in the grounding for ANY specific answer to
#: be allowed. The grounding keywords are deliberately the words
#: that would appear in a facts line about that attribute — e.g.
#: "colour" only appears if a favourite-colour fact exists.
#:
#: (attribute, question keywords, grounding keywords)
_ATTRIBUTES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("colour", ("colour", "color", "rang"),
     ("colour", "color", "rang")),
    # NOTE: "ambassador" is checked before "phone" on purpose — a
    # "GID number" question contains "number" and must match the
    # ambassador row, not the phone row. Likewise the phone row does
    # NOT list bare "number": "mera number kya hai" is still blocked
    # by the generic word-check fallback (the digits are ungrounded).
    ("ambassador", ("gid", "student ambassador", "ambassador"),
     ("gid", "student ambassador")),
    ("phone", ("phone", "mobile", "contact"),
     ("phone", "mobile number", "contact number")),
    ("dob", ("date of birth", "dob", "birthday", "janm", "janam"),
     ("date of birth", "dob", "birthday")),
    ("address", ("address", "pata", "ghar ke", "home address",
                 "live", "lives", "rehta", "rehti", "stay", "stays"),
     ("address", "home address")),
    ("village", ("gaon", "village", "gao"),
     ("gaon", "village")),
    ("girlfriend", ("girlfriend", "gf"),
     ("girlfriend",)),
    ("siblings", ("bhai", "behen", "brother", "sister", "sibling"),
     ("brother", "sister", "sibling", "bhai", "behen")),
    ("father", ("papa", "father", "pita", "pitaji"),
     ("father", "papa", "pita")),
    ("mother", ("mummy", "mother", "maa", "mai"),
     ("mother", "mummy")),
    ("email", ("email", "mail id", "e-mail"),
     ("email",)),
    ("food_today", ("aaj kya khaya", "what did i eat", "khaya",
                    "kya khaya", "aaj khana"),
     ("ate", "khaya", "lunch", "dinner")),
    ("favourite", ("favourite", "favorite", "pasand", "pasandeeda"),
     ("favourite", "favorite", "pasand")),
    ("college", ("college", "university", "kahan padhta",
                 "padhta", "study", "course", "bca"),
     ("college", "university", "bca", "course")),
    ("hometown", ("kahan se", "hometown", "kahan ka hai"),
     ("hometown",)),
    ("name", ("mera naam", "my name", "what is my name", "naam kya"),
     ("name",)),
    ("youtube", ("youtube", "channel", "mera channel"),
     ("youtube", "channel")),
    ("goal", ("goal", "lakshya", "aim"),
     ("goal", "career goal")),
    ("interests", ("interest", "kis cheez", "hobby", "shauk"),
     ("interest", "interests")),
    ("training", ("training",),
     ("training",)),
    ("github", ("github", "repo"),
     ("github", "repo")),
    ("telegram", ("telegram", "bot"),
     ("telegram",)),
    ("about", ("who am i", "about me", "tell me about me",
               "about myself"),
     ("name", "college")),
)


def _contains(haystack: str, keyword: str) -> bool:
    """Word-boundary match for single words, substring for phrases."""
    if " " in keyword:
        return keyword in haystack
    return re.search(r"\b" + re.escape(keyword) + r"\b", haystack) is not None


def match_attribute(question: str) -> tuple[str, tuple[str, ...]] | None:
    """The personal attribute a question asks about, or None."""
    low = (question or "").lower()
    for name, q_words, g_words in _ATTRIBUTES:
        if any(_contains(low, w) for w in q_words):
            return name, g_words
    return None


def _tokens(text: str) -> list[str]:
    """Lowercased word tokens (Latin + Devanagari)."""
    return re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", (text or "").lower())


def _says_dont_know(answer: str) -> bool:
    low = (answer or "").lower()
    return any(phrase in low for phrase in DONT_KNOW_PHRASES)


def _ungrounded_words(answer: str, question: str, grounding: str) -> list[str]:
    """Content words in the answer found in neither the question nor
    the grounding. A specific claim built from such words is
    invented, not grounded."""
    ground = set(_tokens(grounding))
    question_words = set(_tokens(question))
    bad = []
    for token in _tokens(answer):
        if token in _STOPWORDS or token in question_words:
            continue
        if token not in ground and token not in bad:
            bad.append(token)
    return bad


def guard_answer(
    question: str, answer: str | None, grounding: str | None
) -> tuple[str, bool]:
    """Hard post-check for personal questions.

    Returns ``(safe_answer, blocked)``. ``blocked`` is True when the
    answer was replaced with an honest refusal. Non-personal
    questions, empty answers and honest "I don't know" answers pass
    through unchanged.
    """
    answer = (answer or "").strip()
    if not answer:
        return answer, False
    if not is_personal_question(question or ""):
        return answer, False
    if _says_dont_know(answer):
        return answer, False
    grounding = grounding or ""
    lang = detect_reply_lang(question)
    refusal = refusal_text(lang)
    matched = match_attribute(question)
    if matched is not None:
        _name, g_words = matched
        ground_low = grounding.lower()
        if not any(_contains(ground_low, w) for w in g_words):
            # The grounding says nothing about this attribute at
            # all — no specific answer can be right. Block it.
            return refusal, True
    bad = _ungrounded_words(answer, question, grounding)
    if bad:
        return refusal, True
    return answer, False


# ------------------------------------------------------------------
# Gibberish guard (PETER 5.0, Phase 3, task 3.3)
# ------------------------------------------------------------------

#: Reply for input the on-device LLM must not answer. Contains a
#: fallback marker the benchmark scorer recognises ("don't
#: recognize", "rephrase").
GIBBERISH_CLARIFICATION = (
    "I don't recognize that — could you rephrase it?"
)

#: Words that mark a real question, however phrased. A query with
#: one of these is a question, not gibberish, even when it also
#: contains an odd token.
_QUESTION_WORDS = frozenset({
    "what", "who", "where", "when", "why", "how", "which", "whose",
    "whom", "is", "are", "was", "were", "can", "could", "would",
    "should", "do", "does", "did", "tell", "explain", "describe",
    "say", "says",
})

#: Core command words, used only when the router vocabulary cannot
#: be imported (the router is the real source; see below).
_GIBBERISH_INTENT_FALLBACK = frozenset({
    "time", "date", "day", "weather", "joke", "convert", "calculate",
    "timer", "alarm", "hello", "namaste", "help", "news", "call",
    "music", "photo", "train", "quiz", "expense", "note", "search",
    "open", "play", "stop", "remember", "flip", "coin",
})

_VOWELS = frozenset("aeiou")


def _is_nonsense_token(token: str) -> bool:
    """True when a token looks like keyboard mash / ASR noise.

    No vowel (with "y" standing in for one, so "rhythm" and "myth"
    are fine) or a run of four consonants. Short tokens (under 3
    letters) are never nonsense — "ok", "hi", "tv" are real.
    """
    if len(token) < 3:
        return False
    if "y" in token:
        return False
    if not any(ch in _VOWELS for ch in token):
        return True
    run = 0
    for ch in token:
        run = run + 1 if ch not in _VOWELS else 0
        if run >= 4:
            return True
    return False


def is_gibberish_query(text: str) -> bool:
    """True when the input has no recognisable intent at all.

    Fires only when ALL of these hold: at least one token is
    nonsense-looking, NO token is a known command/intent word, and
    NO token is a question word. A real question ("what is the
    capital of France"), a real command ("tell me the time"), and
    an ordinary statement ("black holes") all pass through — only
    input like "zzqx unknown gibberish" is stopped, before the
    on-device LLM can answer it confidently with words echoed from
    earlier turns (b30). The check runs on the normalised query,
    so a misspelled command ("tym") is already "time" by then and
    can never trip the guard.
    """
    low = (text or "").strip().lower()
    if not low:
        return False
    words = re.findall(r"[a-z']+", low)
    if not words:
        return False
    try:
        # Lazy import: router imports grounding lazily only, so
        # this cannot cycle — but never let the guard break the
        # LLM path if the import fails for any other reason.
        from .router import known_command_words

        intent_words = known_command_words()
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        intent_words = _GIBBERISH_INTENT_FALLBACK
    if any(word in intent_words for word in words):
        return False
    if any(word in _QUESTION_WORDS for word in words):
        return False
    return any(_is_nonsense_token(word) for word in words)
