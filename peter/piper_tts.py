"""Piper text-to-speech — a more natural Hindi voice (v3.3.0).

The phone's default TTS engine and pyttsx3 sound robotic in Hindi.
Piper (``piper-tts``, free, on-device, no key, no cloud) speaks with a
natural Hindi voice once its voice model is downloaded (~60 MB, one
time). It is an OPT-IN engine: the default voice chain is unchanged
unless the user picks Piper (``--tts piper`` or "piper voice").

Voice model search order: ``PETER_PIPER_VOICE`` env var, then
``~/.peter/piper/hi_IN-pratham-medium.onnx`` (or the ``en`` model when
the reply language is English), then ``models/piper/`` in the project.
The model file is never in the repo — the user downloads it once (see
README). ``available()`` is False until both the ``piper`` package and
a voice model are present, so the caller can fall back plainly instead
of pretending Piper spoke. The ``piper-tts`` package is imported as
``piper_tts`` on 1.9.x with a fallback to the legacy ``piper`` name on
1.8.x (see :func:`_import_piper_classes`); either version works.
"""

from __future__ import annotations

import logging
import os
import re
import wave

log = logging.getLogger(__name__)


def _import_piper_classes():
    """Import Piper's classes, trying the new package name first.

    piper-tts 1.9.0 renamed the importable package ``piper`` to
    ``piper_tts`` (``import piper`` still works there with a
    DeprecationWarning, removed in 2.0). Try ``piper_tts`` first so
    1.9.x users never see the warning; fall back to the legacy
    ``piper`` name for 1.8.x installs. Raises ImportError when
    neither package is installed.
    """
    try:
        from piper_tts import PiperVoice, SynthesisConfig
    except ImportError:
        from piper import PiperVoice, SynthesisConfig
    return PiperVoice, SynthesisConfig


VOICE_DIR = os.path.join(os.path.expanduser("~"), ".peter", "piper")
VOICE_NAMES = {
    # Hindi voice (installed). Bhojpuri has NO Piper voice (verified
    # 2 Dec 2026 — see docs/multilingual.md): "bho" resolves to the
    # Hindi voice as a LABELLED fallback, never as a Bhojpuri voice.
    "hi": ("hi_IN-pratham-medium.onnx",),
    "bho": ("hi_IN-pratham-medium.onnx",),
    # Marathi / Bengali / Tamil voices, downloaded 2 Dec 2026 for the
    # PETER 5.0 Phase 3 multilingual eval (docs/multilingual.md).
    # mr_IN-google / bn_BD-google are the official Piper voices
    # (mirrored); ta_IN-rasa_female is a community Piper voice
    # (tinisoft, CC-BY-4.0, AI4Bharat Rasa data) — Piper ships no
    # official Tamil voice.
    "mr": ("mr_IN-google-medium.onnx",),
    "bn": ("bn_BD-google-medium.onnx",),
    "ta": ("ta_IN-rasa_female-medium.onnx",),
    "en": ("en_US-lessac-medium.onnx", "en_GB-alan-medium.onnx"),
}

#: Languages whose replies are spoken with the Hindi voice as a
#: labelled fallback (no own Piper voice). ``tts_voice_for_language``
#: reports these as fallbacks so no caller can present them as
#: native voices.
HINDI_VOICE_FALLBACK_LANGS = ("bho",)

#: Speaking rate, as a multiplier on normal speed (1.0 = normal).
#: Stored in voice profiles as ``speech_rate`` (P4 item 106).
#: Piper itself takes no "rate": the wrapper passes
#: ``SynthesisConfig(length_scale=1 / rate)`` — verified against the
#: installed piper-tts (``piper.config.SynthesisConfig.length_scale``:
#: "< 1 is faster, > 1 is slower"). Measured on the hi_IN voice,
#: "Namaste, aap kaise hain": length_scale 0.7 -> 30,720 frames,
#: 1.0 -> 40,704, 1.5 -> 61,696 (1 Dec 2026).
DEFAULT_SPEECH_RATE = 1.0
SPEECH_RATE_MIN = 0.5
SPEECH_RATE_MAX = 2.0


def clamp_speech_rate(rate: float) -> float:
    """Clamp a speaking rate into [SPEECH_RATE_MIN, SPEECH_RATE_MAX]."""
    try:
        rate = float(rate)
    except (TypeError, ValueError):
        return DEFAULT_SPEECH_RATE
    if rate != rate:  # NaN
        return DEFAULT_SPEECH_RATE
    return max(SPEECH_RATE_MIN, min(SPEECH_RATE_MAX, rate))


def speech_rate_to_length_scale(rate: float) -> float:
    """Piper ``length_scale`` for a speaking rate (1/rate, clamped)."""
    return 1.0 / clamp_speech_rate(rate)


