"""Streaming speech-to-text (PETER 4.0, Phase 4, V3.2/V3.3).

The default path is the Stream B recommendation
(``docs/voice/stt-evaluation.md``): **sherpa-onnx + IndicConformer
Hindi int8 (offline CTC) + VAD chunking**. The model is an *offline*
CTC model — it decodes a whole utterance at once — so "streaming"
here means: the VAD segments live speech, each finished segment is
decoded immediately, and the caller gets text per segment while the
user is still talking. Measured on the 5-phrase clean set (VM):
WER 0.00, RTF 0.066, 198 MB model, ~338 MB RSS.

Engines (all lazy — importing this module loads no model):

* :class:`SherpaIndicConformerEngine` — the default. ``from_nemo_ctc``.
  Model search: explicit ``model_dir``, ``PETER_STT_MODEL_DIR``,
  ``~/.peter/models/indicconformer-<lang>-int8/``, then the Hindi
  model as the fallback for ``bho`` (see :mod:`peter.voice.languages`).
  ``available()`` is False until the model files exist — the caller
  falls back plainly instead of pretending STT works.
* :class:`SraVaaniEngine` — the streaming *candidate* (true online
  CTC, partials while speaking). Kept behind ``prefer="sravaani"``,
  NOT the default: on the Stream B evidence it is worse (WER 0.637
  whole-clip, RTF 2.48, 659 MB, 33 s load) and it mixes Devanagari
  and Urdu/Arabic script. Phase 4 measured the chunked-feeding
  recipe properly: the decoder advances ~112 frames per decode and
  needs a 121-frame lookahead, so the first decode needs >= 1.5 s
  of audio and partials arrive roughly every 1.2 s — and decoding
  too early *aborts the process* (SIGABRT) in the C++ layer, so the
  engine gates every decode on the lookahead invariant. Script
  mixing is *reported* per result (``script_mix``), never silently
  normalised.
* :class:`VoskEngine` — the incumbent offline engine
  (:mod:`peter.offline`), so the new path is always comparable with
  what users already have.

:func:`make_stt_engine` picks the default honestly: sherpa when its
model is present, else Vosk when its model is present, else an
unavailable engine whose ``error`` says why. Nothing here downloads
a model at import or call time — models are ~200 MB and the user
downloads them once (see ``docs/voice/phase4.md``); the download
helper is :func:`download_model_info` (URLs only, no silent fetch).

Audio format everywhere: 16 kHz mono 16-bit PCM bytes (the format
the VAD, the hotword detector and the voiceprint all use).
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000

#: Where per-language STT models live (downloaded once, never in repo).
MODEL_BASE = os.path.join(os.path.expanduser("~"), ".peter", "models")

#: SraVaani's online CTC needs this many 10 ms frames buffered before
#: the first decode (Stream B: feeding 100 ms chunks straight away
#: failed with ``GetFrames:225 0 + 121 > 9``).
SRAVAANI_MIN_FIRST_FRAMES = 121
#: 121 frames x 10 ms — the first chunk must carry at least this much.
#: Phase 4 measured more precisely: a decode at 1.3 s of audio still
#: aborts on the *second* decode (``112 + 121 > 139``), because each
#: decode advances the internal position by ~112 frames and needs a
#: 121-frame lookahead beyond it. The safe recipe is therefore:
#: first decode at >= 1.5 s, then a decode at most every ~1.2 s of
#: new audio, and the final flush only when the lookahead invariant
#: below still holds — otherwise the last partial stands as final.
#: The C++ side *aborts the process* (SIGABRT) when the invariant is
#: broken, so this gating is load-bearing, not cosmetic.
SRAVAANI_MIN_FIRST_CHUNK_MS = 1500
#: Frames the decoder advances per decode (measured, Phase 4).
SRAVAANI_DECODE_BLOCK_FRAMES = 112
#: Frames of lookahead a decode needs beyond its position (measured).
SRAVAANI_LOOKAHEAD_FRAMES = 121
#: Safety margin (frames) on top of the lookahead invariant.
SRAVAANI_LOOKAHEAD_MARGIN_FRAMES = 10
#: Streaming step after the first chunk.
STREAM_CHUNK_MS = 100

#: Devanagari and Perso-Arabic Unicode ranges, for script-mix reporting.
DEVANAGARI_RANGE = (0x0900, 0x097F)
ARABIC_RANGE = (0x0600, 0x06FF)


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Word error rate (0.0 = exact). 1.0+ means more errors than words."""
    ref = (reference or "").split()
    hyp = (hypothesis or "").split()
    if not ref:
        return 0.0 if not hyp else 1.0
    prev = list(range(len(hyp) + 1))
    for i, ref_word in enumerate(ref, start=1):
        current = [i]
        for j, hyp_word in enumerate(hyp, start=1):
            current.append(
                min(
                    prev[j] + 1,
                    current[j - 1] + 1,
                    prev[j - 1] + (0 if ref_word == hyp_word else 1),
                )
            )
        prev = current
    return prev[-1] / len(ref)


