"""Streaming TTS — first audio fast, rest while speaking (Phase 4, V3.3).

The old :class:`peter.speech.Speaker` synthesises a whole reply and
then plays it: the user waits for the *entire* synthesis before
hearing anything. :class:`StreamingSpeaker` splits the reply into
sentences and synthesises + plays them one at a time, so the first
sentence is audible while the rest is still being synthesised. That
is what the 2E.28 budget measures: reply-ready to first-audio-out
must be under 300 ms.

Synthesis backends, in order (same honesty rule as everywhere else
— ``engine`` records what actually spoke):

* Piper (``peter.piper_tts.PiperSpeaker``) when the package and a
  voice model are present — the natural Hindi voice.
* Anything the caller injects via ``synthesize_fn`` (tests use a
  fake; the pipeline can pass the existing Speaker chain).
* None — ``speak_streaming`` yields the sentences with
  ``wav=None`` and ``engine="none"`` so the caller can fall back to
  text instead of pretending audio played.

``first_audio_ms`` is measured from :meth:`StreamingSpeaker.speak`
start to the first yielded chunk with audio. When the caller passes
``on_audio`` the chunks are handed over as they are synthesised
(the player runs concurrently); when it does not, the generator
itself is the streaming interface — the caller iterates and plays.
"""

from __future__ import annotations

import logging
import time

from ..features import split_sentences

log = logging.getLogger(__name__)


class TTSChunk:
    """One synthesised sentence: audio (or None), how it was made."""

    def __init__(self, sentence: str, wav: bytes | None, engine: str,
                 synth_ms: float):
        self.sentence = sentence
        self.wav = wav
        self.engine = engine
        self.synth_ms = synth_ms

    @property
    def has_audio(self) -> bool:
        return bool(self.wav)

    def to_dict(self) -> dict:
        return {
            "sentence": self.sentence,
            "engine": self.engine,
            "synth_ms": round(self.synth_ms, 1),
            "has_audio": self.has_audio,
        }


class StreamingSpeaker:
    """Sentence-by-sentence TTS with first-audio timing.

    ``synthesize_fn`` is ``text -> wav bytes | None``; when None the
    Piper speaker for ``lang`` is used. ``first_audio_ms`` is set by
    the last :meth:`speak_streaming` run (None when nothing audible
    was produced). ``speech_rate`` (1.0 = normal, >1 faster, <1
    slower, clamped to [0.5, 2.0]) is passed to the Piper speaker as
    ``length_scale=1/rate`` (P4 item 106); injected ``synthesize_fn``
    callers ignore it.
    """

    def __init__(self, lang: str = "hi", synthesize_fn=None, on_audio=None,
                 speech_rate: float = 1.0):
        self.lang = lang
        self._synthesize_fn = synthesize_fn
        self._on_audio = on_audio
        self._piper = None
        self.first_audio_ms: float | None = None
        self.last_engine_used = "none"
        from ..piper_tts import clamp_speech_rate

        self.speech_rate = clamp_speech_rate(speech_rate)

    def _piper_speaker(self):
        """A PiperSpeaker for the reply language, or None when unavailable."""
        if self._piper is None:
            from ..piper_tts import PiperSpeaker

            self._piper = PiperSpeaker(lang=self.lang,
                                       speech_rate=self.speech_rate)
        return self._piper if self._piper.available() else None

    def _synthesize(self, sentence: str, speech_rate: float | None = None) -> tuple[bytes | None, str]:
        """(wav bytes or None, engine name) for one sentence."""
        if self._synthesize_fn is not None:
            try:
                wav = self._synthesize_fn(sentence)
                return wav, "injected" if wav else "none"
            except Exception:  # noqa: BLE001 - DELIBERATE broad: the synthesiser is injected; ANY injected failure means "no audio"
                log.exception("Injected synthesiser failed.")
                return None, "none"
        piper = self._piper_speaker()
        if piper is None:
            return None, "none"
        wav = piper.synthesize_wav(
            sentence,
            speech_rate=self.speech_rate if speech_rate is None
            else speech_rate)
        return wav, "piper" if wav else "none"

    def warmup(self) -> bool:
        """Load the Piper voice now, so the first turn does not pay for it.

        The voice model (~63 MB) takes ~1.5 s to load on this VM.
        The assistant calls this while waiting for the wake word —
        the user has not spoken yet, so the load hides behind the
        wait instead of landing on the first reply's first-audio
        budget (2E.28). True when a voice loaded, False otherwise.
        """
        if self._synthesize_fn is not None:
            return False
        return self._piper_speaker() is not None

    def speak_streaming(self, text: str, on_audio=None, speech_rate=None):
        """Yield one :class:`TTSChunk` per sentence, in order.

        ``on_audio`` (optional) is called with each chunk as it is
        synthesised — the player can start on the first chunk while
        later sentences are still being synthesised. When ``on_audio``
        is not passed here, the speaker's constructor default is used.
        ``first_audio_ms`` is the time from this call to the first
        chunk with audio. ``speech_rate`` overrides the speaker's
        rate for this call only.
        """
        self.first_audio_ms = None
        started = time.monotonic()
        on_audio = on_audio if on_audio is not None else self._on_audio
        sentences = split_sentences(text or "")
        for sentence in sentences:
            synth_started = time.monotonic()
            wav, engine = self._synthesize(sentence, speech_rate=speech_rate)
            chunk = TTSChunk(
                sentence, wav, engine,
                synth_ms=(time.monotonic() - synth_started) * 1000.0,
            )
            if chunk.has_audio and self.first_audio_ms is None:
                self.first_audio_ms = (time.monotonic() - started) * 1000.0
                self.last_engine_used = engine
            if on_audio is not None:
                on_audio(chunk)
            yield chunk

    def speak(self, text: str, on_audio=None, speech_rate=None) -> dict:
        """Synthesise every sentence; return a timing summary.

        Returns ``{"chunks": [...], "first_audio_ms": ...,
        "total_ms": ..., "engine": ...}``. ``first_audio_ms`` is None
        when no chunk produced audio.
        """
        started = time.monotonic()
        chunks = list(self.speak_streaming(text, on_audio=on_audio,
                                           speech_rate=speech_rate))
        return {
            "chunks": [chunk.to_dict() for chunk in chunks],
            "first_audio_ms": (
                None if self.first_audio_ms is None
                else round(self.first_audio_ms, 1)
            ),
            "total_ms": round((time.monotonic() - started) * 1000.0, 1),
            "engine": self.last_engine_used,
        }


def measure_first_audio(speaker: StreamingSpeaker, text: str) -> dict:
    """First-audio latency for ``text`` through ``speaker`` (eval helper).

    Runs the streaming synthesis and reports the first-audio time
    plus per-sentence synthesis times. The audio is synthesised, not
    played — playing needs a speaker, synthesis is the part the
    300 ms budget owns.
    """
    return speaker.speak(text)