#: Region code -> accent label for Piper voice filenames
#: (``xx_YY-name-quality.onnx``). Only the accent of an actually
#: installed voice file is ever reported — see list_available_voices.
_REGION_ACCENTS = {
    "IN": "Hindi (India)",
    "US": "American English",
    "GB": "British English",
    "BD": "Bengali (Bangladesh)",
}

_VOICE_FILE_RE = re.compile(
    r"^([a-z]{2,3})_([A-Z]{2})-([a-z0-9_-]+)-(low|medium|high|x_low)\.onnx$")


def _describe_voice_file(path: str) -> dict | None:
    """Metadata for one Piper ``.onnx`` file, or None when unparsable."""
    name = os.path.basename(path)
    match = _VOICE_FILE_RE.match(name)
    if match is None:
        return None
    lang, region, speaker, quality = match.groups()
    accent = _REGION_ACCENTS.get(region)
    if accent is None:
        accent = f"{lang.upper()} ({region})"
    return {
        "voice_id": name[:-len(".onnx")],
        "lang": lang,
        "accent": accent,
        "speaker": speaker,
        "quality": quality,
        "path": path,
    }


def list_available_voices(voice_dir: str | None = None,
                          project_root: str | None = None) -> list[dict]:
    """Piper voices actually installed on this machine.

    Scans ``~/.peter/piper/`` (and ``<project_root>/models/piper/``
    when given) for ``.onnx`` files. This is the ONLY accent/voice
    list Peter can offer: on 1 Dec 2026 the only installed voice is
    ``hi_IN-pratham-medium`` — Hindi (India). The ``en_US`` /
    ``en_GB`` names in ``VOICE_NAMES`` are download candidates, not
    installed voices, and are NOT listed here. An accent with no
    voice file does not exist for selection purposes.
    """
    dirs = [voice_dir or VOICE_DIR]
    if project_root:
        dirs.append(os.path.join(project_root, "models", "piper"))
    seen: dict[str, dict] = {}
    for directory in dirs:
        try:
            entries = sorted(os.listdir(directory))
        except OSError:
            continue
        for entry in entries:
            if not entry.endswith(".onnx"):
                continue
            info = _describe_voice_file(os.path.join(directory, entry))
            if info is not None:
                seen.setdefault(info["voice_id"], info)
    return sorted(seen.values(), key=lambda v: v["voice_id"])


# -- SSML / prosody (P4 item 96) -------------------------------------------
#
# Verified 1 Dec 2026 against the installed piper-tts: Piper does
# NOT honour SSML. Its phonemiser turns the tags into words — e.g.
# ``<break time="500ms"/>`` is spoken as "break time", ``<prosody
# rate="slow">`` as "prosody rate slow", ``<emphasis>`` as "emphasis
# level strong". So SSML is handled HERE, before Piper ever sees the
# text: tags are parsed, the words are synthesised in segments, and
# what Piper cannot do is stripped and logged, never spoken.
#
# Honoured:  <prosody rate="..."> (per-segment length_scale),
#           <break time="..."/> (real silence inserted),
#           <speak> (stripped, no effect).
# Stripped + logged (NOT honoured): <emphasis> — Piper has no
# emphasis/volume/pitch control for a span (SynthesisConfig has no
# such field); the words are spoken at normal emphasis.
# Unknown tags are stripped and logged, never spoken literally.

#: SSML rate names -> Piper length_scale (1/rate).
PROSODY_RATES = {
    "x-slow": 1.6,
    "slow": 1.3,
    "medium": 1.0,
    "fast": 0.8,
    "x-fast": 0.65,
}
#: Longest <break> honoured (longer values are capped, and logged).
MAX_BREAK_MS = 5000

_TAG_RE = re.compile(r"<(/?)([a-zA-Z]+)((?:\s+[^<>]*)?)(/?)>")
_ATTR_RE = re.compile(r'([a-zA-Z]+)\s*=\s*"([^"]*)"')


def _prosody_length_scale(value: str) -> float | None:
    """Piper length_scale for an SSML ``rate`` value, or None."""
    value = (value or "").strip().lower()
    if value in PROSODY_RATES:
        return PROSODY_RATES[value]
    if value.endswith("%"):
        try:
            pct = float(value[:-1])
        except ValueError:
            return None
        if pct <= 0:
            return None
        return max(0.5, min(2.0, 100.0 / pct))
    try:
        rate = float(value)
    except ValueError:
        return None
    if rate <= 0:
        return None
    return max(0.5, min(2.0, 1.0 / rate))


def _parse_break_ms(value: str) -> int | None:
    """Milliseconds for an SSML ``time`` value (``500ms``/``2s``)."""
    value = (value or "").strip().lower()
    try:
        if value.endswith("ms"):
            return int(float(value[:-2]))
        if value.endswith("s"):
            return int(float(value[:-1]) * 1000)
        return int(float(value))
    except ValueError:
        return None


