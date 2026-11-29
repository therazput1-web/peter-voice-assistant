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
of pretending Piper spoke.
"""

from __future__ import annotations

import logging
import os
import wave

log = logging.getLogger(__name__)

VOICE_DIR = os.path.join(os.path.expanduser("~"), ".peter", "piper")
VOICE_NAMES = {
    "hi": ("hi_IN-pratham-medium.onnx",),
    "en": ("en_US-lessac-medium.onnx", "en_GB-alan-medium.onnx"),
}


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
    """Speak with Piper. ``available()`` is False without package+model."""

    def __init__(self, lang: str = "hi", voice_path: str | None = None,
                 project_root: str | None = None):
        self.lang = lang
        self.voice_path = find_voice_model(lang, voice_path, project_root)
        self._voice = None
        if self.voice_path is None:
            return
        try:
            from piper import PiperVoice

            self._voice = PiperVoice.load(self.voice_path)
        except Exception as exc:  # noqa: BLE001 - missing package or bad model
            log.warning("Could not load the Piper voice (%s).", exc)
            self._voice = None

    def available(self) -> bool:
        """True when Piper and a voice model are both ready."""
        return self._voice is not None

    def synthesize_wav(self, text: str) -> bytes | None:
        """Synthesise ``text`` to 16-bit mono WAV bytes. None on failure.

        piper-tts's ``synthesize`` returns an iterable of audio chunks
        (it does not take a WAV file argument), so the chunks are
        written out here.
        """
        if self._voice is None or not (text or "").strip():
            return None
        try:
            import io

            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(self._voice.config.sample_rate)
                for chunk in self._voice.synthesize(text):
                    wav.writeframes(chunk.audio_int16_bytes)
            return buffer.getvalue()
        except Exception:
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
