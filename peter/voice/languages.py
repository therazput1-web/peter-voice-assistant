"""Multilingual voice registry (PETER 4.0, Phase 4, V3.2/V3.6).

Which languages Peter can actually listen and speak in — and, just
as importantly, which ones are groundwork only. A language is
``"full"`` only when its STT model has been downloaded *and* measured
here and its TTS path is real; anything else says so in its status
instead of being listed as supported.

Status levels: ``"full"`` (measured on-device), ``"partial"``
(works through another language's model — approximate, labelled),
``"groundwork"`` (model named, not downloaded or measured).

* Hindi (``hi``): full. IndicConformer Hindi int8 (198 MB), WER 0.00
  on the 5-phrase clean set, RTF 0.066 (VM) — see
  ``docs/voice/stt-evaluation.md`` and ``docs/voice/phase4-eval.md``.
  Piper Hindi voice for TTS.
* English (``en``): full. Google recognition in the existing
  :class:`peter.speech.Listener` path + Piper English voice; the
  sherpa NeMo fast-conformer English CTC model (~170 MB) is the
  on-device option, named but not measured here.
* Bhojpuri (``bho``): partial. No Bhojpuri STT model is claimed:
  Bhojpuri speech is recognised by the Hindi acoustic model (same
  Devanagari script, closely related phonetics) — usable for short
  commands, unmeasured, and the reply TTS is the honest Hindi-voice
  fallback (see :mod:`peter.voice.bhojpuri`). Never presented as a
  native Bhojpuri path.
* Marathi / Tamil / Bengali (``mr``/``ta``/``bn``): full — measured
  2 Dec 2026, see ``docs/multilingual.md`` §6. Each uses its own
  Sherpa IndicConformer 600M int8 model (``indicconformer-{mr,ta,
  bn}.int8.onnx``, ~659 MB, downloaded to
  ``~/.peter/models/indicconformer-{mr,ta,bn}-int8/``) on the same
  12-phrase everyday-command set: mr WER 0.042 (exact 11/12, CER
  0.008, RTF 2.39), ta WER 0.222 (exact 6/12, CER 0.036, RTF 2.40),
  bn WER 0.097 (exact 9/12, CER 0.023, RTF 2.47). "Full" means
  measured on-device, not good: Tamil's WER is honestly poor
  (mostly word-boundary merges). TTS is a real Piper voice per
  language (mr ``mr_IN-google-medium``, ta
  ``ta_IN-rasa_female-medium`` — community voice, Piper ships no
  official Tamil voice — bn ``bn_BD-google-medium``), each
  synthesising 12/12 phrases. The model-card WERs (mr 11.5%, bn
  16.6%, ta 18.1% on synthetic medical dialogues) are kept in the
  entries as quoted context, not measurements.
* Telugu (``te``): groundwork. Its IndicConformer 600M int8 file
  exists (``indicconformer-te.int8.onnx``, ~659 MB, same Hugging
  Face repo) but it is NOT downloaded or measured here; the model
  card's own WER is 11.5% — *a model-card number, not measured
  here*. Enabling it means downloading ~659 MB and running the
  Phase 4 eval on it first. No TTS voice is claimed for it.
"""

from __future__ import annotations