def parse_ssml(text: str, base_length_scale: float = 1.0) -> tuple[list[dict], list[str]]:
    """Parse SSML-ish input into synthesis segments.

    Returns ``(segments, notes)``. A segment is
    ``{"kind": "speech", "text": ..., "length_scale": ...}`` or
    ``{"kind": "silence", "ms": ...}``. ``notes`` records everything
    stripped or capped (emphasis not honoured, unknown tags, bad
    values) so the caller can log it instead of silently dropping
    the user's markup. Plain text with no tags returns one speech
    segment and no notes.
    """
    segments: list[dict] = []
    notes: list[str] = []
    length_scale = base_length_scale
    pos = 0
    buf: list[str] = []

    def flush() -> None:
        chunk = "".join(buf).strip()
        buf.clear()
        if chunk:
            segments.append({"kind": "speech", "text": chunk,
                             "length_scale": length_scale})

    for match in _TAG_RE.finditer(text or ""):
        buf.append(text[pos:match.start()])
        pos = match.end()
        closing, tag, attrs_raw, self_closing = match.groups()
        tag = tag.lower()
        attrs = dict(_ATTR_RE.findall(attrs_raw or ""))
        if tag == "speak":
            flush()
        elif tag == "prosody" and not closing:
            flush()
            scale = _prosody_length_scale(attrs.get("rate", ""))
            if scale is None:
                notes.append(
                    f"prosody rate {attrs.get('rate', '')!r} not understood; "
                    "using current rate")
            else:
                length_scale = scale
        elif tag == "prosody" and closing:
            flush()
            length_scale = base_length_scale
        elif tag == "break":
            flush()
            ms = _parse_break_ms(attrs.get("time", ""))
            if ms is None:
                notes.append(
                    f"break time {attrs.get('time', '')!r} not understood; "
                    "no pause inserted")
            else:
                if ms > MAX_BREAK_MS:
                    notes.append(
                        f"break of {ms} ms capped at {MAX_BREAK_MS} ms")
                    ms = MAX_BREAK_MS
                if ms > 0:
                    segments.append({"kind": "silence", "ms": ms})
        elif tag == "emphasis":
            if not closing:
                notes.append(
                    "emphasis is not honoured by Piper (no emphasis "
                    "control); words spoken at normal emphasis")
            # Tags stripped; the enclosed words stay in the buffer.
        else:
            notes.append(f"unknown SSML tag <{tag}> stripped, not spoken")
    buf.append(text[pos:])
    flush()
    if not segments:
        segments.append({"kind": "speech", "text": "",
                         "length_scale": base_length_scale})
    return segments, notes


def strip_ssml(text: str) -> str:
    """Plain words of SSML-ish input (tags removed, breaks dropped)."""
    segments, _ = parse_ssml(text)
    return " ".join(s["text"] for s in segments if s["kind"] == "speech")


def contains_ssml(text: str) -> bool:
    """True when ``text`` carries a recognised SSML tag."""
    return bool(re.search(
        r"<(speak|prosody|break|emphasis)(\s[^<>]*)?/?>", text or "",
        re.IGNORECASE))


# -- Roman Hindi (Hinglish) -> Devanagari, for the Hindi voice ---------
#
# Measured defect (2 Dec 2026, round-trip test in
# docs/multilingual.md): the Piper Hindi voice phonemises Latin
# text with English-ish rules, so Roman Hinglish comes out wrong —
# "time batao" was heard by Vosk as "टाइम वार्ता", "alarm lagao 7
# baje" as "अलार्म लगा साथ बेड", "aaj ki tareekh batao" as "आदि कई
# बार था". Devanagari input through the same voice is heard exactly.
# So before the Hindi voice speaks, Roman-script Hindi words are
# transliterated to Devanagari. The English voice path is untouched.
#
# This is a heuristic, not a full transliterator: a wordlist covers
# the everyday assistant vocabulary (harvested from
# evals/voice/codemixed_turns.json plus common Hindi/Bhojpuri
# words), and a rule-based fallback covers the rest. Known limits,
# documented here so nobody mistakes them for bugs:
# * "kaise" is Hindi कैसे here; Bhojpuri writes it कइसे — the same
#   Roman spelling, and the Hindi reading wins (the Bhojpuri path
#   is already a labelled Hindi-voice fallback).
# * "ri" after a consonant becomes ृ only before "sh"
#   (krishna -> कृष्ण); elsewhere it stays रि.
# * Numbers are converted only for 0-20 and round tens; other
#   digits are left as digits.
# * Tokens that look like URLs, emails or code (contain "://" or
#   "@", or mix letters+digits like "abc123") are left alone.

