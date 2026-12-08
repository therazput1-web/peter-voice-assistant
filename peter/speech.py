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
import time

from .features import next_voice_index, split_sentences

log = logging.getLogger(__name__)

# Set by request_stop_speaking(); checked between TTS sentence chunks.
STOP_SPEAKING = threading.Event()


def request_stop_speaking() -> None:
    """Ask the current speech to stop at the next sentence boundary."""
    STOP_SPEAKING.set()


# ---------------------------------------------------------------------------
# Microphone failure recovery (PETER 4.1, item 107).
#
# Until now a dead microphone only degraded gracefully: ``Listener``
# returned None / "" and VAD listening fell back to a fixed 10 s
# listen. There was no retry, no device reselection, no user prompt
# and no test for any of it. This section adds dedicated recovery,
# driven through an injectable :class:`MicSource` so tests can
# simulate a device disappearing mid-listen, an open that fails
# twice then succeeds, and every device failing at once — none of
# which has ever been exercised on a real microphone in this VM
# (there is none here), and this module does not claim otherwise.
# ---------------------------------------------------------------------------

class MicOpenError(Exception):
    """Opening a microphone input failed (all devices / retries spent)."""


class MicReadError(Exception):
    """Reading from an open microphone stream failed irrecoverably."""


class MicFailureReport:
    """What mic recovery tried, and what happened. For traces/tests."""

    def __init__(self):
        self.attempts = 0
        self.devices_tried: list[dict] = []
        self.mid_listen_failures = 0
        self.recovered = False
        self.device_index = None
        self.device_name: str | None = None
        self.prompt: str | None = None

    def to_dict(self) -> dict:
        return {
            "attempts": self.attempts,
            "devices_tried": self.devices_tried,
            "mid_listen_failures": self.mid_listen_failures,
            "recovered": self.recovered,
            "device_index": self.device_index,
            "device_name": self.device_name,
            "prompt": self.prompt,
        }


def mic_failure_prompt(report: MicFailureReport) -> str:
    """User-facing explanation of a mic failure and the fallback."""
    tried = ", ".join(
        d.get("name") or f"device {d.get('index')}"
        for d in report.devices_tried
    ) or "no input device"
    return (
        "Microphone problem: I could not open any microphone "
        f"(tried: {tried}; {report.attempts} attempts). "
        "Falling back to text input — please type your command instead."
    )


class MicRecoveryConfig:
    """Retry policy for opening a microphone input."""

    def __init__(self, attempts_per_device: int = 3,
                 backoff_base_s: float = 0.5, backoff_max_s: float = 4.0,
                 try_all_devices: bool = True):
        self.attempts_per_device = attempts_per_device
        self.backoff_base_s = backoff_base_s
        self.backoff_max_s = backoff_max_s
        self.try_all_devices = try_all_devices


class MicSource:
    """Injectable microphone source (real or fake).

    ``list_input_devices`` returns ``[{"index": int, "name": str}]``
    in preference order; ``open_input(index)`` returns a stream with
    ``read(n_frames) -> bytes`` and ``close()``. ``index`` may be
    None for "the default input". Tests inject fakes; production uses
    :class:`PyAudioMicSource`.
    """

    def list_input_devices(self) -> list[dict]:
        raise NotImplementedError

    def open_input(self, device_index):
        raise NotImplementedError


class _PyAudioMicStream:
    """A pyaudio input stream plus its PyAudio instance (for cleanup)."""

    def __init__(self, stream, audio, frames_per_buffer: int = 320):
        self._stream = stream
        self._audio = audio
        self.frames_per_buffer = frames_per_buffer

    def read(self, n_frames: int) -> bytes:
        return self._stream.read(n_frames, exception_on_overflow=False)

    def close(self) -> None:
        try:
            self._stream.stop_stream()
        except (OSError, RuntimeError, AttributeError):
            pass
        try:
            self._stream.close()
        except (OSError, RuntimeError, AttributeError):
            pass
        try:
            self._audio.terminate()
        except (OSError, RuntimeError, AttributeError):
            pass