#: Language code -> registry entry. ``stt_model`` names the on-device
#: model (or None when there is none); ``stt_status`` is one of
#: "full" / "partial" / "groundwork" (see the module docstring).
LANGUAGES: dict[str, dict] = {
    "hi": {
        "name": "Hindi",
        "script": "Devanagari",
        "stt_model": "ngiftsun/indicconformer-hi-int8-sherpa",
        "stt_model_file": "model.int8-matmul.onnx",
        "stt_model_size_mb": 198,
        "stt_status": "full",
        "tts": "piper-hi",
        "tts_status": "full",
    },
    "en": {
        "name": "English",
        "script": "Latin",
        "stt_model": "sherpa-onnx-nemo-fast-conformer-ctc",
        "stt_model_file": "model.onnx",
        "stt_model_size_mb": 170,
        "stt_status": "partial",
        "tts": "piper-en",
        "tts_status": "full",
    },
    "bho": {
        "name": "Bhojpuri",
        "script": "Devanagari",
        "stt_model": None,
        "stt_model_note": "recognised by the Hindi acoustic model; "
        "no Bhojpuri STT model claimed",
        "stt_status": "partial",
        "tts": "hindi-voice-fallback (labelled)",
        "tts_status": "partial",
    },
    "mr": {
        "name": "Marathi",
        "script": "Devanagari",
        "stt_model": "Docglasses-AI/indic-conformer-600m-sherpa-onnx-int8",
        "stt_model_file": "indicconformer-mr.int8.onnx",
        "stt_model_size_mb": 659,
        "stt_model_card_wer": 0.115,
        # Measured 2 Dec 2026 (docs/multilingual.md §6, 12 everyday
        # commands): WER 0.042, exact 11/12, CER 0.008, RTF 2.39.
        "stt_measured_wer": 0.042,
        "stt_measured_exact": "11/12",
        "stt_measured_cer": 0.008,
        "stt_measured_rtf": 2.39,
        "stt_status": "full",
        "tts": "piper-mr",
        "tts_voice": "mr_IN-google-medium",
        "tts_measured": "12/12 phrases synthesised",
        "tts_status": "full",
    },
    "ta": {
        "name": "Tamil",
        "script": "Tamil",
        "stt_model": "Docglasses-AI/indic-conformer-600m-sherpa-onnx-int8",
        "stt_model_file": "indicconformer-ta.int8.onnx",
        "stt_model_size_mb": 659,
        "stt_model_card_wer": 0.181,
        # Measured 2 Dec 2026 (docs/multilingual.md §6, 12 everyday
        # commands): WER 0.222, exact 6/12, CER 0.036, RTF 2.40.
        # "Full" is measured, not good — mostly word-boundary merges.
        "stt_measured_wer": 0.222,
        "stt_measured_exact": "6/12",
        "stt_measured_cer": 0.036,
        "stt_measured_rtf": 2.40,
        "stt_status": "full",
        "tts": "piper-ta",
        "tts_voice": "ta_IN-rasa_female-medium",
        "tts_voice_note": "community voice (tinisoft, CC-BY-4.0); "
        "Piper ships no official Tamil voice",
        "tts_measured": "12/12 phrases synthesised",
        "tts_status": "full",
    },
    "bn": {
        "name": "Bengali",
        "script": "Bengali",
        "stt_model": "Docglasses-AI/indic-conformer-600m-sherpa-onnx-int8",
        "stt_model_file": "indicconformer-bn.int8.onnx",
        "stt_model_size_mb": 659,
        "stt_model_card_wer": 0.166,
        # Measured 2 Dec 2026 (docs/multilingual.md §6, 12 everyday
        # commands): WER 0.097, exact 9/12, CER 0.023, RTF 2.47.
        "stt_measured_wer": 0.097,
        "stt_measured_exact": "9/12",
        "stt_measured_cer": 0.023,
        "stt_measured_rtf": 2.47,
        "stt_status": "full",
        "tts": "piper-bn",
        "tts_voice": "bn_BD-google-medium",
        "tts_measured": "12/12 phrases synthesised",
        "tts_status": "full",
    },
    "te": {
        "name": "Telugu",
        "script": "Telugu",
        "stt_model": "Docglasses-AI/indic-conformer-600m-sherpa-onnx-int8",
        "stt_model_file": "indicconformer-te.int8.onnx",
        "stt_model_size_mb": 659,
        "stt_model_card_wer": 0.115,
        "stt_status": "groundwork",
        "tts": None,
        "tts_status": "groundwork",
    },
}

#: Languages whose STT path is measured and shippable.
FULL_STT_LANGUAGES = tuple(
    code for code, info in LANGUAGES.items() if info["stt_status"] == "full"
)

#: Words that mark Bhojpuri rather than Hindi (Devanagari script is
#: shared, so the script alone cannot tell them apart). A sentence
#: containing one of these is Bhojpuri, not Hindi.
BHOJPURI_MARKERS = (
    "रउरा", "बा", "बानी", "कइसे", "हमार", "तोहर", "कहाँ", "कहवाँ",
    "खातिर", "करे", "जाई", "आईल", "गइल", "का हो",
)

#: Unicode ranges used for script detection: (low, high, language).
_SCRIPT_RANGES = (
    (0x0900, 0x097F, "devanagari"),
    (0x0980, 0x09FF, "bn"),
    (0x0B80, 0x0BFF, "ta"),
    (0x0C00, 0x0C7F, "te"),
    (0x0A00, 0x0A7F, "pa"),
    (0x0D00, 0x0D7F, "ml"),
    (0x0C80, 0x0CFF, "kn"),
    (0x0B00, 0x0B7F, "or"),
    (0x0A80, 0x0AFF, "gu"),
)


