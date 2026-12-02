"""P4.1 item 93 — Indic SR registry completeness (Telugu groundwork).

Marathi, Tamil and Bengali are measured and full (2 Dec 2026,
``docs/multilingual.md`` §6: each has its IndicConformer 600M int8
model downloaded and measured on a 12-phrase everyday-command set,
plus a real Piper TTS voice). Only Telugu is still groundwork: it
names a model file (~659 MB) that is NOT downloaded and NOT
measured here, and its WER is a model-card number. These tests prove
the registry is complete and consistent — every entry has what its
status requires, Telugu is present on the same footing as mr/ta/bn,
and the Telugu script range actually detects Telugu text.
"""

from peter.voice.languages import (
    FULL_STT_LANGUAGES,
    LANGUAGES,
    _SCRIPT_RANGES,
    detect_language,
    detect_script,
    language_status,
    stt_language_for,
    supported_languages,
    validate_registry,
)

GROUNDWORK = ("te",)

#: Measured 2 Dec 2026 (docs/multilingual.md §6): per-language
#: IndicConformer 600M int8 WER / exact / CER on 12 everyday
#: commands, plus the Piper TTS voice that synthesised 12/12.
MEASURED = {
    "mr": {"wer": 0.042, "exact": "11/12", "cer": 0.008,
           "tts_voice": "mr_IN-google-medium"},
    "ta": {"wer": 0.222, "exact": "6/12", "cer": 0.036,
           "tts_voice": "ta_IN-rasa_female-medium"},
    "bn": {"wer": 0.097, "exact": "9/12", "cer": 0.023,
           "tts_voice": "bn_BD-google-medium"},
}


def test_telugu_entry_present_on_same_footing_as_mr_ta_bn() -> None:
    entry = LANGUAGES["te"]
    assert entry["name"] == "Telugu"
    assert entry["script"] == "Telugu"
    assert entry["stt_model"] == (
        "Docglasses-AI/indic-conformer-600m-sherpa-onnx-int8")
    assert entry["stt_model_file"] == "indicconformer-te.int8.onnx"
    assert entry["stt_model_size_mb"] == 659
    # Model-card WER (synthetic medical dialogues), quoted — NOT measured.
    assert entry["stt_model_card_wer"] == 0.115
    assert entry["stt_status"] == "groundwork"
    assert entry["tts"] is None
    assert entry["tts_status"] == "groundwork"


def test_measured_entries_carry_their_measured_numbers() -> None:
    # mr/ta/bn are "full" only because they were measured
    # on-device (2 Dec 2026, docs/multilingual.md §6) — the entry
    # must carry the measurement, and the model-card WER stays
    # alongside as quoted context, not a measurement.
    for code, measured in MEASURED.items():
        entry = LANGUAGES[code]
        assert entry["stt_model_file"] == f"indicconformer-{code}.int8.onnx"
        assert entry["stt_model_size_mb"] == 659
        assert entry["stt_status"] == "full"
        assert entry["stt_measured_wer"] == measured["wer"]
        assert entry["stt_measured_exact"] == measured["exact"]
        assert entry["stt_measured_cer"] == measured["cer"]
        assert entry["tts_status"] == "full"
        assert entry["tts_voice"] == measured["tts_voice"]
        assert entry["tts_measured"] == "12/12 phrases synthesised"


def test_groundwork_entries_share_model_file_pattern() -> None:
    for code in GROUNDWORK:
        entry = LANGUAGES[code]
        assert entry["stt_model_file"] == f"indicconformer-{code}.int8.onnx"
        assert entry["stt_model_size_mb"] == 659
        assert entry["stt_status"] == "groundwork"
        assert entry["stt_model"] == (
            "Docglasses-AI/indic-conformer-600m-sherpa-onnx-int8")


def test_registry_validates_clean() -> None:
    """Every entry has a name/script/status; groundwork entries have a
    model + file + size + a script range; partial entries name a model
    or a borrowed-model note."""
    assert validate_registry() == []


def test_every_groundwork_script_has_unicode_range() -> None:
    range_tags = {name for _, _, name in _SCRIPT_RANGES}
    assert "te" in range_tags  # Telugu 0x0C00-0x0C7F
    assert "ta" in range_tags
    assert "bn" in range_tags
    assert "devanagari" in range_tags


def test_telugu_script_detected_and_routed_to_itself() -> None:
    assert detect_script("తెలుగు భాష") == "te"
    assert detect_language("తెలుగు భాష") == "te"
    # Groundwork maps to itself: the engine reports "model not
    # downloaded" until one is (no silent fallback to Hindi).
    assert stt_language_for("te") == "te"


def test_registry_lists_telugu_but_not_as_full_stt() -> None:
    assert "te" in supported_languages()
    assert "te" not in FULL_STT_LANGUAGES
    assert FULL_STT_LANGUAGES == ("hi", "mr", "ta", "bn")
    assert language_status("te")["stt_status"] == "groundwork"


def test_unknown_language_still_empty() -> None:
    assert language_status("xx") == {}
    assert stt_language_for("xx") == "xx"
