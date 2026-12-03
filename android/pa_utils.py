"""Moved verbatim from android/peter_android.py (Phase 7.1).

Extracted with extract.py (AST source segments); behaviour
unchanged. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations

from pa_config import DEFAULT_TOKEN_PATH, LOG_PATH, SUGGEST_MAX_WORD_LEN_DIFF, SUGGEST_MIN_RATIO, SUGGEST_MIN_WORD_RATIO
from pa_data import _QUESTION_WORDS, RECOGNITION_LANGUAGES
from pa_core.strings_data import STRINGS
import datetime
import difflib
import email
import email.header
import email.utils
import hmac
import http.client
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import re
import secrets
import urllib.request
log = logging.getLogger("peter_android")



def setup_logging() -> None:
    handler = RotatingFileHandler(
        LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    console = logging.StreamHandler()
    logging.basicConfig(
        level=logging.INFO,
        handlers=[handler, console],
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def msg(key: str, lang: str = "hi", **kwargs) -> str:
    """A core reply in the given language (Hindi by default).

    Falls back bho -> hi -> en so a missing Bhojpuri line still speaks
    Hindi instead of failing (same as the laptop side). An unknown
    language falls back to Hindi, the phone default.
    """
    chains = {"bho": ("bho", "hi", "en"), "hi": ("hi", "en"), "en": ("en",)}
    for candidate in chains.get(lang, ("hi", "en")):
        template = (STRINGS.get(candidate) or {}).get(key)
        if template is not None:
            return template.format(**kwargs)
    return key


def recognition_languages(lang: str) -> tuple[str, ...]:
    """Speech-recognition languages to try, in order. Hindi first.

    Bhojpuri has no Google recognition language; the Hindi one hears
    Roman Bhojpuri well enough (same as the laptop side).
    """
    if lang == "bho":
        return ("hi-IN", "en-IN")
    return RECOGNITION_LANGUAGES.get(lang, RECOGNITION_LANGUAGES["hi"])


def is_question(text: str) -> bool:
    """True when the text looks like a question worth asking the web."""
    low = text.strip().lower()
    if low.endswith("?"):
        return True
    first = low.split(" ", 1)[0] if low else ""
    return first in _QUESTION_WORDS


def classes_today(timetable: dict, weekday: str | None = None) -> list[dict]:
    """Today's classes from the timetable, sorted by time."""
    if weekday is None:
        weekday = datetime.datetime.now().strftime("%A").lower()
    entries = timetable.get(weekday.lower()) or []
    if not isinstance(entries, list):
        return []
    classes = [
        {"time": str(entry.get("time", "")), "subject": str(entry.get("subject", ""))}
        for entry in entries
        if isinstance(entry, dict) and entry.get("time") and entry.get("subject")
    ]
    return sorted(classes, key=lambda entry: entry["time"])


def _shorten_reply(text: str) -> str:
    """First sentence of ``text`` only (battery saver: short replies).

    A terminator only counts when followed by a space or the end, so
    "100.5 rupees" is not cut in half.
    """
    if not isinstance(text, str):
        return text
    match = re.search(r"[.!?।](\s|$)", text)
    if not match:
        return text
    return text[: match.start() + 1].strip()


def pnr_reply_lines(status: dict) -> list[str]:
    """Short spoken lines for a parsed PNR status."""
    lines = []
    if status.get("train_name") or status.get("train_no"):
        lines.append(
            f"{status.get('train_name', '')} {status.get('train_no', '')}".strip()
        )
    route = " to ".join(p for p in (status.get("from"), status.get("to")) if p)
    if route:
        lines.append(route)
    if status.get("doj"):
        lines.append(f"date {status['doj']}")
    for i, passenger in enumerate(status.get("passengers") or [], start=1):
        current = passenger.get("current") or passenger.get("booking") or "unknown"
        lines.append(f"passenger {i}: {current}")
    if status.get("chart_prepared"):
        lines.append("chart is prepared")
    return lines