class PyAudioMicSource(MicSource):
    """The real microphone source, via pyaudio (lazy import)."""

    def __init__(self, rate: int = 16000, channels: int = 1,
                 frames_per_buffer: int = 320):
        self.rate = rate
        self.channels = channels
        self.frames_per_buffer = frames_per_buffer

    def list_input_devices(self) -> list[dict]:
        import pyaudio

        audio = pyaudio.PyAudio()
        try:
            devices = []
            for i in range(audio.get_device_count()):
                info = audio.get_device_info_by_index(i)
                if info.get("maxInputChannels", 0) > 0:
                    devices.append({
                        "index": i,
                        "name": str(info.get("name") or f"device {i}"),
                    })
            return devices
        finally:
            audio.terminate()

    def open_input(self, device_index):
        import pyaudio

        audio = pyaudio.PyAudio()
        try:
            stream = audio.open(
                format=pyaudio.paInt16, channels=self.channels,
                rate=self.rate, input=True,
                input_device_index=device_index,
                frames_per_buffer=self.frames_per_buffer,
            )
        except (OSError, ValueError, RuntimeError, TypeError):
            audio.terminate()
            raise
        return _PyAudioMicStream(stream, audio, self.frames_per_buffer)


def open_mic_with_recovery(source: MicSource,
                           config: MicRecoveryConfig | None = None,
                           sleep=time.sleep, prompt_fn=None,
                           devices: list[dict] | None = None):
    """Open a mic input: retry with backoff, then the next device.

    Tries each device in order, ``attempts_per_device`` times with
    exponential backoff (``backoff_base_s``, doubling, capped at
    ``backoff_max_s``). Returns ``(stream, device_index, report)``;
    on total failure the stream is None, the report carries every
    error, and the user-facing prompt is delivered once via
    ``prompt_fn`` (default: printed + logged). ``devices`` overrides
    the source's device list (used for mid-listen reselection, where
    only the devices *after* the failed one are candidates).
    """
    config = config or MicRecoveryConfig()
    report = MicFailureReport()
    if devices is None:
        try:
            devices = source.list_input_devices()
        except (OSError, RuntimeError, AttributeError, ValueError) as exc:
            log.warning("Could not list microphones: %s", exc)
            devices = []
    if not devices:
        devices = [{"index": None, "name": "default input"}]
    for dev in devices:
        errors: list[str] = []
        for attempt in range(1, config.attempts_per_device + 1):
            report.attempts += 1
            try:
                stream = source.open_input(dev.get("index"))
                report.recovered = True
                report.device_index = dev.get("index")
                report.device_name = dev.get("name")
                report.devices_tried.append({
                    "index": dev.get("index"), "name": dev.get("name"),
                    "errors": errors,
                })
                return stream, dev.get("index"), report
            except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: MicSource is an injected interface; ANY open failure counts as a failed attempt and moves to the next device
                errors.append(str(exc) or exc.__class__.__name__)
                if attempt < config.attempts_per_device:
                    delay = min(
                        config.backoff_base_s * (2 ** (attempt - 1)),
                        config.backoff_max_s,
                    )
                    sleep(delay)
        report.devices_tried.append({
            "index": dev.get("index"), "name": dev.get("name"),
            "errors": errors,
        })
        if not config.try_all_devices:
            break
    report.prompt = mic_failure_prompt(report)
    if prompt_fn is not None:
        prompt_fn(report.prompt)
    else:
        print(report.prompt)
        log.warning("Microphone unavailable: %s", report.prompt)
    return None, None, report