#: Roman Hindi words -> Devanagari. Lowercase keys; lookup is
#: case-insensitive, and the wordlist wins over the rule-based
#: fallback (it fixes the words the rules get wrong: loanwords the
#: way Hindi writes them, and irregular spellings).
_ROMAN_HINDI_WORDS = {
    # Pronouns / question words / helpers.
    "main": "मैं", "mera": "मेरा", "meri": "मेरी",
    "mere": "मेरे", "mujhe": "मुझे", "mujhko": "मुझको",
    "tum": "तुम", "tumhara": "तुम्हारा", "tumhari": "तुम्हारी",
    "tumhe": "तुम्हें", "tumko": "तुमको", "tera": "तेरा",
    "teri": "तेरी", "aap": "आप", "aapka": "आपका", "aapki": "आपकी",
    "usko": "उसको", "isko": "इसको", "yeh": "यह", "ye": "ये",
    "woh": "वह", "vo": "वो", "kya": "क्या", "kaun": "कौन",
    "kab": "कब", "kyun": "क्यों", "kyon": "क्यों", "kaise": "कैसे",
    "kahan": "कहाँ", "kahaan": "कहाँ", "kidhar": "किधर",
    "idhar": "इधर", "udhar": "उधर", "kaisa": "कैसा", "kaisi": "कैसी",
    "kitna": "कितना", "kitni": "कितनी", "kitne": "कितने",
    "ka": "का", "ki": "की", "ke": "के", "ko": "को", "se": "से",
    "mein": "में", "me": "में", "par": "पर", "tak": "तक",
    "aur": "और", "ya": "या", "lekin": "लेकिन", "magar": "मगर",
    "agar": "अगर", "jab": "जब", "tab": "तब", "phir": "फिर",
    "fir": "फिर", "bhi": "भी", "hi": "ही", "to": "तो",
    "nahi": "नहीं", "nahin": "नहीं", "haan": "हाँ", "han": "हाँ",
    "hai": "है", "hain": "हैं", "ho": "हो", "hua": "हुआ",
    "hui": "हुई", "hoga": "होगा", "hogi": "होगी",
    # Verbs.
    "karo": "करो", "karna": "करना", "kar": "कर", "karte": "करते",
    "do": "दो", "lo": "लो",
    "de": "दे", "dena": "देना", "lena": "लेना", "jao": "जाओ",
    "aao": "आओ", "jana": "जाना", "aana": "आना", "bolo": "बोलो",
    "bol": "बोल", "suno": "सुनो", "sunao": "सुनाओ", "sun": "सुन",
    "dekho": "देखो", "khao": "खाओ", "piyo": "पियो", "so": "सो",
    "utho": "उठो", "baitho": "बैठो", "chalo": "चलो", "ruko": "रुको",
    "lagao": "लगाओ", "lagana": "लगाना", "batao": "बताओ",
    "batana": "बताना", "rakhna": "रखना", "rakho": "रखो",
    "yaad": "याद", "bhool": "भूल",
    # Time / numbers.
    "aaj": "आज", "kal": "कल", "parso": "परसों", "abhi": "अभी",
    "ab": "अब", "subah": "सुबह", "dopahar": "दोपहर", "shaam": "शाम",
    "raat": "रात", "din": "दिन", "hafte": "हफ्ते", "mahina": "महीना",
    "saal": "साल", "baje": "बजे", "minute": "मिनट", "ghanta": "घंटा",
    "ek": "एक", "teen": "तीन", "chaar": "चार",
    "paanch": "पाँच", "chhah": "छह", "saat": "सात", "aath": "आठ",
    "nau": "नौ", "das": "दस",
    # Everyday nouns / adjectives.
    "ghar": "घर", "paani": "पानी", "khana": "खाना", "kaam": "काम",
    "paisa": "पैसा", "phone": "फ़ोन", "gaana": "गाना",
    "geet": "गीत", "kitaab": "किताब", "kitab": "किताब",
    "photo": "फ़ोटो", "video": "वीडियो", "khabar": "खबर",
    "mausam": "मौसम", "baarish": "बारिश", "garmi": "गर्मी",
    "sardi": "सर्दी", "dilli": "दिल्ली", "delhi": "दिल्ली",
    "bharat": "भारत", "hindi": "हिंदी", "english": "इंग्लिश",
    "achha": "अच्छा", "accha": "अच्छा", "bura": "बुरा",
    "bada": "बड़ा", "chhota": "छोटा", "naya": "नया",
    "purana": "पुराना", "jaldi": "जल्दी", "dheere": "धीरे",
    "bahut": "बहुत", "thoda": "थोड़ा", "zyada": "ज़्यादा",
    "sab": "सब", "kuch": "कुछ", "koi": "कोई",
    # Loanwords the way Hindi writes them.
    "time": "टाइम", "timer": "टाइमर", "alarm": "अलार्म",
    "date": "डेट", "tareekh": "तारीख", "news": "न्यूज़",
    "weather": "वेदर", "joke": "जोक", "meeting": "मीटिंग",
    "expense": "एक्सपेंस", "kharcha": "खर्चा", "quote": "कोट",
    "plus": "प्लस",
    # Greetings / people.
    "arre": "अरे", "theek": "ठीक", "shukriya": "शुक्रिया",
    "dhanyavad": "धन्यवाद", "namaste": "नमस्ते",
    "namaskar": "नमस्कार", "alvida": "अलविदा", "bhai": "भाई",
    "behen": "बहन", "dost": "दोस्त", "yaar": "यार", "beta": "बेटा",
    "baccha": "बच्चा", "ladka": "लड़का", "ladki": "लड़की",
    "aadmi": "आदमी", "aurat": "औरत", "naam": "नाम",
    # Bhojpuri words (same voice path; Hindi reading wins on clashes).
    "raur": "रउर", "raura": "रउरा", "tohar": "तोहर",
    "hamar": "हमार", "bani": "बानी", "ba": "बा", "hau": "हउ",
    "kaisan": "कइसन", "kahwa": "कहवाँ", "kaha": "कहा",
    # Words the rule-based fallback gets wrong (loose Hinglish
    # spellings where the unwritten inherent vowel matters, or
    # retroflexes): "kamra" is कमरा, not कम्र; "samay" is समय,
    # not संअय; "ram" is राम; "krishna" is कृष्ण.
    "ram": "राम", "kamra": "कमरा", "samay": "समय",
    "ja": "जा", "jaa": "जा", "raha": "रहा", "rahaa": "रहा",
    "lamba": "लंबा", "jaha": "जहाँ", "waha": "वहाँ", "yaha": "यहाँ",
    "bata": "बता", "kha": "खा", "aaja": "आजा", "peena": "पीना",
    "sona": "सोना", "rona": "रोना", "hasna": "हँसना",
    "khelna": "खेलना", "padhna": "पढ़ना", "likhna": "लिखना",
    "samajhna": "समझना", "krishna": "कृष्ण",
    "hrishikesh": "हृषीकेश", "play": "प्ले", "coldplay": "कोल्डप्ले",
    "data": "डेटा", "idea": "आइडिया", "pizza": "पिज़्ज़ा",
    "sofa": "सोफ़ा", "pariksha": "परीक्षा",
    # -ngh is lexical: singh is सिंह (silent g), sangh is संघ.
    "singh": "सिंह", "sangh": "संघ",
    # Final -i is long ई in these common words (haldi is हल्दी,
    # not हल्दि); the rule-based fallback keeps short ि.
    "manav": "मानव", "haldi": "हल्दी", "rani": "रानी",
    "nani": "नानी", "dadi": "दादी", "beti": "बेटी",
    "chhoti": "छोटी", "badi": "बड़ी", "kanha": "कान्हा",
    # English loanwords the way Hindi writes them (ट, not त).
    "test": "टेस्ट", "best": "बेस्ट", "rest": "रेस्ट",
    "fast": "फ़ास्ट", "last": "लास्ट", "first": "फ़र्स्ट",
    "next": "नेक्स्ट", "list": "लिस्ट", "post": "पोस्ट",
    "cost": "कॉस्ट", "most": "मोस्ट", "just": "जस्ट",
    "must": "मस्ट",
}

