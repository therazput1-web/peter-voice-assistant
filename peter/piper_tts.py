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
import re
import wave

log = logging.getLogger(__name__)

VOICE_DIR = os.path.join(os.path.expanduser("~"), ".peter", "piper")
VOICE_NAMES = {
    "hi": ("hi_IN-pratham-medium.onnx",),
    "en": ("en_US-lessac-medium.onnx", "en_GB-alan-medium.onnx"),
}

#: Speaking rate, as a multiplier on normal speed (1.0 = normal).
#: Stored in voice profiles as ``speech_rate`` (P4 item 106).
#: Piper itself takes no "rate": the wrapper passes
#: ``SynthesisConfig(length_scale=1 / rate)`` — verified against the
#: installed piper-tts (``piper.config.SynthesisConfig.length_scale``:
#: "< 1 is faster, > 1 is slower"). Measured on the hi_IN voice,
#: "Namaste, aap kaise hain": length_scale 0.7 -> 30,720 frames,
#: 1.0 -> 40,704, 1.5 -> 61,696 (1 Dec 2026).
DEFAULT_SPEECH_RATE = 1.0
SPEECH_RATE_MIN = 0.5
SPEECH_RATE_MAX = 2.0


def clamp_speech_rate(rate: float) -> float:
    """Clamp a speaking rate into [SPEECH_RATE_MIN, SPEECH_RATE_MAX]."""
    try:
        rate = float(rate)
    except (TypeError, ValueError):
        return DEFAULT_SPEECH_RATE
    if rate != rate:  # NaN
        return DEFAULT_SPEECH_RATE
    return max(SPEECH_RATE_MIN, min(SPEECH_RATE_MAX, rate))


def speech_rate_to_length_scale(rate: float) -> float:
    """Piper ``length_scale`` for a speaking rate (1/rate, clamped)."""
    return 1.0 / clamp_speech_rate(rate)


#: Region code -> accent label for Piper voice filenames
#: (``xx_YY-name-quality.onnx``). Only the accent of an actually
#: installed voice file is ever reported — see list_available_voices.
_REGION_ACCENTS = {
    "IN": "Hindi (India)",
    "US": "American English",
    "GB": "British English",
}

_VOICE_FILE_RE = re.compile(
    r"^([a-z]{2,3})_([A-Z]{2})-([a-z0-9_-]+)-(low|medium|high|x_low)\.onnx$")


def _describe_voice_file(path: str) -> dict | None:
    """Metadata for one Piper ``.onnx`` file, or None when unparsable."""
    name = os.path.basename(path)
    match = _VOICE_FILE_RE.match(name)
    if match is None:
        return None
    lang, region, speaker, quality = match.groups()
    accent = _REGION_ACCENTS.get(region)
    if accent is None:
        accent = f"{lang.upper()} ({region})"
    return {
        "voice_id": name[:-len(".onnx")],
        "lang": lang,
        "accent": accent,
        "speaker": speaker,
        "quality": quality,
        "path": path,
    }


def list_available_voices(voice_dir: str | None = None,
                          project_root: str | None = None) -> list[dict]:
    """Piper voices actually installed on this machine.

    Scans ``~/.peter/piper/`` (and ``<project_root>/models/piper/``
    when given) for ``.onnx`` files. This is the ONLY accent/voice
    list Peter can offer: on 1 Dec 2026 the only installed voice is
    ``hi_IN-pratham-medium`` — Hindi (India). The ``en_US`` /
    ``en_GB`` names in ``VOICE_NAMES`` are download candidates, not
    installed voices, and are NOT listed here. An accent with no
    voice file does not exist for selection purposes.
    """
    dirs = [voice_dir or VOICE_DIR]
    if project_root:
        dirs.append(os.path.join(project_root, "models", "piper"))
    seen: dict[str, dict] = {}
    for directory in dirs:
        try:
            entries = sorted(os.listdir(directory))
        except OSError:
            continue
        for entry in entries:
            if not entry.endswith(".onnx"):
                continue
            info = _describe_voice_file(os.path.join(directory, entry))
            if info is not None:
                seen.setdefault(info["voice_id"], info)
    return sorted(seen.values(), key=lambda v: v["voice_id"])


# -- SSML / prosody (P4 item 96) -------------------------------------------
#
# Verified 1 Dec 2026 against the installed piper-tts: Piper does
# NOT honour SSML. Its phonemiser turns the tags into words — e.g.
# ``<break time="500ms"/>`` is spoken as "break time", ``<prosody
# rate="slow">`` as "prosody rate slow", ``<emphasis>`` as "emphasis
# level strong". So SSML is handled HERE, before Piper ever sees the
# text: tags are parsed, the words are synthesised in segments, and
# what Piper cannot do is stripped and logged, never spoken.
#
# Honoured:  <prosody rate="..."> (per-segment length_scale),
#           <break time="..."/> (real silence inserted),
#           <speak> (stripped, no effect).
# Stripped + logged (NOT honoured): <emphasis> — Piper has no
# emphasis/volume/pitch control for a span (SynthesisConfig has no
# such field); the words are spoken at normal emphasis.
# Unknown tags are stripped and logged, never spoken literally.

