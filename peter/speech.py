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
import os
import shutil
import subprocess
import tempfile
import threading

from .features import next_voice_index, split_sentences

log = logging.getLogger(__name__)

# Set by request_stop_speaking(); checked between TTS sentence chunks.
STOP_SPEAKING = threading.Event()


def request_stop_speaking() -> None:
    """Ask the current speech to stop at the next sentence boundary."""
    STOP_SPEAKING.set()


class Speaker:
    """Text-to-speech using the Windows SAPI5 voice (pyttsx3).

    If the primary engine fails, a fallback chain runs instead of going
    silent: ``espeak``/``espeak-ng`` when installed, then gTTS (needs
    internet) played back through the system player. ``last_engine_used``
    records which engine spoke last ("pyttsx3", "piper", "espeak",
    "gtts" or "none") so the caller can say so. No fallback step blocks
    more than ~10 seconds.

    Piper (v3.3.0): when ``config.tts_engine == "piper"`` the natural
    Hindi Piper voice speaks first (needs the one-time voice model
    download, see README); when Piper is missing it says so once and
    the normal chain runs instead.
    """

    def __init__(self, config):
        self._engine = None
        self._config = config
        self._voice_index = 0
        self.last_engine_used = "pyttsx3"
        # Injectables for tests: list of (name, callable(text) -> bool).
        self._fallback_speakers = None
        # Lazily built Piper speaker (None until first use).
        self._piper = None
        self._piper_warned = False

    def _piper_speaker(self):
        """A PiperSpeaker for the reply language, or None when unavailable."""
        if self._piper is None:
            from .piper_tts import PiperSpeaker

            lang = "hi" if str(self._config.language).lower().startswith("hi") else "en"
            self._piper = PiperSpeaker(lang=lang)
        return self._piper if self._piper.available() else None

    def _speak_piper(self, text: str) -> bool:
        """Speak with Piper: synthesise to a temp WAV, then play it."""
        piper = self._piper_speaker()
        if piper is None:
            if not self._piper_warned:
                self._piper_warned = True
                log.warning("Piper voice is not available (no package or model).")
            return False
        path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                path = tmp.name
            if not piper.speak_to_file(text, path):
                return False
            if os.name == "nt":
                import winsound

                winsound.PlaySound(path, winsound.SND_FILENAME)
                return True
            aplay = shutil.which("aplay")
            if aplay:
                result = subprocess.run([aplay, path], capture_output=True, timeout=10)
                return result.returncode == 0
            try:
                import playsound

                playsound.playsound(path)
                return True
            except Exception:
                return False
        except Exception:
            return False
        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def _fallbacks(self):
        """Available fallback speakers, in order. Empty when none exist."""
        if self._fallback_speakers is not None:
            return self._fallback_speakers
        fallbacks = []
        espeak = shutil.which("espeak-ng") or shutil.which("espeak")
        if espeak:
            fallbacks.append(("espeak", lambda text: self._speak_espeak(text, espeak)))
        try:
            import gtts  # noqa: F401

            fallbacks.append(("gtts", self._speak_gtts))
        except ImportError:
            pass
        return fallbacks

    @staticmethod
    def _speak_espeak(text: str, espeak_cmd: str) -> bool:
        try:
            result = subprocess.run(
                [espeak_cmd, text], capture_output=True, timeout=10
            )
            return result.returncode == 0
        except Exception:
            return False

    def _speak_gtts(self, text: str) -> bool:
        """gTTS -> temporary mp3 -> system player. False on any failure."""
        import threading

        done = threading.Event()
        result = {"ok": False}

        def _work():
            try:
                from gtts import gTTS

                lang = "hi" if str(self._config.language).lower().startswith("hi") else "en"
                with tempfile.NamedTemporaryFile(
                    suffix=".mp3", delete=False
                ) as tmp:
                    path = tmp.name
                try:
                    gTTS(text=text, lang=lang).save(path)
                    if os.name == "nt":
                        os.startfile(path)  # noqa: S606 - temp file we made
                    else:
                        try:
                            import playsound

                            playsound.playsound(path)
                        except Exception:
                            return
                    result["ok"] = True
                finally:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            except Exception:
                result["ok"] = False
            finally:
                done.set()

        thread = threading.Thread(target=_work, daemon=True)
        thread.start()
        done.wait(timeout=10)
        return result["ok"]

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
        """Speak, sentence by sentence, stopping early if asked.

        When Piper is the preferred engine it speaks first; otherwise
        the pyttsx3 engine runs, and a fallback chain (espeak, then
        gTTS) runs when the primary engine fails, instead of going
        silent.
        """
        if getattr(self._config, "tts_engine", "auto") == "piper":
            if self._speak_piper(text):
                self.last_engine_used = "piper"
                return
            log.warning("Piper failed; falling back to the normal voice.")
        engine = None
        try:
            engine = self._ensure_engine()
        except Exception:
            log.exception("Primary text-to-speech failed; trying a fallback.")
        if engine is not None:
            STOP_SPEAKING.clear()
            try:
                for chunk in split_sentences(text):
                    if STOP_SPEAKING.is_set():
                        break
                    engine.say(chunk)
                    engine.runAndWait()
                self.last_engine_used = "pyttsx3"
                return
            except Exception:
                log.exception("Primary text-to-speech failed; trying a fallback.")
        for name, speak_fn in self._fallbacks():
            try:
                if speak_fn(text):
                    self.last_engine_used = name
                    log.info("Spoke with fallback TTS engine: %s", name)
                    return
            except Exception:
                log.exception("Fallback TTS engine %s failed.", name)
        self.last_engine_used = "none"
        log.warning("All text-to-speech engines failed; continuing in text mode.")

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

    def _recognition_language(self) -> str:
        """The Google recognition language (Bhojpuri uses the Hindi one)."""
        return getattr(self._config, "recognition_language", "") or self._config.language

    def _recognize_configured(self, recogniser, audio) -> str:
        try:
            text = recogniser.recognize_google(
                audio, language=self._recognition_language()
            )
            return text.lower()
        except Exception:
            return ""

    def record_pcm(self, seconds: int = 2) -> bytes | None:
        """Record raw 16 kHz mono PCM from the microphone.

        Used by the OpenWakeWord hotword detector and by speaker
        verification. Returns None when there is no microphone here.
        """
        try:
            import pyaudio
        except ImportError:
            return None
        audio = pyaudio.PyAudio()
        try:
            stream = audio.open(
                format=pyaudio.paInt16, channels=1, rate=16000,
                input=True, frames_per_buffer=320,
            )
        except Exception:
            audio.terminate()
            return None
        frames: list[bytes] = []
        try:
            for _ in range(int(seconds * 16000 / 320)):
                frames.append(stream.read(320, exception_on_overflow=False))
        except Exception:
            return None
        finally:
            try:
                stream.stop_stream()
                stream.close()
            except Exception:
                pass
            audio.terminate()
        return b"".join(frames)

    def listen(self) -> str:
        """Listen for one command.

        Prefers real VAD listening (records until ~1.5 s of silence after
        speech, max 30 s) when ``pyaudio`` and ``webrtcvad`` are
        available; falls back to the fixed 10-second listen otherwise.
        """
        vad_text = None
        if getattr(self._config, "vad_enabled", True):
            try:
                vad_text = self.listen_vad()
            except Exception:
                log.exception("VAD listening failed; falling back.")
                vad_text = None
        if vad_text is not None:
            return vad_text
        import speech_recognition as sr

        recogniser = sr.Recognizer()
        with sr.Microphone() as source:
            print("Listening...")
            recogniser.pause_threshold = 0.8
            recogniser.energy_threshold = 300
            recogniser.adjust_for_ambient_noise(source, duration=0.5)
            audio = recogniser.listen(source, phrase_time_limit=10)
        try:
            text = recogniser.recognize_google(audio, language=self._recognition_language())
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

    def listen_vad(self, max_seconds: int = 30) -> str | None:
        """Listen with real voice-activity detection.

        Returns the recognised text, "" when nothing was said, or None
        when VAD listening is unavailable here (no ``pyaudio`` or no
        ``webrtcvad``) so the caller can fall back to :meth:`listen`'s
        fixed-length path.
        """
        try:
            import pyaudio
            import speech_recognition as sr
        except ImportError:
            return None
        from .vad import SpeechSegmenter, VoiceActivityDetector, record_until_silence

        detector = VoiceActivityDetector(sample_rate=16000)
        if detector.backend != "webrtcvad":
            log.warning(
                "webrtcvad is not installed — VAD listening uses the RMS "
                "fallback (pip install webrtcvad for real VAD)."
            )
        segmenter = SpeechSegmenter(
            max_seconds=max_seconds, wait_for_speech=5.0, silence_after_speech=1.5
        )
        audio = pyaudio.PyAudio()
        stream = audio.open(
            format=pyaudio.paInt16, channels=1, rate=16000,
            input=True, frames_per_buffer=320,
        )
        try:
            print("Listening... (speak — I stop ~1.5s after you finish)")
            frames, reason = record_until_silence(
                lambda: stream.read(320, exception_on_overflow=False),
                detector,
                segmenter,
            )
        finally:
            try:
                stream.stop_stream()
                stream.close()
            except Exception:
                pass
            audio.terminate()
        log.info("VAD listen stopped: %s (%d frames)", reason, len(frames))
        if not frames or reason == "no-speech":
            return ""
        recogniser = sr.Recognizer()
        audio_data = sr.AudioData(b"".join(frames), 16000, 2)
        try:
            text = recogniser.recognize_google(
                audio_data, language=self._recognition_language()
            )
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

    def listen_offline(self, max_seconds: int = 30) -> str | None:
        """Listen with on-device Vosk recognition (offline mode).

        Returns the recognised text, "" when nothing was said, or None
        when offline recognition is unavailable here (no ``pyaudio``,
        no ``vosk`` or no model) so the caller can fall back to Google.
        """
        try:
            import pyaudio
        except ImportError:
            return None
        from .offline import OfflineRecognizer
        from .vad import SpeechSegmenter, VoiceActivityDetector, record_until_silence

        recognizer = OfflineRecognizer()
        if not recognizer.available():
            return None
        detector = VoiceActivityDetector(sample_rate=16000)
        segmenter = SpeechSegmenter(
            max_seconds=max_seconds, wait_for_speech=5.0, silence_after_speech=1.5
        )
        audio = pyaudio.PyAudio()
        stream = audio.open(
            format=pyaudio.paInt16, channels=1, rate=16000,
            input=True, frames_per_buffer=320,
        )
        try:
            print("Listening offline... (speak — I stop ~1.5s after you finish)")
            frames, reason = record_until_silence(
                lambda: stream.read(320, exception_on_overflow=False),
                detector,
                segmenter,
            )
        finally:
            try:
                stream.stop_stream()
                stream.close()
            except Exception:
                pass
            audio.terminate()
        if not frames or reason == "no-speech":
            return ""
        text = recognizer.recognize_bytes(b"".join(frames))
        if text:
            print(f"You said: {text}")
        return text