#: Standalone digits -> Hindi words (0-20 and round tens only).
_HINDI_NUMBERS = {
    0: "शून्य", 1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पाँच",
    6: "छह", 7: "सात", 8: "आठ", 9: "नौ", 10: "दस", 11: "ग्यारह",
    12: "बारह", 13: "तेरह", 14: "चौदह", 15: "पंद्रह", 16: "सोलह",
    17: "सत्रह", 18: "अठारह", 19: "उन्नीस", 20: "बीस",
    30: "तीस", 40: "चालीस", 50: "पचास", 60: "साठ", 70: "सत्तर",
    80: "अस्सी", 90: "नब्बे",
}

#: Roman consonant clusters -> Devanagari consonant (longest first).
_CONSONANTS = (
    ("ksh", "क्ष"), ("chh", "छ"), ("kh", "ख"), ("gh", "घ"),
    ("ch", "च"), ("jh", "झ"), ("th", "थ"), ("dh", "ध"),
    ("ph", "फ"), ("bh", "भ"), ("sh", "श"), ("k", "क"),
    ("g", "ग"), ("c", "क"), ("j", "ज"), ("t", "त"), ("d", "द"),
    ("n", "न"), ("p", "प"), ("f", "फ़"), ("b", "ब"), ("m", "म"),
    ("y", "य"), ("r", "र"), ("l", "ल"), ("v", "व"), ("w", "व"),
    ("s", "स"), ("h", "ह"), ("q", "क़"), ("z", "ज़"), ("x", "क्स"),
)

#: Roman vowel -> (independent vowel, matra). "a" has no matra
#: (it is the consonant's inherent vowel).
_VOWELS = {
    "aa": ("आ", "ा"), "ii": ("ई", "ी"), "ee": ("ई", "ी"),
    "uu": ("ऊ", "ू"), "oo": ("ऊ", "ू"), "ai": ("ऐ", "ै"),
    "au": ("औ", "ौ"), "a": ("अ", ""), "i": ("इ", "ि"),
    "u": ("उ", "ु"), "e": ("ए", "े"), "o": ("ओ", "ो"),
}