def script_mix(text: str) -> dict:
    """Share of Devanagari vs Perso-Arabic characters in ``text``.

    SraVaani code-switches between scripts (its card reports ~75-85%
    own-script share); this measures it per result so a mixed-script
    transcript is flagged instead of being passed on as Hindi.
    """
    dev = sum(1 for ch in text if DEVANAGARI_RANGE[0] <= ord(ch) <= DEVANAGARI_RANGE[1])
    arb = sum(1 for ch in text if ARABIC_RANGE[0] <= ord(ch) <= ARABIC_RANGE[1])
    total = dev + arb
    if total == 0:
        return {"devanagari": 0.0, "arabic": 0.0, "mixed": False}
    dev_share = dev / total
    return {
        "devanagari": round(dev_share, 3),
        "arabic": round(1.0 - dev_share, 3),
        "mixed": 0.15 < dev_share < 0.85,
    }


def find_stt_model_dir(lang: str = "hi", model_dir: str | None = None) -> str | None:
    """Directory holding an IndicConformer model + tokens.txt, or None.

    A usable directory has ``model.int8-matmul.onnx`` (or
    ``model.onnx``) and ``tokens.txt``. ``bho`` resolves to the Hindi
    model — documented as approximate in :mod:`peter.voice.languages`.
    """
    from .languages import stt_language_for

    lang = stt_language_for(lang)
    candidates: list[str] = []
    if model_dir:
        candidates.append(model_dir)
    env_dir = os.environ.get("PETER_STT_MODEL_DIR", "").strip()
    if env_dir:
        candidates.append(env_dir)
    candidates.append(os.path.join(MODEL_BASE, f"indicconformer-{lang}-int8"))
    for path in candidates:
        if not path or not os.path.isdir(path):
            continue
        has_model = os.path.isfile(
            os.path.join(path, "model.int8-matmul.onnx")
        ) or os.path.isfile(os.path.join(path, "model.onnx"))
        if has_model and os.path.isfile(os.path.join(path, "tokens.txt")):
            return path
    return None


def find_sravaani_model() -> str | None:
    """Directory holding a SraVaani streaming model, or None."""
    candidates = []
    env_dir = os.environ.get("PETER_SRAVAANI_MODEL_DIR", "").strip()
    if env_dir:
        candidates.append(env_dir)
    candidates.append(os.path.join(MODEL_BASE, "sravaani-streaming"))
    for path in candidates:
        if not path or not os.path.isdir(path):
            continue
        if os.path.isfile(
            os.path.join(path, "model-la13.onnx")
        ) and os.path.isfile(os.path.join(path, "tokens.txt")):
            return path
    return None