#: SSML rate names -> Piper length_scale (1/rate).
PROSODY_RATES = {
    "x-slow": 1.6,
    "slow": 1.3,
    "medium": 1.0,
    "fast": 0.8,
    "x-fast": 0.65,
}
#: Longest <break> honoured (longer values are capped, and logged).
MAX_BREAK_MS = 5000

_TAG_RE = re.compile(r"<(/?)([a-zA-Z]+)((?:\s+[^<>]*)?)(/?)>")
_ATTR_RE = re.compile(r'([a-zA-Z]+)\s*=\s*"([^"]*)"')


def _prosody_length_scale(value: str) -> float | None:
    """Piper length_scale for an SSML ``rate`` value, or None."""
    value = (value or "").strip().lower()
    if value in PROSODY_RATES:
        return PROSODY_RATES[value]
    if value.endswith("%"):
        try:
            pct = float(value[:-1])
        except ValueError:
            return None
        if pct <= 0:
            return None
        return max(0.5, min(2.0, 100.0 / pct))
    try:
        rate = float(value)
    except ValueError:
        return None
    if rate <= 0:
        return None
    return max(0.5, min(2.0, 1.0 / rate))


def _parse_break_ms(value: str) -> int | None:
    """Milliseconds for an SSML ``time`` value (``500ms``/``2s``)."""
    value = (value or "").strip().lower()
    try:
        if value.endswith("ms"):
            return int(float(value[:-2]))
        if value.endswith("s"):
            return int(float(value[:-1]) * 1000)
        return int(float(value))
    except ValueError:
        return None


def parse_ssml(text: str, base_length_scale: float = 1.0) -> tuple[list[dict], list[str]]:
    """Parse SSML-ish input into synthesis segments.

    Returns ``(segments, notes)``. A segment is
    ``{"kind": "speech", "text": ..., "length_scale": ...}`` or
    ``{"kind": "silence", "ms": ...}``. ``notes`` records everything
    stripped or capped (emphasis not honoured, unknown tags, bad
    values) so the caller can log it instead of silently dropping
    the user's markup. Plain text with no tags returns one speech
    segment and no notes.
    """
    segments: list[dict] = []
    notes: list[str] = []
    length_scale = base_length_scale
    pos = 0
    buf: list[str] = []

    def flush() -> None:
        chunk = "".join(buf).strip()
        buf.clear()
        if chunk:
            segments.append({"kind": "speech", "text": chunk,
                             "length_scale": length_scale})

    for match in _TAG_RE.finditer(text or ""):
        buf.append(text[pos:match.start()])
        pos = match.end()
        closing, tag, attrs_raw, self_closing = match.groups()
        tag = tag.lower()
        attrs = dict(_ATTR_RE.findall(attrs_raw or ""))
        if tag == "speak":
            flush()
        elif tag == "prosody" and not closing:
            flush()
            scale = _prosody_length_scale(attrs.get("rate", ""))
            if scale is None:
                notes.append(
                    f"prosody rate {attrs.get('rate', '')!r} not understood; "
                    "using current rate")
            else:
                length_scale = scale
        elif tag == "prosody" and closing:
            flush()
            length_scale = base_length_scale
        elif tag == "break":
            flush()
            ms = _parse_break_ms(attrs.get("time", ""))
            if ms is None:
                notes.append(
                    f"break time {attrs.get('time', '')!r} not understood; "
                    "no pause inserted")
            else:
                if ms > MAX_BREAK_MS:
                    notes.append(
                        f"break of {ms} ms capped at {MAX_BREAK_MS} ms")
                    ms = MAX_BREAK_MS
                if ms > 0:
                    segments.append({"kind": "silence", "ms": ms})
        elif tag == "emphasis":
            if not closing:
                notes.append(
                    "emphasis is not honoured by Piper (no emphasis "
                    "control); words spoken at normal emphasis")
            # Tags stripped; the enclosed words stay in the buffer.
        else:
            notes.append(f"unknown SSML tag <{tag}> stripped, not spoken")
    buf.append(text[pos:])
    flush()
    if not segments:
        segments.append({"kind": "speech", "text": "",
                         "length_scale": base_length_scale})
    return segments, notes


def strip_ssml(text: str) -> str:
    """Plain words of SSML-ish input (tags removed, breaks dropped)."""
    segments, _ = parse_ssml(text)
    return " ".join(s["text"] for s in segments if s["kind"] == "speech")