def detect_script(text: str) -> str:
    """Dominant script of ``text``: "devanagari" / "bn" / "ta" / "latin" / ..."""
    counts: dict[str, int] = {}
    for char in text or "":
        code = ord(char)
        for low, high, name in _SCRIPT_RANGES:
            if low <= code <= high:
                counts[name] = counts.get(name, 0) + 1
                break
        else:
            if char.isalpha():
                counts["latin"] = counts.get("latin", 0) + 1
    if not counts:
        return "latin"
    return max(counts, key=lambda name: counts[name])


def detect_language(text: str) -> str:
    """Best-guess language code for recognised text.

    Script first (Tamil/Bengali/Telugu are unambiguous), then Bhojpuri
    marker words inside Devanagari, then Hindi as the Devanagari
    default, Latin as English. This is a *guess* for routing replies
    and STT models — it never claims certainty, and the caller falls
    back to the configured language when it returns "hi" for text
    that might be Bhojpuri without markers.
    """
    text = text or ""
    script = detect_script(text)
    if script in ("bn", "ta", "te"):
        return script
    if script == "devanagari":
        if any(marker in text for marker in BHOJPURI_MARKERS):
            return "bho"
        return "hi"
    if script == "latin":
        # Roman-script Bhojpuri/Hinglish is common ("kaise ho", "raur
        # ka haal ba"). Marker words in Roman script catch Bhojpuri.
        lowered = text.lower()
        roman_markers = ("raur", "tohar", "hamar", "ba ", "bani",
                         "kaise ba", "kaha ba", "kawan")
        if any(marker in lowered for marker in roman_markers):
            return "bho"
        return "en"
    return "hi"


def stt_language_for(lang: str) -> str:
    """The STT model language to use for ``lang``.

    Bhojpuri has no own model, so it uses Hindi (documented as
    approximate in the registry). Groundwork languages map to
    themselves — the engine reports "model not downloaded" for them
    until one is.
    """
    return {"bho": "hi"}.get(lang, lang)


def language_status(lang: str) -> dict:
    """Registry entry for ``lang`` ({} when unknown)."""
    return dict(LANGUAGES.get(lang, {}))


def supported_languages() -> list[str]:
    """All language codes in the registry, in registry order."""
    return list(LANGUAGES)


#: Script name (as stored in a registry entry, lowercased) -> the
#: script tag :func:`detect_script` reports for it. Latin has no
#: Unicode range entry (it is the ``isalpha`` fallback), so English
#: is exempt from the range check in :func:`validate_registry`.
_SCRIPT_NAME_TO_TAG = {
    "devanagari": "devanagari",
    "bengali": "bn",
    "tamil": "ta",
    "telugu": "te",
}


def validate_registry() -> list[str]:
    """Problems in :data:`LANGUAGES`, or [] when it is complete.

    Every entry needs a name, a script and a status. A
    ``"groundwork"`` entry additionally needs a named STT model
    file with a size (the model is named, not downloaded) and a
    script range in :data:`_SCRIPT_RANGES` so :func:`detect_script`
    can actually see its script. A ``"partial"`` entry needs either
    a model or an explicit note saying whose model it borrows
    (Bhojpuri borrows Hindi's). Model-card WERs are *not* checked
    here — they are quoted numbers, never measured ones.
    """
    problems: list[str] = []
    range_tags = {name for _, _, name in _SCRIPT_RANGES}
    for code, info in LANGUAGES.items():
        for field in ("name", "script", "stt_status"):
            if not info.get(field):
                problems.append(f"{code}: missing {field}")
        status = info.get("stt_status")
        if status == "groundwork":
            for field in ("stt_model", "stt_model_file",
                          "stt_model_size_mb"):
                if not info.get(field):
                    problems.append(f"{code}: groundwork entry missing "
                                    f"{field}")
            tag = _SCRIPT_NAME_TO_TAG.get(
                str(info.get("script", "")).lower())
            if tag is None or tag not in range_tags:
                problems.append(f"{code}: script "
                                f"{info.get('script')!r} has no Unicode "
                                f"range in _SCRIPT_RANGES")
        elif status == "partial":
            if not info.get("stt_model") and not info.get("stt_model_note"):
                problems.append(f"{code}: partial entry names neither a "
                                f"model nor a borrowed-model note")
        elif status not in ("full",):
            problems.append(f"{code}: unknown stt_status {status!r}")
    return problems