class ResilientMic:
    """A microphone input that survives open/read failures.

    ``open()`` uses :func:`open_mic_with_recovery` (retry + device
    reselection). ``read(n_frames)`` returns PCM bytes; when a read
    fails it closes the broken stream and reopens on the next
    available device, returning the next frames from there. It
    returns None only when no device can be (re)opened — the caller
    then falls back to text, and the prompt has already been
    delivered. ``report`` accumulates every attempt and failure.
    """

    def __init__(self, source: MicSource | None = None,
                 config: MicRecoveryConfig | None = None,
                 sleep=time.sleep, prompt_fn=None):
        self.source = source or PyAudioMicSource()
        self.config = config or MicRecoveryConfig()
        self._sleep = sleep
        self._prompt_fn = prompt_fn
        self.stream = None
        self.device_index = None
        self.report = MicFailureReport()
        self._devices: list[dict] = []
        self._device_pos = 0

    def _deliver_prompt(self) -> None:
        if self.report.prompt is None:
            self.report.prompt = mic_failure_prompt(self.report)
        if self._prompt_fn is not None:
            self._prompt_fn(self.report.prompt)
        else:
            print(self.report.prompt)
            log.warning("Microphone unavailable: %s", self.report.prompt)

    def open(self) -> bool:
        """Open the mic (retry + reselection). True when a stream is live."""
        try:
            self._devices = self.source.list_input_devices() or []
        except (OSError, RuntimeError, AttributeError, ValueError):
            self._devices = []
        stream, index, report = open_mic_with_recovery(
            self.source, self.config, sleep=self._sleep,
            prompt_fn=self._prompt_fn, devices=self._devices or None)
        self.stream = stream
        self.device_index = index
        self.report = report
        if index is not None:
            for pos, dev in enumerate(self._devices):
                if dev.get("index") == index:
                    self._device_pos = pos
                    break
        return stream is not None

    def read(self, n_frames: int) -> bytes | None:
        """Read ``n_frames`` of PCM, recovering from read failures.

        Returns bytes, or None when the mic is gone for good (the
        failure prompt has been delivered by then).
        """
        if self.stream is None:
            return None
        try:
            return self.stream.read(n_frames)
        except (OSError, RuntimeError, ValueError, AttributeError) as exc:
            log.warning("Microphone read failed (%s); reselecting device.",
                        exc)
            self.report.mid_listen_failures += 1
            try:
                self.stream.close()
            except (OSError, RuntimeError, AttributeError):
                pass
            self.stream = None
            remaining = self._devices[self._device_pos + 1:]
            if remaining:
                stream, index, retry = open_mic_with_recovery(
                    self.source, self.config, sleep=self._sleep,
                    prompt_fn=lambda _p: None, devices=remaining)
                self.report.attempts += retry.attempts
                self.report.devices_tried.extend(retry.devices_tried)
                if stream is not None:
                    self.stream = stream
                    self.device_index = index
                    for pos, dev in enumerate(self._devices):
                        if dev.get("index") == index:
                            self._device_pos = pos
                            break
                    self.report.recovered = True
                    self.report.device_name = retry.device_name
                    try:
                        return self.stream.read(n_frames)
                    except (OSError, RuntimeError, ValueError, AttributeError):
                        self.report.mid_listen_failures += 1
                        return None
            self._deliver_prompt()
            return None

    def close(self) -> None:
        """Close the current stream, if any."""
        if self.stream is not None:
            try:
                self.stream.close()
            except (OSError, RuntimeError, AttributeError):
                pass
            self.stream = None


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
        # Voice actually used by the last Piper speak: "piper-hi",
        # "piper-hi-fallback-for-bho" (Bhojpuri has no own voice),
        # "piper-en". None until Piper has spoken once.
        self.last_tts_voice_label: str | None = None
        self._piper_voice_lang: str | None = None
        self._piper_config_lang: str | None = None

    def _piper_speaker(self):
        """A PiperSpeaker for the reply language, or None when unavailable.

        The speaker honours ``config.speech_rate`` (P4 item 106 — the
        Piper speaking-speed multiplier, 1.0 = normal).

        Bhojpuri has no Piper voice (verified 2 Dec 2026 — see
        docs/multilingual.md), so a Bhojpuri reply is spoken with
        the Hindi voice as a LABELLED fallback (``peter/voice/
        bhojpuri.py``): it used to fall through to the English
        voice here, which reads Bhojpuri text as English — the
        worst of the three options. ``last_tts_voice_label`` records
        which voice actually spoke ("piper-hi",
        "piper-hi-fallback-for-bho", "piper-en", ...).
        """
        if self._piper is None:
            from .piper_tts import PiperSpeaker

            lang = str(self._config.language).lower()
            if lang.startswith("hi"):
                voice_lang = "hi"
            elif lang.startswith("bho"):
                voice_lang = "hi"  # labelled Hindi-voice fallback
            else:
                voice_lang = "en"
            rate = float(getattr(self._config, "speech_rate", 1.0) or 1.0)
            self._piper = PiperSpeaker(lang=voice_lang, speech_rate=rate)
            self._piper_voice_lang = voice_lang
            self._piper_config_lang = lang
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
            if (self._piper_config_lang or "").startswith("bho"):
                self.last_tts_voice_label = "piper-hi-fallback-for-bho"
            else:
                self.last_tts_voice_label = (
                    f"piper-{self._piper_voice_lang or piper.lang}")
            if os.name == "nt":
                import winsound

                winsound.PlaySound(path, winsound.SND_FILENAME)  # type: ignore[attr-defined]  # Windows-only API; invisible to mypy on Linux
                return True
            aplay = shutil.which("aplay")
            if aplay:
                result = subprocess.run([aplay, path], capture_output=True, timeout=10)
                return result.returncode == 0
            try:
                import playsound

                playsound.playsound(path)
                return True
            except (OSError, RuntimeError, ValueError, AttributeError, ImportError):
                return False
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, ImportError):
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
        except (OSError, subprocess.SubprocessError, ValueError):
            return False

    def _speak_gtts(self, text: str) -> bool:
        """gTTS -> temporary mp3 -> system player. False on any failure."""
        import threading

        done = threading.Event()
        result = {"ok": False}

        def _work():
            try:
                from gtts import gTTS, gTTSError

                # Bhojpuri has no gTTS voice either; the Hindi one
                # is the labelled fallback (same as Piper).
                lang = str(self._config.language).lower()
                gtts_lang = "hi" if lang.startswith(("hi", "bho")) else "en"
                with tempfile.NamedTemporaryFile(
                    suffix=".mp3", delete=False
                ) as tmp:
                    path = tmp.name
                try:
                    gTTS(text=text, lang=gtts_lang).save(path)
                    if os.name == "nt":
                        os.startfile(path)  # noqa: S606 - temp file we made
                    else:
                        try:
                            import playsound

                            playsound.playsound(path)
                        except (OSError, RuntimeError, ValueError, AttributeError, ImportError):
                            return
                    result["ok"] = True
                finally:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            except (OSError, RuntimeError, ValueError, AttributeError, ImportError, gTTSError):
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
        except (RuntimeError, OSError, ValueError):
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
        except (RuntimeError, ImportError, OSError, ValueError, AttributeError):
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
            except (RuntimeError, OSError, ValueError, AttributeError):
                log.exception("Primary text-to-speech failed; trying a fallback.")
        for name, speak_fn in self._fallbacks():
            try:
                if speak_fn(text):
                    self.last_engine_used = name
                    log.info("Spoke with fallback TTS engine: %s", name)
                    return
            except (OSError, RuntimeError, ValueError, AttributeError, subprocess.SubprocessError):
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
        except (RuntimeError, ImportError, OSError, ValueError, AttributeError):
            log.exception("Could not change voice.")
            return None