def contains_ssml(text: str) -> bool:
    """True when ``text`` carries a recognised SSML tag."""
    return bool(re.search(
        r"<(speak|prosody|break|emphasis)(\s[^<>]*)?/?>", text or "",
        re.IGNORECASE))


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
    """Speak with Piper. ``available()`` is False without package+model.

    ``speech_rate`` is the speaking-speed multiplier (1.0 = normal,
    >1 faster, <1 slower; clamped to [0.5, 2.0]) and is passed to
    Piper as ``SynthesisConfig(length_scale=1/rate)`` — the only
    speed control the installed piper-tts exposes. ``voice_id`` is
    one of :func:`list_available_voices` (e.g.
    ``"hi_IN-pratham-medium"``); an unknown id raises ValueError
    listing what is actually installed.
    """

    def __init__(self, lang: str = "hi", voice_path: str | None = None,
                 project_root: str | None = None,
                 speech_rate: float = DEFAULT_SPEECH_RATE,
                 voice_id: str | None = None):
        self.lang = lang
        self.speech_rate = clamp_speech_rate(speech_rate)
        self.voice_id = voice_id
        if voice_id is not None:
            available = {v["voice_id"]: v for v in list_available_voices(
                project_root=project_root)}
            if voice_id not in available:
                raise ValueError(
                    f"voice {voice_id!r} is not installed; installed "
                    f"voices: {sorted(available) or ['none']}")
            voice_path = available[voice_id]["path"]
            self.lang = available[voice_id]["lang"]
        self.voice_path = find_voice_model(lang, voice_path, project_root)
        self._voice = None
        if self.voice_path is None:
            return
        try:
            from piper import PiperVoice

            self._voice = PiperVoice.load(self.voice_path)
        except (ImportError, OSError, RuntimeError, ValueError, AttributeError, TypeError) as exc:
            log.warning("Could not load the Piper voice (%s).", exc)
            self._voice = None

    def available(self) -> bool:
        """True when Piper and a voice model are both ready."""
        return self._voice is not None

    @property
    def sample_rate(self) -> int | None:
        """Voice sample rate in Hz, or None when unavailable."""
        return self._voice.config.sample_rate if self._voice else None

    def _synth_config(self, speech_rate: float | None = None):
        """SynthesisConfig carrying the speaking rate."""
        from piper import SynthesisConfig

        return SynthesisConfig(
            length_scale=speech_rate_to_length_scale(
                self.speech_rate if speech_rate is None else speech_rate))

    def _silence_frames(self, ms: int) -> bytes:
        """``ms`` milliseconds of silence as raw 16-bit mono frames."""
        rate = self._voice.config.sample_rate
        return b"\x00\x00" * int(rate * ms / 1000)

    def _synthesize_plain(self, text: str,
                          speech_rate: float | None = None) -> bytes | None:
        """One SSML-free string to WAV bytes (single length_scale)."""
        import io

        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self._voice.config.sample_rate)
            for chunk in self._voice.synthesize(
                    text, syn_config=self._synth_config(speech_rate)):
                wav.writeframes(chunk.audio_int16_bytes)
        return buffer.getvalue()

    def synthesize_ssml(self, text: str,
                        speech_rate: float | None = None) -> bytes | None:
        """Synthesise SSML-ish input (see :func:`parse_ssml`).

        ``<prosody rate>`` changes speed per segment, ``<break>``
        inserts real silence, ``<emphasis>`` and unknown tags are
        stripped (and logged) — Piper would otherwise speak the tag
        names aloud. Returns None on failure.
        """
        if self._voice is None or not (text or "").strip():
            return None
        base = speech_rate_to_length_scale(
            self.speech_rate if speech_rate is None else speech_rate)
        segments, notes = parse_ssml(text, base_length_scale=base)
        for note in notes:
            log.info("SSML: %s", note)
        try:
            import io

            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(self._voice.config.sample_rate)
                for segment in segments:
                    if segment["kind"] == "silence":
                        wav.writeframes(
                            self._silence_frames(segment["ms"]))
                        continue
                    rate = 1.0 / segment["length_scale"]
                    for chunk in self._voice.synthesize(
                            segment["text"],
                            syn_config=self._synth_config(rate)):
                        wav.writeframes(chunk.audio_int16_bytes)
            return buffer.getvalue()
        except (RuntimeError, OSError, ValueError, AttributeError, TypeError):
            log.exception("Piper SSML synthesis failed.")
            return None

    def synthesize_wav(self, text: str,
                       speech_rate: float | None = None) -> bytes | None:
        """Synthesise ``text`` to 16-bit mono WAV bytes. None on failure.

        piper-tts's ``synthesize`` returns an iterable of audio chunks
        (it does not take a WAV file argument), so the chunks are
        written out here. Input carrying SSML tags is routed through
        :meth:`synthesize_ssml`; plain text takes the fast path.
        ``speech_rate`` overrides the speaker's rate for this call.
        """
        if self._voice is None or not (text or "").strip():
            return None
        if contains_ssml(text):
            return self.synthesize_ssml(text, speech_rate=speech_rate)
        try:
            return self._synthesize_plain(text, speech_rate)
        except (RuntimeError, OSError, ValueError, AttributeError, TypeError):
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
