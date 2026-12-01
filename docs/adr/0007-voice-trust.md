# ADR 0007: Voice never authorises, and latency budgets are pinned

- Status: Accepted (Phase 4, Voice, Speech and Indian Languages)
- Date: 2026-12-01

## Context

Phase 4 built the voice stack (`peter/voice/`: streaming STT,
endpointing, barge-in, wake-word verification, voice profiles,
denoising, latency fast paths) on top of Piper TTS and the
Sherpa/Indic STT engines. Two things needed a decision that
could not be left to individual features: whether a recognised
voice can authorise anything, and whether latency budgets could
be relaxed when the fast path did not meet them.

## Decision

- Voice NEVER authorises: `peter/voice/profiles.py::voice_authorises`
  returns `False` for every action, by design. A voice match is
  a hint about who is speaking, not a credential. Financial and
  sensitive actions need the PIN (`peter/pin.py`), whatever the
  voice score says.
- Latency budgets are pinned, not weakened: `FIRST_AUDIO_MS`
  stays 300 ms and `RESPONSE_START_MS` stays 1,000 ms. The
  first-chunk fast path (danda-aware sentence split + first-chunk
  cache) was added to meet them, and it still does not meet them
  for a novel sentence (best novel median 418 ms) — that miss is
  reported, not hidden by moving the budget.
- Honest measurement only: Bhojpuri STT is measured as an
  explicit synthetic proxy (mean WER 0.296 on gTTS-Hindi audio
  through the Hindi acoustic model), and Bhojpuri TTS stays
  MISSING — the Hindi fallback is never relabelled as Bhojpuri.
  Only one Piper voice exists (`hi_IN`), so no other accent
  exists to select, and the rate control says so.
- Barge-in is demonstrated on a file-backed mic (WAV as the mic
  stream, `scripts/demo_bargein.py`), never claimed as a live
  microphone — there is no live mic in the build VM.

## Consequences

- A voice-only attack path (recorded voice, similar voice,
  TTS-cloned voice) cannot authorise a payment, a message, or a
  settings change even with a perfect voice score.
- Voice quality work is judged against fixed budgets, so a
  regression is visible instead of absorbed.
- Speaker verification and real-world noise/crowd testing stay
  open until real voices and real recordings exist; synthetic
  results are labelled synthetic.