#: "ri" after a consonant -> ृ only before "sh" (krishna, hrishikesh).
_RI_VOWEL_BEFORE = ("sh",)

#: What may follow "n"/"m" for it to be an anusvara (ं) rather than
#: a conjunct: stops, sibilants and "sh" — but NOT y/r/l/v/w/h
#: (kanya -> कन्या, kanha -> कान्हा, kamra -> कमरा are conjuncts
#: or plain consonants, not anusvaras). "h" counts only when it is
#: the last letter (sinh -> सिंह).
_ANUSVARA_DIGRAPHS = ("kh", "gh", "ch", "jh", "th", "dh", "ph",
                      "bh", "sh")
_ANUSVARA_SINGLES = frozenset("kgcjtdpbs")


def _anusvara_trigger(text: str, pos: int) -> bool:
    """True when the consonant at ``pos`` makes a preceding n/m ं."""
    rest = text[pos:]
    if rest[:2] in _ANUSVARA_DIGRAPHS:
        return True
    if rest[:1] in _ANUSVARA_SINGLES:
        return True
    # Word-final "h" after "n" (sinh -> सिंह); elsewhere n+h is a
    # conjunct (kanha -> कान्हा).
    if rest == "h":
        return True
    return False

_VIRAMA = "\u094d"
_ANUSVARA = "\u0902"
_LATIN_WORD_RE = re.compile(r"[A-Za-z]+")


def _transliterate_word(word: str) -> str:
    """One lowercase Roman word -> Devanagari (rule-based fallback).

    Syllable scan: a consonant carries its inherent "a" unless a
    vowel follows (then the vowel's matra), or another consonant
    follows (then a virama joins them). A word-medial/final "n"
    after a vowel is an anusvara (kahan -> कहाँ, mein -> मैं);
    "m" before a consonant is an anusvara (lamba -> लंबा) but
    word-final "m" stays म (naam -> नाम), and word-initial "n"/"m"
    are always consonants (naam -> नाम, never ंाम).
    """
    text = word.lower()
    if text in _ROMAN_HINDI_WORDS:
        return _ROMAN_HINDI_WORDS[text]
    out: list[str] = []
    pending = False  # last emitted char is a bare consonant
    prev_vowel = False  # last emitted sound was a vowel
    retroflex = False  # a ृ was emitted: later sh->ष, n->ण (णत्व)
    i = 0
    n = len(text)
    while i < n:
        matched = False
        # Vowel (longest match: aa/ii/ee/uu/oo/ai/au, then one).
        for length in (2, 1):
            piece = text[i:i + length]
            if piece in _VOWELS:
                independent, matra = _VOWELS[piece]
                if pending:
                    # Hinglish drops the doubled "a": a word-final
                    # "a" after a consonant is long आ (ja -> जा,
                    # raha -> रहा, kya -> क्या), not the short
                    # inherent vowel.
                    if piece == "a" and i + len(piece) == n:
                        matra = "\u093e"  # ा
                    out.append(matra)
                    pending = False
                else:
                    out.append(independent)
                prev_vowel = True
                i += length
                matched = True
                break
        if matched:
            continue
        # "ri" as a vowel after a consonant (krishna -> कृष्ण).
        if text[i:i + 2] == "ri" and pending and \
                text[i + 2:i + 4] in _RI_VOWEL_BEFORE:
            out.append("\u0943")  # ृ
            pending = False
            prev_vowel = True
            retroflex = True
            i += 2
            continue
        # Consonant (longest match).
        for cluster, deva in _CONSONANTS:
            if text.startswith(cluster, i):
                if cluster in ("n", "m") and not pending and prev_vowel:
                    # Anusvara only before a stop/sibilant (sundar
                    # -> सुंदर, lamba -> लंबा); before y/r/l/v/h or
                    # a vowel it stays a consonant (kanya -> कन्या,
                    # samay -> समय, manav -> मानव). Word-final "n"
                    # is an anusvara (kahan -> कहाँ) but word-final
                    # "m" stays म (naam -> नाम).
                    if cluster == "n" and i + 1 == n:
                        is_anusvara = True
                    elif i + 1 == n:
                        is_anusvara = False
                    else:
                        is_anusvara = _anusvara_trigger(text, i + 1)
                    if is_anusvara:
                        out.append(_ANUSVARA)
                        prev_vowel = False
                        i += 1
                        matched = True
                        break
                if retroflex and cluster == "sh":
                    deva = "\u0937"  # ष (after ृ: krishna -> कृष्ण)
                if retroflex and cluster == "n":
                    deva = "\u0923"  # ण (after ृ)
                if pending:
                    out.append(_VIRAMA)
                out.append(deva)
                pending = True
                prev_vowel = False
                i += len(cluster)
                matched = True
                break
        if matched:
            continue
        # Unknown character: keep it, it breaks the syllable.
        out.append(text[i])
        pending = False
        prev_vowel = False
        i += 1
    return "".join(out)


