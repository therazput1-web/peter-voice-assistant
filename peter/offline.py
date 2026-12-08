"""Offline speech recognition with Vosk (on-device, free, no key).

Google speech recognition needs the internet. When the user turns
offline mode on (``--offline`` or "offline mode on"), Peter recognises
speech locally with a small Vosk model that is downloaded once:

    Laptop:  pip install vosk
             # then download a small model, e.g.
             # https://alphacephei.com/vosk/models/vosk-model-small-hi-0.22.zip
             # and unzip it to ~/.peter/vosk-model-small-hi-0.22
    Phone:   pip install vosk   (in Termux)
             # same model, unzipped to ~/.peter/vosk-model-small-hi-0.22

The model is ~40 MB and is never in the repo. If Vosk or the model is
missing, :func:`find_model` returns None and the caller falls back to
Google recognition and says so plainly — offline mode is never faked.

The full Hindi model (``vosk-model-hi-0.22``, 2.8 GB extracted) is
NOT the default and is NOT shipped: measured 8 Dec 2026 it cuts
Hindi WER 0.067 -> 0.017 (14/15 exact) but costs 46-49 s load time
and ~3.5 GB peak RAM, versus 0.8-1.1 s and 178 MB for the small
model — unusable on the 6 GB phone, and a 46 s start-up penalty
even on a laptop. It is available as a laptop-only opt-in:
``PETER_VOSK_MODEL=full`` makes :func:`find_model` prefer the full
model when it is installed (``PETER_VOSK_MODEL=small`` or unset
keeps the small model first). See docs/multilingual.md §11.1.

The recogniser class is deliberately thin so tests can inject a fake
``vosk`` module through ``sys.modules``.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

log = logging.getLogger(__name__)

# Where the user unzips the one-time model download.
MODEL_DIR_NAMES = (
    "vosk-model-small-hi-0.22",
    "vosk-model-small-en-us-0.15",
)
MODEL_BASE = os.path.join(os.path.expanduser("~"), ".peter")

#: Vosk model directory names per language, as published by Vosk
#: (alphacephei.com/vosk/models, checked 2 Dec 2026). Only the
#: languages Vosk actually ships are listed: Vosk publishes NO
#: model — small or full — for Marathi, Tamil or Bengali (the
#: models page contains no mr/ta/bn entry at all), so those
#: languages are measured with Sherpa IndicConformer instead
#: (evals/voice/measure_stt_indic.py). "bho" has no own model and
#: resolves to the Hindi one, the documented fallback.
VOSK_MODEL_DIRS = {
    "hi": ("vosk-model-small-hi-0.22", "vosk-model-hi-0.22"),
    "en": ("vosk-model-small-en-us-0.15",),
    "gu": ("vosk-model-small-gu-0.42", "vosk-model-gu-0.42"),
    "te": ("vosk-model-small-te-0.42",),
}
#: Languages with no Vosk model of their own (checked 2 Dec 2026).
#: "bho" is still recognised — through the Hindi model, the
#: documented fallback — while mr/ta/bn have no Vosk path at all.
VOSK_NO_OWN_MODEL_LANGS = ("mr", "ta", "bn", "bho")

#: Env var selecting which installed Vosk model :func:`find_model`
#: prefers for a language: ``"full"`` prefers the full model
#: (``vosk-model-hi-0.22`` for Hindi), ``"small"`` or unset prefers
#: the small model. The full model is a laptop-only opt-in — it is
#: 2.8 GB extracted, takes 46-49 s to load and peaks at ~3.5 GB RAM
#: (measured 8 Dec 2026), so it must never become the default and
#: must never be selected on the phone. Any other value is ignored
#: (small model stays first).
VOSK_MODEL_ENV = "PETER_VOSK_MODEL"


def _model_names_for_lang(lang: str) -> tuple[str, ...]:
    """Model directory names for ``lang``, in preference order.

    Default order is small first. ``PETER_VOSK_MODEL=full`` reverses
    the order (full first) for languages that ship a full model.
    """
    names = VOSK_MODEL_DIRS.get(
        "hi" if lang == "bho" else lang, ())
    if os.environ.get(VOSK_MODEL_ENV, "").strip().lower() == "full":
        return tuple(reversed(names))
    return names


def find_model(model_dir: str | None = None,
               lang: str | None = None) -> str | None:
    """Path of a usable Vosk model directory, or None.

    Checks the explicit path first, then the usual ``~/.peter``
    names — for ``lang`` when given (``"bho"`` resolves to the
    Hindi model), else the historic hi/en names. A model directory
    must contain the Vosk files (``conf`` / ``am``).
    """
    candidates = []
    if model_dir:
        candidates.append(model_dir)
    if lang:
        lang = lang.lower().split("-")[0]
        names = _model_names_for_lang(lang)
        candidates.extend(os.path.join(MODEL_BASE, name) for name in names)
    else:
        candidates.extend(
            os.path.join(MODEL_BASE, name) for name in MODEL_DIR_NAMES)
    for path in candidates:
        if os.path.isdir(path) and (
            os.path.exists(os.path.join(path, "conf"))
            or os.path.exists(os.path.join(path, "am"))
            or os.path.exists(os.path.join(path, "model.conf"))
        ):
            return path
    return None


def vosk_model_available(lang: str) -> bool:
    """True when a Vosk model is installed for ``lang`` (bho -> hi)."""
    return find_model(lang=lang) is not None


class OfflineRecognizer:
    """Speech-to-text with Vosk. ``available()`` is False until a model loads."""

    def __init__(self, model_dir: str | None = None, sample_rate: int = 16000,
                 lang: str | None = None):
        self.sample_rate = sample_rate
        self.lang = lang
        self.model_dir = find_model(model_dir, lang=lang)
        self._recognizer: Any = None
        self._error: str | None = None
        if self.model_dir is None:
            self._error = "no-model"
            return
        try:
            import vosk

            model = vosk.Model(self.model_dir)
            self._recognizer = vosk.KaldiRecognizer(model, sample_rate)
        except ImportError:
            self._error = "no-vosk"
            log.warning("vosk is not installed — offline recognition unavailable.")
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad (verified by probe): vosk.Model() raises bare Exception for an unreadable model dir, so no typed tuple covers it
            self._error = f"model-error: {exc}"
            log.warning("Could not load the Vosk model: %s", exc)

    def available(self) -> bool:
        """True when a model loaded and recognition can run."""
        return self._recognizer is not None

    @property
    def error(self) -> str | None:
        """Why recognition is unavailable ("no-model" / "no-vosk" / ...)."""
        return self._error

    def recognize_wav(self, wav_path: str) -> str:
        """Recognise a WAV file (16-bit mono). Returns lowercase text or ""."""
        if not self.available():
            return ""
        import wave

        try:
            with wave.open(wav_path, "rb") as wav:
                if wav.getframerate() != self.sample_rate:
                    log.warning(
                        "Vosk model expects %d Hz audio, file is %d Hz.",
                        self.sample_rate,
                        wav.getframerate(),
                    )
                while True:
                    data = wav.readframes(4000)
                    if not data:
                        break
                    self._recognizer.AcceptWaveform(data)
            result = json.loads(self._recognizer.FinalResult() or "{}")
            return str(result.get("text", "")).strip().lower()
        except (RuntimeError, OSError, ValueError, AttributeError, TypeError):
            log.exception("Offline recognition failed.")
            return ""

    def recognize_bytes(self, pcm_bytes: bytes) -> str:
        """Recognise raw 16-bit mono PCM bytes. Returns lowercase text or ""."""
        if not self.available() or not pcm_bytes:
            return ""
        try:
            self._recognizer.AcceptWaveform(pcm_bytes)
            result = json.loads(self._recognizer.FinalResult() or "{}")
            return str(result.get("text", "")).strip().lower()
        except (RuntimeError, OSError, ValueError, AttributeError, TypeError):
            log.exception("Offline recognition failed.")
            return ""