def load_bank(subject: str, quiz_dir: str) -> list[dict]:
    """Questions for a subject, or [] when the bank is missing/broken."""
    name = re.sub(r"[^a-z0-9]+", "", (subject or "").lower())
    if not name:
        return []
    try:
        with open(os.path.join(quiz_dir, f"{name}.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    questions = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        options = entry.get("options") or []
        answer = entry.get("answer")
        if not entry.get("q") or len(options) < 2:
            continue
        try:
            answer = int(answer)
        except (TypeError, ValueError):
            continue
        if not 0 <= answer < len(options):
            continue
        questions.append(
            {
                "q": str(entry["q"]),
                "options": [str(o) for o in options],
                "answer": answer,
                "explain": str(entry.get("explain") or ""),
            }
        )
    return questions


def list_subjects(quiz_dir: str) -> list[str]:
    """Subjects with a bank file (sorted, without the .json suffix)."""
    try:
        names = os.listdir(quiz_dir)
    except OSError:
        return []
    return sorted(name[:-5] for name in names if name.endswith(".json"))


def _quiz_normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def check_answer(question: dict, given: str) -> bool:
    """True when ``given`` matches the correct option.

    Accepts the option letter (a/b/c/d), the option number (1-4), or
    the option text itself (case-insensitive, substring either way).
    A single letter only counts when it is the whole answer: "b"
    alone means option B, but "b" inside "database..." must not
    match (v3.6.0 A15 fix for the v3.4.0 quirk — mirrors peter/quiz.py).
    """
    given_norm = _quiz_normalise(given)
    if not given_norm:
        return False
    options = question["options"]
    answer = question["answer"]
    correct = options[answer]
    correct_norm = _quiz_normalise(correct)
    letter = given_norm.split()[-1] if given_norm.split() else ""
    if len(letter) == 1 and letter in "abcd"[: len(options)]:
        if given_norm in (letter, f"option {letter}"):
            if ord(letter) - ord("a") == answer:
                return True
            return False
    if given_norm.isdigit() or (
        given_norm.split()[-1].isdigit()
        and given_norm.replace("option", "").strip().isdigit()
    ):
        num = int(given_norm.split()[-1])
        if num - 1 == answer:
            return True
    if given_norm == correct_norm:
        return True
    if len(given_norm) > 1 and (
        given_norm in correct_norm or correct_norm in given_norm
    ):
        return True
    return False


def mark_fired(alarms: list, alarm: dict, today: str | None = None) -> None:
    """Record that ``alarm`` fired today (in-place)."""
    today = today or datetime.date.today().isoformat()
    alarm["last_fired"] = today


def _decode_header(value: str) -> str:
    """Decode an RFC-2047 encoded header to plain text."""
    if not value:
        return ""
    parts = []
    for chunk, charset in email.header.decode_header(value):
        if isinstance(chunk, bytes):
            try:
                parts.append(chunk.decode(charset or "utf-8", "replace"))
            except (LookupError, UnicodeDecodeError):
                parts.append(chunk.decode("utf-8", "replace"))
        else:
            parts.append(chunk)
    return "".join(parts)


def ask_gemini(prompt: str, api_key: str, timeout: int = 15, opener=None) -> str | None:
    """Ask Gemini one question. Returns the answer text or None."""
    if not api_key or not prompt.strip():
        return None
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-2.0-flash:generateContent?key=" + api_key
    )
    payload = json.dumps(
        {"contents": [{"parts": [{"text": prompt.strip()}]}]}
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}
    )
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
        log.warning("Gemini request failed.")
        return None
    try:
        candidates = data.get("candidates") or []
        parts = candidates[0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts).strip()
        return text or None
    except (IndexError, KeyError, TypeError):
        return None


def _suggest_normalise(text: str) -> str:
    return " ".join(text.strip().lower().split())


