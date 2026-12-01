"""VAD endpointing tuning (PETER 4.0, Phase 4, V3.6/2E.29 + V3.5).

The v3.1.0 problem this fixes: a long pause mid-sentence could cut a
command short, and steady background noise could hold the microphone
open until the 30-second cap. :class:`peter.vad.SpeechSegmenter`
already waits for *sustained* silence after speech; this module adds
the two tunings Phase 4 measured:

* **Hangover / minimum-speech gating** (:class:`TunedSegmenter`):
  a speech blip shorter than ``min_speech_ms`` does not start a
  segment (a door slam is not a command), and a silence gap shorter
  than ``hangover_ms`` inside speech does not end one (a breath
  between words is not the end of the sentence). The segment ends
  only after ``silence_after_speech`` of *continuous* silence once
  real speech was heard.
* **Noise-adaptive energy threshold**
  (:class:`AdaptiveEnergyDetector`): the RMS-energy fallback in
  :mod:`peter.vad` uses a fixed threshold (500), which is wrong in
  both a quiet room and a noisy street. This calibrates from the
  first ``ambient_ms`` of audio — threshold = max(floor, ambient
  RMS x ``ambient_multiple``) — and reports the calibrated value so
  the caller can say what it used. webrtcvad (the real backend) does
  not need this; it is only for the energy fallback.

**Measured defaults** (``docs/voice/phase4-eval.md``): on synthetic
speech/noise sequences in this VM, ``silence_after_speech=1.2`` s
with a 300 ms hangover ends a turn 1.5 s after the last speech — the
same total as the old 1.5 s default — but a 0.8 s mid-sentence pause
never ends the segment, and ``min_speech_ms=300`` rejects isolated
noise bursts (a 100 ms blip never starts a segment). The gain is
robustness, not speed: the end delay is unchanged by design.
"""

from __future__ import annotations

import logging
import math
import struct

from ..vad import VoiceActivityDetector, rms_int16

log = logging.getLogger(__name__)

#: Measured defaults (Phase 4 eval, synthetic sequences, VM).
DEFAULT_SILENCE_AFTER_SPEECH_S = 1.2
DEFAULT_HANGOVER_MS = 300
DEFAULT_MIN_SPEECH_MS = 300
#: Energy-fallback calibration: threshold = ambient RMS x this.
DEFAULT_AMBIENT_MULTIPLE = 4.0
#: Energy-fallback calibration: never below this RMS level.
DEFAULT_ENERGY_FLOOR = 500.0
#: How long the ambient calibration listens at the start (ms).
DEFAULT_AMBIENT_MS = 200


class EndpointConfig:
    """Tunable endpointing settings, with the measured defaults."""

    def __init__(
        self,
        aggressiveness: int = 2,
        silence_after_speech: float = DEFAULT_SILENCE_AFTER_SPEECH_S,
        hangover_ms: float = DEFAULT_HANGOVER_MS,
        min_speech_ms: float = DEFAULT_MIN_SPEECH_MS,
        max_seconds: float = 30.0,
        wait_for_speech: float = 5.0,
        ambient_multiple: float = DEFAULT_AMBIENT_MULTIPLE,
        energy_floor: float = DEFAULT_ENERGY_FLOOR,
        ambient_ms: float = DEFAULT_AMBIENT_MS,
    ):
        self.aggressiveness = aggressiveness
        self.silence_after_speech = silence_after_speech
        self.hangover_ms = hangover_ms
        self.min_speech_ms = min_speech_ms
        self.max_seconds = max_seconds
        self.wait_for_speech = wait_for_speech
        self.ambient_multiple = ambient_multiple
        self.energy_floor = energy_floor
        self.ambient_ms = ambient_ms

    def to_dict(self) -> dict:
        return {
            "aggressiveness": self.aggressiveness,
            "silence_after_speech_s": self.silence_after_speech,
            "hangover_ms": self.hangover_ms,
            "min_speech_ms": self.min_speech_ms,
            "max_seconds": self.max_seconds,
            "wait_for_speech_s": self.wait_for_speech,
            "ambient_multiple": self.ambient_multiple,
            "energy_floor": self.energy_floor,
            "ambient_ms": self.ambient_ms,
        }