class STTResult:
    """One transcription: text, where it came from, how long it took."""

    def __init__(self, text: str, backend: str, language: str = "hi",
                 decode_ms: float = 0.0, partial: bool = False):
        self.text = text
        self.backend = backend
        self.language = language
        self.decode_ms = decode_ms
        self.partial = partial
        self.script_mix = script_mix(text)

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "backend": self.backend,
            "language": self.language,
            "decode_ms": round(self.decode_ms, 1),
            "partial": self.partial,
            "script_mix": self.script_mix,
        }


class SherpaIndicConformerEngine:
    """sherpa-onnx + IndicConformer int8, decoded per VAD segment.

    The model is offline CTC: :meth:`transcribe_pcm` decodes one
    utterance. :meth:`transcribe_segments` is the streaming shape —
    each VAD segment is decoded as soon as it ends, so the caller
    gets text while the user is still speaking.
    """

    backend = "sherpa-indicconformer"

    def __init__(self, lang: str = "hi", model_dir: str | None = None,
                 num_threads: int = 2):
        self.language = lang
        self.model_dir = find_stt_model_dir(lang, model_dir)
        self._recognizer: Any = None
        self._error: str | None = None
        if self.model_dir is None:
            self._error = "no-model"
            return
        model_file = os.path.join(self.model_dir, "model.int8-matmul.onnx")
        if not os.path.isfile(model_file):
            model_file = os.path.join(self.model_dir, "model.onnx")
        try:
            import sherpa_onnx

            self._recognizer = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                model=model_file,
                tokens=os.path.join(self.model_dir, "tokens.txt"),
                num_threads=num_threads,
            )
        except ImportError:
            self._error = "no-sherpa-onnx"
            log.warning("sherpa-onnx is not installed — STT unavailable.")
        except (OSError, RuntimeError, ValueError, AttributeError, TypeError) as exc:
            self._error = f"model-error: {exc}"
            log.warning("Could not load the STT model: %s", exc)

    def available(self) -> bool:
        """True when a model loaded and recognition can run."""
        return self._recognizer is not None

    @property
    def error(self) -> str | None:
        """Why recognition is unavailable ("no-model" / "no-sherpa-onnx" / ...)."""
        return self._error

    def transcribe_pcm(self, pcm: bytes, sample_rate: int = SAMPLE_RATE) -> STTResult:
        """Transcribe 16-bit mono PCM bytes. Empty text when unavailable."""
        if not self.available() or not pcm:
            return STTResult("", self.backend, self.language)
        import numpy as np

        samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2")
        audio = samples.astype(np.float32) / 32768.0
        started = time.monotonic()
        stream = self._recognizer.create_stream()
        stream.accept_waveform(sample_rate, audio)
        self._recognizer.decode_stream(stream)
        decode_ms = (time.monotonic() - started) * 1000.0
        return STTResult(
            stream.result.text.strip(), self.backend, self.language,
            decode_ms=decode_ms,
        )

    def transcribe_segments(self, segments: list[bytes]) -> list[STTResult]:
        """Decode each VAD segment as it arrives; one result per segment.

        Empty segments decode to empty text and are kept (position
        matters — the caller joins non-empty texts in order).
        """
        return [self.transcribe_pcm(segment) for segment in segments]


