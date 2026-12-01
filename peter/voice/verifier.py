"""Second-stage wake-word verifier (Phase 4, V3.1).

Even a well-trained single model false-triggers sometimes — the
shipped model scores "peter pan" at ~0.99 (see
``docs/voice/phase4-eval.md``). The second stage does not retrain
anything: when the model fires, keep listening ~2 s and run VAD on
what follows. A real "Hey Peter" is followed by a command (speech);
a false trigger on background chatter or a TV is usually followed
by nothing Peter was asked, or by speech that does not start at all.

Rules, kept deliberately strict so the verifier can only *refuse* a
wake, never invent one:

* Wake is confirmed only when real speech is detected inside the
  post-trigger window.
* Silence for the whole window => the wake is ignored, listening
  resumes. No reply, no log line claiming a wake happened.
* A window too short to judge (< 0.5 s of audio) => refused: an
  unverified wake is not a wake.

The verifier is pure logic over VAD decisions + audio, so it is
testable without a microphone. The live wiring is one call in
:meth:`peter.assistant.Assistant.wait_for_wake_word`: after the
detector fires, record 2 s more and verify before returning.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

#: Post-trigger window (seconds). Long enough for a command to start,
#: short enough that a false wake costs the user nothing.
VERIFY_WINDOW_S = 2.0
#: Minimum speech inside the window to confirm a wake (seconds).
MIN_SPEECH_S = 0.3


class SecondStageVerifier:
    """Confirm a wake-word trigger with post-trigger speech."""

    def __init__(self, window_s: float = VERIFY_WINDOW_S,
                 min_speech_s: float = MIN_SPEECH_S):
        self.window_s = window_s
        self.min_speech_s = min_speech_s

    def verify_frames(self, decisions: list[bool], frame_ms: float = 20.0) -> tuple[bool, str]:
        """(confirmed, reason) for a list of per-frame VAD decisions.

        ``decisions`` covers the post-trigger window. Confirmed when
        at least ``min_speech_s`` of speech is present; refused on
        silence, and refused when the window is too short to judge.
        """
        window_ms = len(decisions) * frame_ms
        if window_ms < 500:
            return False, "window too short to verify"
        speech_ms = sum(1 for d in decisions if d) * frame_ms
        if speech_ms / 1000.0 >= self.min_speech_s:
            return True, f"speech followed wake ({speech_ms:.0f} ms)"
        return False, "no speech followed the wake word"

    def verify_pcm(self, pcm: bytes, sample_rate: int = 16000) -> tuple[bool, str]:
        """(confirmed, reason) for raw post-trigger PCM bytes.

        Frames the audio at 20 ms and runs the real VAD when
        available (energy fallback otherwise — and the fallback says
        so in its backend, see :mod:`peter.vad`).
        """
        from ..vad import VoiceActivityDetector

        frame_bytes = sample_rate * 2 * 20 // 1000
        detector = VoiceActivityDetector(sample_rate=sample_rate)
        decisions = []
        for start in range(0, len(pcm) - frame_bytes + 1, frame_bytes):
            decisions.append(detector.is_speech(pcm[start:start + frame_bytes]))
        return self.verify_frames(decisions, frame_ms=20.0)
