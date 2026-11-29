"""Speech input/output.

Heavy dependencies are imported lazily so that ``--text`` mode and the
test-suite run without a microphone or audio drivers.

Barge-in (simplified): true voice barge-in needs full-duplex audio —
listening while speaking — which this setup cannot do. The simplified
version speaks in short sentence chunks and checks a stop flag between
chunks, so a "stop talking" request cuts the speech off at the next
sentence boundary instead of playing the whole reply.
"""

from __future__ import annotations

import logging
import threading

from .features import next_voice_index, split_sentences

log = logging.getLogger(__name__)

# Set by request_stop_speaking(); checked between TTS sentence chunks.
STOP_SPEAKING = threading.Event()


def request_stop_speaking() -> None:
    """Ask the current speech to stop at the next sentence boundary."""
    STOP_SPEAKING.set()


class Speaker:
    """Text-to-speech using the Windows SAPI5 voice (pyttsx3)."""

    def __init__(self, config):
        self._engine = None
        self._config = config
        self._voice_index = 0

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
        """Speak, sentence by sentence, stopping early if asked."""
        try:
            engine = self._ensure_engine()
        except Exception:
            log.exception("Text-to-speech failed; continuing in text mode.")
            return
        STOP_SPEAKING.clear()
        try:
            for chunk in split_sentences(text):
                if STOP_SPEAKING.is_set():
                    break
                engine.say(chunk)
                engine.runAndWait()
        except Exception:
            log.exception("Text-to-speech failed; continuing in text mode.")

    def speak_async(self, text: str) -> threading.Thread:
        """Speak in a background thread (so the caller can keep working)."""
        thread = threading.Thread(target=self.speak, args=(text,), daemon=True)
        thread.start()
        return thread

    def stop_speaking(self) -> None:
        request_stop_speaking()

    def cycle_voice(self) -> str | None:
        """Switch to the next installed Windows voice. Returns its name."""
        try:
            engine = self._ensure_engine()
            voices = engine.getProperty("voices") or []
            if not voices:
                return None
            self._voice_index = next_voice_index(self._voice_index, len(voices))
            voice = voices[self._voice_index]
            engine.setProperty("voice", voice.id)
            return voice.name
        except Exception:
            log.exception("Could not change voice.")
            return None


class Listener:
    """Microphone input using Google speech recognition."""

    def __init__(self, config):
        self._config = config

    def _recognize_configured(self, recogniser, audio) -> str:
        try:
            text = recogniser.recognize_google(audio, language=self._config.language)
            return text.lower()
        except Exception:
            return ""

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

    def listen_chunk(self, seconds: int = 4) -> str:
        """One short listen for the wake-word loop. Returns text or ""."""
        import speech_recognition as sr

        recogniser = sr.Recognizer()
        try:
            with sr.Microphone() as source:
                recogniser.pause_threshold = 0.8
                recogniser.energy_threshold = 300
                audio = recogniser.listen(source, phrase_time_limit=seconds)
            return self._recognize_configured(recogniser, audio)
        except Exception:
            log.exception("Wake-word listen failed.")
            return ""

    def listen_short(self, timeout: int = 8) -> str:
        """Listen briefly for a follow-up; "" when nothing is said in time."""
        import speech_recognition as sr

        recogniser = sr.Recognizer()
        try:
            with sr.Microphone() as source:
                recogniser.pause_threshold = 0.8
                recogniser.energy_threshold = 300
                recogniser.adjust_for_ambient_noise(source, duration=0.5)
                try:
                    audio = recogniser.listen(
                        source, timeout=timeout, phrase_time_limit=timeout
                    )
                except sr.WaitTimeoutError:
                    return ""
            return self._recognize_configured(recogniser, audio)
        except Exception:
            log.exception("Short listen failed.")
            return ""