class SraVaaniEngine:
    """sherpa-onnx + SraVaani streaming CTC — the streaming candidate.

    NOT the default (see the module docstring). The chunked recipe
    matters: the first chunk must carry at least
    ``SRAVAANI_MIN_FIRST_CHUNK_MS`` of audio (the model's 121-frame
    window), then 100 ms steps. Feeding 100 ms chunks from the start
    fails — that is the Stream B finding this implements around.
    :meth:`transcribe_chunked` yields partial results and records the
    wall time to the first non-empty partial.
    """

    backend = "sherpa-sravaani"

    def __init__(self, model_dir: str | None = None, num_threads: int = 2,
                 feature_dim: int = 128):
        self.language = "hi"
        self.model_dir = model_dir or find_sravaani_model()
        self._recognizer: Any = None
        self._error: str | None = None
        self.first_partial_ms: float | None = None
        if self.model_dir is None:
            self._error = "no-model"
            return
        try:
            import sherpa_onnx

            self._recognizer = sherpa_onnx.OnlineRecognizer.from_nemo_ctc(
                model=os.path.join(self.model_dir, "model-la13.onnx"),
                tokens=os.path.join(self.model_dir, "tokens.txt"),
                num_threads=num_threads,
                feature_dim=feature_dim,
            )
        except ImportError:
            self._error = "no-sherpa-onnx"
            log.warning("sherpa-onnx is not installed — STT unavailable.")
        except (OSError, RuntimeError, ValueError, AttributeError, TypeError) as exc:
            self._error = f"model-error: {exc}"
            log.warning("Could not load the SraVaani model: %s", exc)

    def available(self) -> bool:
        """True when the streaming model loaded."""
        return self._recognizer is not None

    @property
    def error(self) -> str | None:
        """Why recognition is unavailable."""
        return self._error

    def transcribe_chunked(self, pcm: bytes,
                           first_chunk_ms: int = SRAVAANI_MIN_FIRST_CHUNK_MS,
                           chunk_ms: int = STREAM_CHUNK_MS,
                           sample_rate: int = SAMPLE_RATE):
        """Yield partial :class:`STTResult` per decode (generator).

        Audio is fed in ``chunk_ms`` pieces (default 100 ms), but a
        decode runs only when the lookahead invariant holds —
        buffered frames >= ``112 * decodes_done + 121 + 10`` — so
        partials arrive roughly every 1.2 s of audio, not every
        100 ms: that is the model's block cadence, measured in
        Phase 4 (see the module constants). The first partial needs
        at least 1.5 s of audio. Utterances shorter than that are
        silence-padded to 1.5 s (documented — the model cannot decode
        less). The final flush after ``input_finished()`` runs only
        when the invariant still holds; otherwise the last partial
        stands as the final result. The first non-empty partial sets
        :attr:`first_partial_ms` (wall time from the call).
        """
        import numpy as np

        if not self.available() or not pcm:
            return
        samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2")
        audio = samples.astype(np.float32) / 32768.0
        # Short utterances cannot decode at all: pad with silence to
        # the minimum first buffer (the Stream B whole-clip recipe
        # did the same with a 1.3 s pad).
        min_samples = int(first_chunk_ms * sample_rate / 1000)
        if len(audio) < min_samples:
            audio = np.concatenate([
                audio,
                np.zeros(min_samples - len(audio), dtype=np.float32),
            ])
        frame_samples = sample_rate // 100  # 10 ms per feature frame
        chunk_samples = int(chunk_ms * sample_rate / 1000)
        stream = self._recognizer.create_stream()
        started = time.monotonic()
        self.first_partial_ms = None
        pos = 0
        decodes = 0
        last_text = ""
        first = True
        while pos < len(audio):
            take = min_samples if first else chunk_samples
            first = False
            piece = audio[pos:pos + take]
            pos += take
            stream.accept_waveform(sample_rate, piece)
            frames_fed = pos // frame_samples
            need = (
                SRAVAANI_DECODE_BLOCK_FRAMES * decodes
                + SRAVAANI_LOOKAHEAD_FRAMES
                + SRAVAANI_LOOKAHEAD_MARGIN_FRAMES
            )
            if frames_fed < need:
                continue
            self._recognizer.decode_stream(stream)
            decodes += 1
            text = self._recognizer.get_result(stream).strip()
            last_text = text
            if text and self.first_partial_ms is None:
                self.first_partial_ms = (time.monotonic() - started) * 1000.0
            yield STTResult(
                text, self.backend, self.language,
                decode_ms=(time.monotonic() - started) * 1000.0,
                partial=True,
            )
        # Final flush, only when the lookahead invariant still holds.
        # (For a short clip it does not — the C++ side aborts the
        # whole process when it is broken, so this check is the fix.)
        frames_fed = pos // frame_samples
        need = (
            SRAVAANI_DECODE_BLOCK_FRAMES * decodes
            + SRAVAANI_LOOKAHEAD_FRAMES
            + SRAVAANI_LOOKAHEAD_MARGIN_FRAMES
        )
        if decodes and frames_fed >= need:
            stream.input_finished()
            self._recognizer.decode_stream(stream)
            last_text = self._recognizer.get_result(stream).strip()
        yield STTResult(
            last_text, self.backend, self.language,
            decode_ms=(time.monotonic() - started) * 1000.0,
            partial=False,
        )

    def transcribe_pcm(self, pcm: bytes) -> STTResult:
        """Whole-clip transcription via the chunked path (last result)."""
        last = STTResult("", self.backend, self.language)
        for result in self.transcribe_chunked(pcm):
            last = result
        return last