class Listener:
    """Microphone input using Google speech recognition."""

    def __init__(self, config):
        self._config = config
        # Last mic-recovery report (dict), set by listen_with_recovery /
        # record_pcm_with_recovery; None when recovery never ran.
        self.last_recovery_report: dict | None = None

    def _recognition_language(self) -> str:
        """The Google recognition language (Bhojpuri uses the Hindi one)."""
        return getattr(self._config, "recognition_language", "") or self._config.language

    def _recognize_configured(self, recogniser, audio) -> str:
        import speech_recognition as sr

        try:
            text = recogniser.recognize_google(
                audio, language=self._recognition_language()
            )
            return text.lower()
        except (sr.UnknownValueError, sr.RequestError):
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
        except (OSError, ValueError, RuntimeError):
            audio.terminate()
            return None
        frames: list[bytes] = []
        try:
            for _ in range(int(seconds * 16000 / 320)):
                frames.append(stream.read(320, exception_on_overflow=False))
        except (OSError, RuntimeError, ValueError):
            return None
        finally:
            try:
                stream.stop_stream()
                stream.close()
            except (OSError, RuntimeError, AttributeError):
                pass
            audio.terminate()
        return b"".join(frames)

    def listen_with_recovery(self, mic_source: MicSource | None = None,
                             prompt_fn=None,
                             config: MicRecoveryConfig | None = None,
                             recognize_fn=None,
                             max_seconds: int = 30) -> str:
        """Listen for one command, recovering from mic failures.

        Opens the mic with retry + device reselection
        (:class:`ResilientMic`); if the device dies mid-listen the
        read is retried on the next device. When no mic can be opened
        or recovered, the user-facing prompt is delivered (via
        ``prompt_fn``, else printed) and "" is returned — the caller
        falls back to text input. ``recognize_fn`` (``pcm -> text``)
        is injectable for tests; the default is Google recognition
        like :meth:`listen_vad`. The full attempt record is left on
        :attr:`last_recovery_report`.
        """
        from .vad import SpeechSegmenter, VoiceActivityDetector, record_until_silence

        mic = ResilientMic(source=mic_source, config=config,
                           prompt_fn=prompt_fn)
        if not mic.open():
            self.last_recovery_report = mic.report.to_dict()
            return ""
        detector = VoiceActivityDetector(sample_rate=16000)
        segmenter = SpeechSegmenter(
            max_seconds=max_seconds, wait_for_speech=5.0,
            silence_after_speech=1.5,
        )

        class _MicLost(Exception):
            """The mic died mid-listen and no device could replace it."""

        def _read_frame():
            frame = mic.read(320)
            if frame is None:
                raise _MicLost()
            return frame

        try:
            print("Listening... (speak — I stop ~1.5s after you finish)")
            frames, reason = record_until_silence(
                _read_frame, detector, segmenter)
        except _MicLost:
            self.last_recovery_report = mic.report.to_dict()
            return ""
        finally:
            mic.close()
        self.last_recovery_report = mic.report.to_dict()
        if not frames or reason == "no-speech":
            return ""
        pcm = b"".join(frames)
        if recognize_fn is not None:
            try:
                return (recognize_fn(pcm) or "").lower()
            except Exception:  # noqa: BLE001 - DELIBERATE broad: recognize_fn is an injected callable; ANY failure means recognition failed and the caller falls back to ""
                log.exception("Injected recogniser failed.")
                return ""
        import speech_recognition as sr

        recogniser = sr.Recognizer()
        audio_data = sr.AudioData(pcm, 16000, 2)
        try:
            text = recogniser.recognize_google(
                audio_data, language=self._recognition_language())
            print(f"You said: {text}")
            return text.lower()
        except sr.UnknownValueError:
            return ""
        except sr.RequestError:
            log.warning("Speech recognition unreachable (no internet?).")
            return ""
        except (OSError, RuntimeError, ValueError, AttributeError):
            log.exception("Listening failed.")
            return ""

    def record_pcm_with_recovery(
            self, seconds: int = 2, mic_source: MicSource | None = None,
            prompt_fn=None,
            config: MicRecoveryConfig | None = None) -> bytes | None:
        """Record raw 16 kHz mono PCM with mic-failure recovery.

        Same recovery as :meth:`listen_with_recovery`, without
        recognition. Returns None when no microphone could be opened
        or the device died mid-record (prompt delivered, report on
        :attr:`last_recovery_report`).
        """
        mic = ResilientMic(source=mic_source, config=config,
                           prompt_fn=prompt_fn)
        if not mic.open():
            self.last_recovery_report = mic.report.to_dict()
            return None
        frames: list[bytes] = []
        try:
            for _ in range(int(seconds * 16000 / 320)):
                frame = mic.read(320)
                if frame is None:
                    self.last_recovery_report = mic.report.to_dict()
                    return None
                frames.append(frame)
        finally:
            mic.close()
        self.last_recovery_report = mic.report.to_dict()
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
            except (OSError, RuntimeError, ValueError, AttributeError, ImportError):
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
        except (OSError, RuntimeError, ValueError, AttributeError):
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
                "fallback (pip install webrtcvad-wheels for real VAD)."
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
            except (OSError, RuntimeError, AttributeError):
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
        except (OSError, RuntimeError, ValueError, AttributeError):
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
        except (OSError, RuntimeError, ValueError, AttributeError):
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
        except (OSError, RuntimeError, ValueError, AttributeError):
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
            except (OSError, RuntimeError, AttributeError):
                pass
            audio.terminate()
        if not frames or reason == "no-speech":
            return ""
        text = recognizer.recognize_bytes(b"".join(frames))
        if text:
            print(f"You said: {text}")
        return text