#: Function words the word-level matcher must not "correct" on (F1
#: mirror of :mod:`peter.suggest`). A lone generic word exactly
#: matches a token in half the command phrases, so an unrouted query
#: gets a confident wrong suggestion instead of falling through
#: honestly. Typo correction only needs content words.
_WORD_STOPWORDS = frozenset({
    "tell", "how", "what", "is", "are", "was", "were", "me", "my",
    "the", "a", "an", "do", "you", "your", "to", "in", "on", "for",
    "please", "it", "its", "this", "that",
})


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
    :data:`COMMANDS` holds, or a plain iterable of trigger phrases.
    Matching is done per phrase and per word, so both "wether" (a typo
    of "weather") and "tine" (a typo of "time") find their command —
    while a legitimate command, a longer sentence, or a word that is
    already a real word / command token never gets a suggestion
    (PETER 6.0 Phase 2, F1 — mirrors :mod:`peter.suggest`).
    """
    query = _suggest_normalise(query)
    if not query:
        return None
    phrases: list[str] = []
    for entry in commands:
        if isinstance(entry, (list, tuple)) and entry and isinstance(entry[0], (list, tuple)):
            phrases.extend(_suggest_normalise(word) for word in entry[0] if word)
        elif isinstance(entry, dict):
            phrases.extend(
                _suggest_normalise(word) for word in entry.get("keywords", []) if word
            )
        elif isinstance(entry, str):
            phrases.append(_suggest_normalise(entry))
        elif isinstance(entry, (list, tuple)):
            phrases.extend(_suggest_normalise(word) for word in entry if isinstance(word, str))
    if not phrases:
        return None
    query_words = query.split()
    # Whole-phrase match first. The ratio is computed query-first on
    # purpose: difflib's get_close_matches scores phrase-first, which
    # inflates containment. Candidates are ranked by that ratio; a
    # candidate is skipped when the query already contains its words
    # in order and says more.
    ranked = sorted(
        ((difflib.SequenceMatcher(None, query, phrase).ratio(), phrase)
         for phrase in phrases),
        key=lambda item: item[0],
        reverse=True,
    )
    for ratio, phrase in ranked:
        if ratio < SUGGEST_MIN_RATIO:
            break
        phrase_words = phrase.split()
        if (len(query_words) > len(phrase_words)
                and _phrase_words_contained(phrase_words, query_words)):
            continue
        return phrase
    # Word-level match (near-misses only): a word that exactly equals
    # a token is a real word (or already a command word), not a typo,
    # so exact matches are skipped outright.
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
                if abs(len(word) - len(token)) > SUGGEST_MAX_WORD_LEN_DIFF:
                    continue
                ratio = difflib.SequenceMatcher(None, word, token).ratio()
                if ratio >= SUGGEST_MIN_WORD_RATIO and (best is None or ratio > best[0]):
                    best = (ratio, phrase)
    return best[1] if best else None


def _mel_filterbank(n_mels: int = 80, n_fft: int = 512, sample_rate: int = 16000,
                    low_hz: float = 20.0, high_hz: float = 8000.0):
    """(n_mels, n_fft//2+1) triangular mel filter weights (numpy)."""
    import math as _math

    import numpy as np

    def hz_to_mel(hz: float) -> float:
        return 2595.0 * _math.log10(1.0 + hz / 700.0)

    def mel_to_hz(mel: float) -> float:
        return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)

    mel_points = np.linspace(hz_to_mel(low_hz), hz_to_mel(high_hz), n_mels + 2)
    hz_points = mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz_points / sample_rate).astype(int)
    filters = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, centre, right = bins[m - 1], bins[m], bins[m + 1]
        for k in range(left, centre):
            filters[m - 1, k] = (k - left) / max(1, centre - left)
        for k in range(centre, right):
            filters[m - 1, k] = (right - k) / max(1, right - centre)
    return filters


def load_or_create_token(token_path: str | None = None) -> tuple[str, bool]:
    """The per-install dashboard token, creating it on first run.

    Returns (token, created). ``created`` is True only the first
    time — the caller prints the token once then, so the user can paste
    it into the Peter app. The file is mode 0600. ``token_path`` is
    injectable for tests (and honours ``PETER_DASHBOARD_TOKEN_FILE``).
    """
    path = (
        token_path
        or os.environ.get("PETER_DASHBOARD_TOKEN_FILE", "")
        or DEFAULT_TOKEN_PATH
    )
    try:
        with open(path, encoding="utf-8") as f:
            token = f.read().strip()
        if token:
            return token, False
    except OSError:
        pass
    token = secrets.token_hex(32)
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(token + "\n")
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token, True


def _token_matches(provided: str | None, expected: str | None) -> bool:
    """Constant-time token check; False when either side is missing."""
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.strip(), expected.strip())


def _phone_repo_root() -> str:
    """Repo root (parent of android/) — where peter/ lives."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _phone_llm(ctx):
    """The on-device LLM: the Assistant's lazy one, or None.

    Test fakes have no ``llm()`` — they get None (no model).
    """
    accessor = getattr(ctx, "llm", None)
    if callable(accessor):
        try:
            return accessor()
        except Exception:  # noqa: BLE001 - accessor is injected; any failure means "no LLM"
            return None
    return None


def _clean_brain_topic(topic: str) -> str:
    """Strip leftover question words from a notes question.

    "mere notes me dbms kya hai" arrives translated as
    "mere notes me dbms kya" — drop the trailing "kya"/"what is"
    and any leading "what is" so the index is searched for "dbms".
    """
    words = (topic or "").strip().split()
    fillers = {"kya", "what", "is", "hai", "hain", "batao", "tell", "me"}
    while words and words[0] in fillers:
        words.pop(0)
    while words and words[-1] in fillers:
        words.pop()
    return " ".join(words)


def _first_number(text: str):
    """First number in ``text`` as a float, or None."""
    match = re.search(r"(\d+(?:\.\d{1,2})?)", text or "")
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def _set_language(ctx, lang: str) -> None:
    """Switch reply language ("en", "hi" or "bho")."""
    ctx.lang = lang
    ctx.tts_lang = "hi-IN" if lang in ("hi", "bho") else "en-IN"
    code = {"en": "en-IN", "hi": "hi-IN", "bho": "bho-IN"}[lang]
    ctx.say(ctx._msg("lang_set", language=code))


def _extract_image_path(query: str) -> str | None:
    """A file path mentioned in the query, when it exists."""
    match = re.search(r"([~\w\-/\\.]+\.(?:jpg|jpeg|png|bmp|webp))", query)
    if not match:
        return None
    path = os.path.expanduser(match.group(1))
    return path if os.path.isfile(path) else None
