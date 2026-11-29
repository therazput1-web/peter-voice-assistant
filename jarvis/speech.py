"""Speech input/output.

Heavy dependencies are imported lazily so that ``--text`` mode and the
test-suite run without a microphone or audio drivers.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


class Speaker:
    """Text-to-speech using the Windows SAPI5 voice (pyttsx3)."""

    def __init__(self, config):
        self._engine = None
        self._config = config

    def _ensure_engine(self):
        if self._engine is not None:
            return self._engine
        import pyttsx3

        try:
            engine = pyttsx3.init("sapi5")
        except Exception:
            engine = pyttsx3.init()
        voices = engine.getProperty("voices")
        if voices:
            engine.setProperty("voice", voices[0].id)
        engine.setProperty("rate", self._config.voice_rate)
        self._engine = engine
        return engine

    def speak(self, text: str) -> None:
        try:
            engine = self._ensure_engine()
            engine.say(text)
            engine.runAndWait()
        except Exception:
            log.exception("Text-to-speech failed; continuing in text mode.")


class Listener:
    """Microphone input using Google speech recognition."""

    def __init__(self, config):
        self._config = config

    def listen(self) -> str:
        import speech_recognition as sr

        recogniser = sr.Recognizer()
        with sr.Microphone() as source:
            print("Listening...")
            recogniser.pause_threshold = 0.8
            recogniser.energy_threshold = 300
            recogniser.adjust_for_ambient_noise(source, duration=0.5)
            audio = recogniser.listen(source, phrase_time_limit=10)
        try:
            text = recogniser.recognize_google(audio, language=self._config.language)
            print(f"You said: {text}")
            return text.lower()
        except sr.UnknownValueError:
            return ""
        except sr.RequestError:
            log.warning("Speech recognition unreachable (no internet?).")
            return ""
        except Exception:
            log.exception("Listening failed.")
            return ""