def roman_hindi_to_devanagari(text: str) -> str:
    """Transliterate the Roman-script words in ``text`` to Devanagari.

    Devanagari text, punctuation, whitespace and numbers-as-words
    pass through; standalone integers 0-20 / round tens become Hindi
    words ("7 baje" -> "सात बजे"); URLs, emails and mixed
    letter+digit tokens are left alone.
    """
    if not text:
        return text
    parts = re.split(r"(\s+)", text)
    converted: list[str] = []
    for part in parts:
        if not part or part.isspace():
            converted.append(part)
            continue
        if "://" in part or "@" in part:
            converted.append(part)
            continue
        if part.isdigit():
            try:
                converted.append(_HINDI_NUMBERS.get(int(part), part))
            except ValueError:
                converted.append(part)
            continue
        if re.search(r"[0-9]", part):
            # Mixed letter+digit token (abc123, 7th): leave alone.
            converted.append(part)
            continue
        converted.append(_LATIN_WORD_RE.sub(
            lambda m: _transliterate_word(m.group(0)), part))
    return "".join(converted)


def tts_voice_for_language(lang: str) -> dict:
    """Which Piper voice speaks ``lang``, and whether it is a fallback.

    Returns ``{"voice_id", "lang", "fallback", "note"}``. ``fallback``
    is True when the language has no own Piper voice and is spoken
    with another language's voice (today only ``bho`` -> Hindi);
    the note says so in plain words so no caller can present the
    fallback as a native voice. ``voice_id`` is None when no voice
    (own or fallback) is known for the language.
    """
    lang = (lang or "").strip().lower().replace("_", "-").split("-")[0]
    if lang in HINDI_VOICE_FALLBACK_LANGS:
        names: tuple[str, ...] | None = VOICE_NAMES.get("hi", ())
        voice_id = names[0][:-len(".onnx")] if names else None
        return {
            "voice_id": voice_id,
            "lang": lang,
            "fallback": True,
            "note": (f"No Piper voice exists for {lang}; spoken with "
                     "the Hindi voice as a labelled fallback, never "
                     "presented as a native voice."),
        }
    names = VOICE_NAMES.get(lang)
    if not names:
        return {"voice_id": None, "lang": lang, "fallback": False,
                "note": f"No Piper voice is known for {lang}."}
    return {"voice_id": names[0][:-len(".onnx")], "lang": lang,
            "fallback": False,
            "note": f"Piper voice {names[0]} speaks {lang}."}


def find_voice_model(lang: str = "hi", voice_path: str | None = None,
                     project_root: str | None = None) -> str | None:
    """Path of a Piper voice model for ``lang``, or None."""
    candidates: list[str] = []
    if voice_path:
        candidates.append(voice_path)
    env_path = os.environ.get("PETER_PIPER_VOICE", "").strip()
    if env_path:
        candidates.append(env_path)
    for name in VOICE_NAMES.get(lang, VOICE_NAMES["hi"]):
        candidates.append(os.path.join(VOICE_DIR, name))
    if project_root:
        for name in VOICE_NAMES.get(lang, VOICE_NAMES["hi"]):
            candidates.append(os.path.join(project_root, "models", "piper", name))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