class VoskEngine:
    """The incumbent offline engine, as an STT engine (comparison baseline)."""

    backend = "vosk"

    def __init__(self, model_dir: str | None = None):
        from ..offline import OfflineRecognizer, find_model

        self._recognizer = OfflineRecognizer(model_dir=model_dir)
        self.model_dir = model_dir or find_model()
        # The Vosk model is per-language (small-hi, small-en-us, ...):
        # the engine's language is the model's, not the caller's wish.
        # A Hindi model must never be offered as English STT.
        base = os.path.basename(self.model_dir or "")
        if "en-us" in base or base.endswith("-en"):
            self.language = "en"
        elif "hi" in base:
            self.language = "hi"
        else:
            self.language = "hi"

    def available(self) -> bool:
        """True when a Vosk model loaded."""
        return self._recognizer.available()

    @property
    def error(self) -> str | None:
        """Why recognition is unavailable."""
        return self._recognizer.error

    def transcribe_pcm(self, pcm: bytes) -> STTResult:
        """Transcribe 16-bit mono PCM bytes."""
        if not self.available() or not pcm:
            return STTResult("", self.backend, self.language)
        started = time.monotonic()
        text = self._recognizer.recognize_bytes(pcm)
        return STTResult(
            text, self.backend, self.language,
            decode_ms=(time.monotonic() - started) * 1000.0,
        )

    def transcribe_segments(self, segments: list[bytes]) -> list[STTResult]:
        """One result per VAD segment."""
        return [self.transcribe_pcm(segment) for segment in segments]


def make_stt_engine(lang: str = "hi", prefer: str = "sherpa",
                    model_dir: str | None = None):
    """The default STT engine for ``lang``, honestly.

    ``prefer="sherpa"`` (default): IndicConformer when its model is
    present, else Vosk when its model is present, else an unavailable
    IndicConformer engine whose ``error`` says "no-model".
    ``prefer="sravaani"``: the streaming candidate when present.
    ``prefer="vosk"``: the incumbent when present. No preference
    ever returns an engine that claims to work without a model.
    """
    if prefer == "sravaani":
        engine: SraVaaniEngine | SherpaIndicConformerEngine | VoskEngine = (
            SraVaaniEngine(model_dir=model_dir))
        if engine.available():
            return engine
        return engine
    if prefer == "vosk":
        return VoskEngine(model_dir=model_dir)
    engine = SherpaIndicConformerEngine(lang=lang, model_dir=model_dir)
    if engine.available():
        return engine
    vosk = VoskEngine()
    # The incumbent is only a fallback when its model's language
    # matches the requested one (Hindi model for Hindi/Bhojpuri).
    # An English request must never silently get Hindi STT.
    from .languages import stt_language_for

    if vosk.available() and vosk.language == stt_language_for(lang):
        return vosk
    return engine