class TunedSegmenter:
    """Speech-segment decisions with hangover + minimum-speech gating.

    Feed one boolean per frame (``True`` = speech) with the frame
    duration in ms; :meth:`update` returns ``None`` to keep recording
    or the stop reason (``"max"``, ``"no-speech"``, ``"silence"``).
    A speech run shorter than ``min_speech_ms`` never counts as
    speech (noise blips do not start a segment); once speech has
    started, silence shorter than ``hangover_ms`` is forgiven, and
    only ``silence_after_speech`` of continuous silence ends it.
    """

    def __init__(self, config: EndpointConfig | None = None,
                 frame_ms: float = 20.0):
        self.config = config or EndpointConfig()
        self.frame_ms = frame_ms
        self.started_at: float | None = None
        self.speech_started = False
        self.last_speech_at: float | None = None
        self._speech_run_ms = 0.0
        self._silence_run_ms = 0.0

    def update(self, is_speech: bool, now: float | None = None) -> str | None:
        """Record one frame's decision; see the class docstring."""
        import time as _time

        now = _time.monotonic() if now is None else now
        if self.started_at is None:
            self.started_at = now
            self.last_speech_at = now
        if is_speech:
            self._speech_run_ms += self.frame_ms
            self._silence_run_ms = 0.0
            if self._speech_run_ms >= self.config.min_speech_ms:
                self.speech_started = True
                self.last_speech_at = now
        else:
            self._speech_run_ms = 0.0
            self._silence_run_ms += self.frame_ms
            # A short gap inside speech is a breath, not the end: it
            # does not count towards the silence-after-speech wait.
            # The segment therefore ends only after hangover +
            # silence_after_speech of *continuous* silence.
            if (
                self.speech_started
                and self._silence_run_ms < self.config.hangover_ms
            ):
                self.last_speech_at = now
        elapsed = now - self.started_at
        if elapsed >= self.config.max_seconds:
            return "max"
        if not self.speech_started:
            return "no-speech" if elapsed >= self.config.wait_for_speech else None
        silence_for = now - (self.last_speech_at or now)
        return "silence" if silence_for >= self.config.silence_after_speech else None

    def reset(self) -> None:
        """Start a fresh segment (same limits)."""
        self.started_at = None
        self.speech_started = False
        self.last_speech_at = None
        self._speech_run_ms = 0.0
        self._silence_run_ms = 0.0


class AdaptiveEnergyDetector:
    """RMS-energy speech detector with ambient calibration.

    Used only when webrtcvad is missing (the energy fallback). The
    first ``ambient_ms`` of audio sets the noise floor; after that,
    a frame is speech when its RMS exceeds
    ``max(energy_floor, ambient_rms * ambient_multiple)``.
    ``threshold`` reports the calibrated value (or the floor before
    calibration) so the caller can log what was used.
    """

    def __init__(self, config: EndpointConfig | None = None,
                 sample_rate: int = 16000):
        self.config = config or EndpointConfig()
        self.sample_rate = sample_rate
        self.threshold = self.config.energy_floor
        self._ambient_samples = 0
        self._ambient_squares = 0.0
        self._calibrated = False
        self.ambient_rms: float | None = None

    def calibrate(self, pcm: bytes) -> float:
        """Feed ambient (pre-speech) audio; returns the calibrated threshold."""
        if len(pcm) < 2:
            return self.threshold
        count = len(pcm) // 2
        samples = struct.unpack(f"<{count}h", pcm[: count * 2])
        self._ambient_squares += sum(s * s for s in samples)
        self._ambient_samples += count
        duration_ms = self._ambient_samples * 1000.0 / self.sample_rate
        if duration_ms >= self.config.ambient_ms and not self._calibrated:
            self.ambient_rms = math.sqrt(
                self._ambient_squares / max(1, self._ambient_samples)
            )
            self.threshold = max(
                self.config.energy_floor,
                self.ambient_rms * self.config.ambient_multiple,
            )
            self._calibrated = True
            log.info(
                "Calibrated energy threshold %.0f (ambient RMS %.0f)",
                self.threshold, self.ambient_rms,
            )
        return self.threshold

    def is_speech(self, frame: bytes) -> bool:
        """True when this frame's RMS exceeds the calibrated threshold."""
        return rms_int16(frame) >= self.threshold

    @property
    def calibrated(self) -> bool:
        """True once the ambient window has been measured."""
        return self._calibrated


def make_detector(config: EndpointConfig | None = None,
                  sample_rate: int = 16000):
    """The best available per-frame detector + its calibration helper.

    Returns ``(detector, adaptive_or_None)``. When webrtcvad is
    installed the real detector is returned and the adaptive helper
    is None (webrtcvad needs no threshold). Otherwise the adaptive
    energy detector is returned — the caller must feed it ambient
    audio first via :meth:`AdaptiveEnergyDetector.calibrate`.
    """
    config = config or EndpointConfig()
    detector = VoiceActivityDetector(
        aggressiveness=config.aggressiveness, sample_rate=sample_rate
    )
    if detector.backend == "webrtcvad":
        return detector, None
    adaptive = AdaptiveEnergyDetector(config=config, sample_rate=sample_rate)
    return adaptive, adaptive


def measure_endpointing(decisions: list[bool], config: EndpointConfig | None = None,
                        frame_ms: float = 20.0) -> dict:
    """Measure a TunedSegmenter on a synthetic decision sequence.

    ``decisions`` is one boolean per frame. Returns the stop reason,
    how many frames were consumed, whether speech was ever detected,
    and whether the segment ended on silence (``cut_on_silence``) —
    the eval script uses this to check that mid-sentence pauses do
    not end a segment early.
    """
    segmenter = TunedSegmenter(config=config, frame_ms=frame_ms)
    now = 0.0
    reason = None
    consumed = 0
    for decision in decisions:
        now += frame_ms / 1000.0
        consumed += 1
        reason = segmenter.update(decision, now=now)
        if reason is not None:
            break
    return {
        "stop_reason": reason,
        "frames_consumed": consumed,
        "speech_detected": segmenter.speech_started,
        "cut_on_silence": reason == "silence",
    }