class PiperSpeaker:
    """Speak with Piper. ``available()`` is False without package+model.

    ``speech_rate`` is the speaking-speed multiplier (1.0 = normal,
    >1 faster, <1 slower; clamped to [0.5, 2.0]) and is passed to
    Piper as ``SynthesisConfig(length_scale=1/rate)`` — the only
    speed control the installed piper-tts exposes. ``voice_id`` is
    one of :func:`list_available_voices` (e.g.
    ``"hi_IN-pratham-medium"``); an unknown id raises ValueError
    listing what is actually installed.
    """

    def __init__(self, lang: str = "hi", voice_path: str | None = None,
                 project_root: str | None = None,
                 speech_rate: float = DEFAULT_SPEECH_RATE,
                 voice_id: str | None = None):
        self.lang = lang
        self.speech_rate = clamp_speech_rate(speech_rate)
        self.voice_id = voice_id
        if voice_id is not None:
            available = {v["voice_id"]: v for v in list_available_voices(
                project_root=project_root)}
            if voice_id not in available:
                raise ValueError(
                    f"voice {voice_id!r} is not installed; installed "
                    f"voices: {sorted(available) or ['none']}")
            voice_path = available[voice_id]["path"]
            self.lang = available[voice_id]["lang"]
        self.voice_path = find_voice_model(lang, voice_path, project_root)
        self._voice = None
        if self.voice_path is None:
            return
        try:
            PiperVoice, _ = _import_piper_classes()

            self._voice = PiperVoice.load(self.voice_path)
        except (ImportError, OSError, RuntimeError, ValueError, AttributeError, TypeError) as exc:
            log.warning("Could not load the Piper voice (%s).", exc)
            self._voice = None

    def available(self) -> bool:
        """True when Piper and a voice model are both ready."""
        return self._voice is not None

    @property
    def sample_rate(self) -> int | None:
        """Voice sample rate in Hz, or None when unavailable."""
        return self._voice.config.sample_rate if self._voice else None

    def _synth_config(self, speech_rate: float | None = None):
        """SynthesisConfig carrying the speaking rate.

        Deterministic synthesis: Piper's VITS voice samples its
        stochastic duration predictor on every run, so the same
        text at the same rate varied ~+/-7% in frame count run to
        run (measured 2 Dec 2026: "Namaste aap kaise hain"
        31,232-33,536 frames at rate 1.0), which made the SSML
        slow/fast frame ratio (nominal 1.625) dip to 1.26 and fail
        the >1.3 bar. Zero noise makes synthesis identical across
        runs (verified: same frame count 3/3 runs) and keeps
        cached first-chunk audio exact.
        """
        _PiperVoice, SynthesisConfig = _import_piper_classes()

        return SynthesisConfig(
            length_scale=speech_rate_to_length_scale(
                self.speech_rate if speech_rate is None else speech_rate),
            noise_scale=0.0,
            noise_w_scale=0.0)

    def _silence_frames(self, ms: int) -> bytes:
        """``ms`` milliseconds of silence as raw 16-bit mono frames."""
        if self._voice is None:
            return b""
        rate = self._voice.config.sample_rate
        return b"\x00\x00" * int(rate * ms / 1000)

    def _synthesize_plain(self, text: str,
                          speech_rate: float | None = None) -> bytes | None:
        """One SSML-free string to WAV bytes (single length_scale)."""
        import io

        if self._voice is None:
            return None
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self._voice.config.sample_rate)
            for chunk in self._voice.synthesize(
                    text, syn_config=self._synth_config(speech_rate)):
                wav.writeframes(chunk.audio_int16_bytes)
        return buffer.getvalue()

    def _prepare_text(self, text: str) -> str:
        """Text as the voice should receive it.

        For Hindi-family voices (``hi`` / the Bhojpuri Hindi-voice
        fallback) Roman-script Hindi words are transliterated to
        Devanagari first (see :func:`roman_hindi_to_devanagari`) —
        the Hindi voice mispronounces Roman Hinglish badly without
        it. Other voices get the text unchanged.
        """
        if self.lang in ("hi", "bho"):
            return roman_hindi_to_devanagari(text)
        return text

    def synthesize_ssml(self, text: str,
                        speech_rate: float | None = None) -> bytes | None:
        """Synthesise SSML-ish input (see :func:`parse_ssml`).

        ``<prosody rate>`` changes speed per segment, ``<break>``
        inserts real silence, ``<emphasis>`` and unknown tags are
        stripped (and logged) — Piper would otherwise speak the tag
        names aloud. Returns None on failure.
        """
        if self._voice is None or not (text or "").strip():
            return None
        base = speech_rate_to_length_scale(
            self.speech_rate if speech_rate is None else speech_rate)
        segments, notes = parse_ssml(text, base_length_scale=base)
        for note in notes:
            log.info("SSML: %s", note)
        try:
            import io

            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(self._voice.config.sample_rate)
                for segment in segments:
                    if segment["kind"] == "silence":
                        wav.writeframes(
                            self._silence_frames(segment["ms"]))
                        continue
                    rate = 1.0 / segment["length_scale"]
                    for chunk in self._voice.synthesize(
                            self._prepare_text(segment["text"]),
                            syn_config=self._synth_config(rate)):
                        wav.writeframes(chunk.audio_int16_bytes)
            return buffer.getvalue()
        except (RuntimeError, OSError, ValueError, AttributeError, TypeError):
            log.exception("Piper SSML synthesis failed.")
            return None

    def synthesize_wav(self, text: str,
                       speech_rate: float | None = None) -> bytes | None:
        """Synthesise ``text`` to 16-bit mono WAV bytes. None on failure.

        piper-tts's ``synthesize`` returns an iterable of audio chunks
        (it does not take a WAV file argument), so the chunks are
        written out here. Input carrying SSML tags is routed through
        :meth:`synthesize_ssml`; plain text takes the fast path.
        ``speech_rate`` overrides the speaker's rate for this call.
        """
        if self._voice is None or not (text or "").strip():
            return None
        if contains_ssml(text):
            return self.synthesize_ssml(text, speech_rate=speech_rate)
        try:
            return self._synthesize_plain(
                self._prepare_text(text), speech_rate)
        except (RuntimeError, OSError, ValueError, AttributeError, TypeError):
            log.exception("Piper synthesis failed.")
            return None

    def speak_to_file(self, text: str, out_path: str) -> bool:
        """Synthesise ``text`` straight to a WAV file. False on failure."""
        data = self.synthesize_wav(text)
        if data is None:
            return False
        try:
            with open(out_path, "wb") as f:
                f.write(data)
            return True
        except OSError:
            return False
