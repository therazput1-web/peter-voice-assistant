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

The recogniser class is deliberately thin so tests can inject a fake
``vosk`` module through ``sys.modules``.
"""

from __future__ import annotations

import json
import logging
import os

log = logging.getLogger(__name__)

# Where the user unzips the one-time model download.
MODEL_DIR_NAMES = (
    "vosk-model-small-hi-0.22",
    "vosk-model-small-en-us-0.15",
    "vosk-model-small-hi-0.22",
)
MODEL_BASE = os.path.join(os.path.expanduser("~"), ".peter")


def find_model(model_dir: str | None = None) -> str | None:
    """Path of a usable Vosk model directory, or None.

    Checks the explicit path first, then the usual ``~/.peter`` names.
    A model directory must contain the Vosk files (``conf`` / ``am``).
    """
    candidates = []
    if model_dir:
        candidates.append(model_dir)
    candidates.extend(os.path.join(MODEL_BASE, name) for name in MODEL_DIR_NAMES)
    for path in candidates:
        if os.path.isdir(path) and (
            os.path.exists(os.path.join(path, "conf"))
            or os.path.exists(os.path.join(path, "am"))
            or os.path.exists(os.path.join(path, "model.conf"))
        ):
            return path
    return None


class OfflineRecognizer:
    """Speech-to-text with Vosk. ``available()`` is False until a model loads."""

    def __init__(self, model_dir: str | None = None, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self.model_dir = find_model(model_dir)
        self._recognizer = None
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
