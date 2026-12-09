"""PETER 5.0 Phase 3 (tasks 3.9/3.10) multilingual tests.

Covers the voice-layer work, not the router (another worker owns
it) and not human listening (none was done):

* Roman Hindi -> Devanagari transliteration for the Hindi voice
  (``peter/piper_tts.py``) — pure, needs no model.
* Voice-for-language mapping (``tts_voice_for_language``) — the
  Bhojpuri Hindi-voice fallback is labelled, never native.
* Per-language Vosk registry (``peter/offline.py``) — hermetic,
  uses tmp model dirs; Vosk publishes no mr/ta/bn model.
* Phrase-set schemas (``evals/voice/*_phrases.json``) — every
  phrase has id/text/gloss (+ transliteration for mr/ta/bn),
  ids are unique, texts are non-empty.
* Results integrity (``evals/voice/*_results.json``) — a run that
  did not measure reports ``blocked`` with ``mean_wer`` None, never
  an invented score; a measured run's per-phrase rows match ``n``.
* The Hinglish round-trip harness — the "before" (raw Roman) path
  and the "after" (transliterated) path are both exercised through
  the real Hindi voice when it is present, skipped honestly when
  it is not.
"""

from __future__ import annotations

import io
import json
import os
import wave

import pytest

from peter.piper_tts import (
    PiperSpeaker,
    roman_hindi_to_devanagari,
    tts_voice_for_language,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVALS_DIR = os.path.join(REPO_ROOT, "evals", "voice")

HI_VOICE = os.path.join(
    os.path.expanduser("~"), ".peter", "piper", "hi_IN-pratham-medium.onnx")


def _needs_piper_hi():
    if not os.path.isfile(HI_VOICE):
        pytest.skip("Piper Hindi voice not present")
    pytest.importorskip("piper_tts", reason="piper-tts not installed")


def _wav_seconds(wav_bytes: bytes) -> float:
    """Duration in seconds of 16-bit mono WAV bytes."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
        return wav.getnframes() / wav.getframerate()


# -- transliteration: wordlist ---------------------------------------------

@pytest.mark.parametrize("roman,devanagari", [
    ("time batao", "टाइम बताओ"),
    ("alarm lagao 7 baje", "अलार्म लगाओ सात बजे"),
    ("aaj ki tareekh batao", "आज की तारीख बताओ"),
    ("mujhe ek timer lagana hai", "मुझे एक टाइमर लगाना है"),
    ("mera naam Ram hai", "मेरा नाम राम है"),
    ("kahan ho tum", "कहाँ हो तुम"),
    ("paanch minute", "पाँच मिनट"),
    ("samay kya hai", "समय क्या है"),
    ("kal meri pariksha hai", "कल मेरी परीक्षा है"),
])
def test_roman_hindi_wordlist(roman, devanagari):
    assert roman_hindi_to_devanagari(roman) == devanagari


# -- transliteration: rules -------------------------------------------------

@pytest.mark.parametrize("roman,devanagari", [
    ("kanya", "कन्या"),      # n before y is a conjunct, not ं
    ("kanha", "कान्हा"),     # n before h (not final) is a conjunct
    ("sinh", "सिंह"),        # word-final n+h after a vowel is ं
    ("singh", "सिंह"),       # -ngh is lexical (wordlist)
    ("sundar", "सुंदर"),     # n before a stop is ं
    ("lamba", "लंबा"),       # m before a stop is ं
    ("naam", "नाम"),         # word-final m stays म
    ("karta", "कर्ता"),      # r + stop is a conjunct
    ("kamra", "कमरा"),       # m + r is NOT a conjunct (wordlist)
    ("haldi", "हल्दी"),      # final -i is long ई here (wordlist)
    ("ja", "जा"),            # word-final "a" after a consonant is आ
    ("raha", "रहा"),
    ("kya", "क्या"),
    ("krishna", "कृष्ण"),    # ri before sh -> ृ, then ष/ण
    ("hun", "हुं"),          # word-final n after a vowel is ं
])
def test_roman_hindi_rules(roman, devanagari):
    assert roman_hindi_to_devanagari(roman) == devanagari


def test_roman_hindi_leaves_devanagari_alone():
    assert roman_hindi_to_devanagari("समय क्या है") == "समय क्या है"


def test_roman_hindi_leaves_urls_emails_and_mixed_tokens():
    # No Hindi words in this string: every token is a URL, an
    # email or a mixed letter+digit token, so nothing changes.
    text = "https://example.com mail@example.com abc123"
    assert roman_hindi_to_devanagari(text) == text
    # ...while a Hindi word next to them still transliterates.
    assert roman_hindi_to_devanagari(
        "https://example.com aur mail@example.com") == (
        "https://example.com और mail@example.com")


def test_roman_hindi_digits_become_words():
    assert roman_hindi_to_devanagari("7 baje") == "सात बजे"
    assert roman_hindi_to_devanagari("15 minute") == "पंद्रह मिनट"
    # Numbers outside 0-20 / round tens are left as digits.
    assert roman_hindi_to_devanagari("21 baje") == "21 बजे"


def test_roman_hindi_empty_and_punctuation():
    assert roman_hindi_to_devanagari("") == ""
    assert roman_hindi_to_devanagari("time batao!") == "टाइम बताओ!"


# -- voice-for-language mapping --------------------------------------------

def test_bhojpuri_is_a_labelled_hindi_fallback():
    info = tts_voice_for_language("bho")
    assert info["fallback"] is True
    assert info["voice_id"] == "hi_IN-pratham-medium"
    assert "No Piper voice exists for bho" in info["note"]


def test_marathi_tamil_bengali_have_own_voices():
    assert tts_voice_for_language("mr") == {
        "voice_id": "mr_IN-google-medium", "lang": "mr",
        "fallback": False,
        "note": "Piper voice mr_IN-google-medium.onnx speaks mr.",
    }
    assert tts_voice_for_language("bn")["voice_id"] == "bn_BD-google-medium"
    assert tts_voice_for_language("ta")["voice_id"] == "ta_IN-rasa_female-medium"
    assert tts_voice_for_language("ta")["fallback"] is False


def test_unknown_language_has_no_voice():
    info = tts_voice_for_language("xx")
    assert info["voice_id"] is None
    assert info["fallback"] is False


# -- Hindi voice applies transliteration ------------------------------------

def test_hindi_voice_prepares_roman_text():
    _needs_piper_hi()
    speaker = PiperSpeaker(lang="hi")
    assert speaker.available()
    assert speaker._prepare_text("time batao") == "टाइम बताओ"
    assert speaker._prepare_text("समय क्या है") == "समय क्या है"


def test_english_voice_does_not_transliterate():
    en_voice = os.path.join(
        os.path.expanduser("~"), ".peter", "piper",
        "en_US-lessac-medium.onnx")
    if not os.path.isfile(en_voice):
        pytest.skip("Piper English voice not present")
    pytest.importorskip("piper_tts", reason="piper-tts not installed")
    speaker = PiperSpeaker(lang="en")
    assert speaker.available()
    assert speaker._prepare_text("time batao") == "time batao"


def test_hindi_voice_speaks_roman_hinglish():
    """Roman Hinglish through the Hindi voice yields real audio."""
    _needs_piper_hi()
    speaker = PiperSpeaker(lang="hi")
    data = speaker.synthesize_wav("time batao")
    assert data is not None
    assert 0.3 < _wav_seconds(data) < 5.0


# -- Bhojpuri speaker path uses the Hindi voice, not English ---------------

def test_bhojpuri_config_gets_hindi_piper_voice():
    """Speaker with a Bhojpuri config must not pick the English voice.

    Regression test for the old behaviour, where ``_piper_speaker``
    mapped every non-Hindi language to "en" — so Bhojpuri replies
    were read aloud as English.
    """
    _needs_piper_hi()
    from peter.speech import Speaker

    class _Config:
        language = "bho-IN"
        voice_rate = 150
        speech_rate = 1.0
        tts_engine = "piper"

    speaker = Speaker(_Config())
    piper = speaker._piper_speaker()
    assert piper is not None
    assert speaker._piper_voice_lang == "hi"
    assert speaker._piper_config_lang.startswith("bho")


# -- per-language Vosk registry (hermetic) ----------------------------------

def test_vosk_registry_mr_ta_bn_have_no_model(tmp_path, monkeypatch):
    import peter.offline as offline

    monkeypatch.setattr(offline, "MODEL_BASE", str(tmp_path))
    for lang in ("mr", "ta", "bn"):
        assert offline.find_model(lang=lang) is None
        assert offline.vosk_model_available(lang) is False
    assert "mr" in offline.VOSK_NO_OWN_MODEL_LANGS
    assert "ta" in offline.VOSK_NO_OWN_MODEL_LANGS
    assert "bn" in offline.VOSK_NO_OWN_MODEL_LANGS


def test_vosk_registry_finds_installed_model(tmp_path, monkeypatch):
    import peter.offline as offline

    model_dir = tmp_path / "vosk-model-small-hi-0.22"
    (model_dir / "conf").mkdir(parents=True)
    monkeypatch.setattr(offline, "MODEL_BASE", str(tmp_path))
    assert offline.find_model(lang="hi") == str(model_dir)
    # Bhojpuri resolves to the Hindi model (documented fallback).
    assert offline.find_model(lang="bho") == str(model_dir)
    assert offline.vosk_model_available("hi") is True
    recognizer = offline.OfflineRecognizer(lang="hi")
    assert recognizer.model_dir == str(model_dir)


def test_vosk_registry_explicit_path_wins(tmp_path, monkeypatch):
    import peter.offline as offline

    model_dir = tmp_path / "custom-model"
    (model_dir / "am").mkdir(parents=True)
    monkeypatch.setattr(offline, "MODEL_BASE", str(tmp_path))
    assert offline.find_model(model_dir=str(model_dir)) == str(model_dir)


# -- phrase-set schemas ------------------------------------------------------

PHRASE_SETS = {
    "hindi_phrases_expanded.json": ("hi", 15, False),
    "bhojpuri_phrases.json": ("bho", 24, False),
    "marathi_phrases.json": ("mr", 12, True),
    "tamil_phrases.json": ("ta", 12, True),
    "bengali_phrases.json": ("bn", 12, True),
    "hinglish_roundtrip.json": ("hinglish", 8, False),
}


@pytest.mark.parametrize(
    "filename,lang,n,needs_transliteration",
    [(f, lang, n, t) for f, (lang, n, t) in PHRASE_SETS.items()],
    ids=list(PHRASE_SETS),
)
def test_phrase_set_schema(filename, lang, n, needs_transliteration):
    path = os.path.join(EVALS_DIR, filename)
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    assert data["language"].startswith(lang) or lang in data["language"], (
        f"{filename}: language field {data['language']!r} does not match {lang!r}")
    phrases = data["phrases"]
    assert len(phrases) == n, f"{filename}: expected {n} phrases"
    ids = [p["id"] for p in phrases]
    assert len(set(ids)) == len(ids), f"{filename}: duplicate phrase ids"
    for phrase in phrases:
        assert phrase["id"] and phrase["text"].strip(), phrase
        assert phrase["gloss"].strip(), phrase
        if needs_transliteration:
            assert phrase.get("transliteration", "").strip(), phrase
        if filename == "hinglish_roundtrip.json":
            assert phrase.get("ref", "").strip(), phrase


# -- results integrity: never an invented score ------------------------------

RESULT_FILES = [
    "hindi_stt_vosk_results.json",
    "bhojpuri_stt_vosk_results.json",
    "marathi_stt_indic_results.json",
    "tamil_stt_indic_results.json",
    "bengali_stt_indic_results.json",
    "hinglish_roundtrip_results.json",
]


@pytest.mark.parametrize("filename", RESULT_FILES)
def test_results_file_integrity(filename):
    path = os.path.join(EVALS_DIR, filename)
    if not os.path.isfile(path):
        pytest.skip(f"{filename} not produced yet (run the eval first)")
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    assert data["status"] in ("measured", "blocked"), data
    assert "method" in data and data["method"], data
    if data["status"] == "blocked":
        # A language/model that was not run reports "not measured":
        # no invented score, and the reason says why.
        assert data.get("mean_wer") is None, data
        assert data.get("reason"), data
    elif "mean_wer_before" in data:
        # Hinglish round-trip file: before/after sub-rows per phrase.
        assert data["n_measured"] == len(data["per_phrase"]), data
        assert 0.0 <= data["mean_wer_before"] <= 2.0, data
        assert 0.0 <= data["mean_wer_after"] <= 2.0, data
        for row in data["per_phrase"]:
            for mode in ("before", "after"):
                assert row[mode]["status"] in ("measured", "render-failed"), row
                if row[mode]["status"] == "measured":
                    assert row[mode]["wer"] is not None, row
    else:
        assert data["n_measured"] == len(data["per_phrase"]), data
        assert 0.0 <= data["mean_wer"] <= 2.0, data
        assert data["exact"] <= data["n_measured"], data
        for row in data["per_phrase"]:
            assert row["status"] in ("measured", "render-failed"), row
            if row["status"] == "measured":
                assert row["wer"] is not None, row
                assert row["hyp"] != "", row
