"""Real Bhojpuri TTS path (PETER 4.0, Phase 4, V3.7/XQ.5).

**There is no verified on-device Bhojpuri voice.** Stream B checked
every candidate on 30 Nov 2026 (``docs/voice/bhojpuri-tts.md``) and
Phase 4 re-checked the only on-device-shaped lead on 1 Dec 2026:

* Piper: no Bhojpuri voice (3,484 files enumerated, zero ``bho``).
* eSpeak NG upstream: no Bhojpuri.
* Meta MMS-TTS ``facebook/mms-tts-bho``: **HTTP 401 again on
  1 Dec 2026** — gated / removed / never published under that name —
  while the sibling ``facebook/mms-tts-hin`` returns HTTP 200 and
  ``gated: false``. The 401 is specific to Bhojpuri, not an outage.
  Unconfirmed, do not ship.
* Community models (F5-TTS 1.35 GB, SpeechT5 training-in-progress,
  Sarvavox docs-only, indic-tts "coming soon"): not phone-ready,
  not runnable, or unevaluated. Do not ship.

So this module does two honest things and refuses a third:

1. :func:`bhojpuri_tts_status` — the checkable truth: no real voice,
   what was checked, when, and what would unblock it (a downloadable
   MMS-TTS Bhojpuri checkpoint, judged by a fluent speaker).
2. :func:`speak_bhojpuri` — the labelled fallback: Bhojpuri *words*
   spoken with the Hindi Piper voice, returned with
   ``label="fallback-hindi-voice"`` and the disclosure sentence.
   The label travels with the audio — the app, the docs and any demo
   must show it. Presenting this as real Bhojpuri is a fake claim
   (rule 3) and this module makes it structurally impossible: the
   only way to get ``label="real-bhojpuri"`` is a real voice file.
3. Refused: a cloud Bhojpuri voice (Pāṇini TTS "Chandan") is *not*
   wired up silently. It exists only as an explicit opt-in:
   ``PETER_BHOJPURI_CLOUD=panini`` plus a key the user supplies.
   Without both, :func:`speak_bhojpuri` reports "cloud not
   configured" and falls back — it never sends the user's text to a
   cloud TTS service on its own.
"""

from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)

#: What the user hears when there is no real Bhojpuri voice. This
#: sentence must be shown wherever the fallback speaks — it is the
#: disclosure, not a footnote.
FALLBACK_DISCLOSURE = (
    "Peter does not have a real Bhojpuri voice yet. What you hear is "
    "Bhojpuri words spoken with Hindi pronunciation — understandable, "
    "but not how a Bhojpuri speaker sounds."
)

#: Last verification of the MMS-TTS Bhojpuri checkpoint (Phase 4).
MMS_BHO_LAST_CHECK = "2026-12-01"
MMS_BHO_STATUS = "unconfirmed (HTTP 401 from Hugging Face API, re-checked 1 Dec 2026)"
MMS_BHO_UNBLOCK = (
    "facebook/mms-tts-bho becomes downloadable (HTTP 200), then a "
    "fluent Bhojpuri speaker judges a test sentence before anything ships"
)


def bhojpuri_tts_status() -> dict:
    """The checkable truth about Bhojpuri TTS right now."""
    cloud = os.environ.get("PETER_BHOJPURI_CLOUD", "").strip().lower()
    cloud_key = os.environ.get("PETER_BHOJPURI_CLOUD_KEY", "").strip()
    return {
        "real_bhojpuri_voice": False,
        "mms_tts_bho": MMS_BHO_STATUS,
        "mms_bho_last_check": MMS_BHO_LAST_CHECK,
        "mms_bho_unblock": MMS_BHO_UNBLOCK,
        "piper_bhojpuri_voice": False,
        "espeak_bhojpuri_voice": False,
        "fallback": "hindi-voice (labelled)",
        "fallback_disclosure": FALLBACK_DISCLOSURE,
        "cloud_opt_in": cloud == "panini" and bool(cloud_key),
        "cloud_provider": cloud or None,
    }


class BhojpuriSpeaker:
    """Speak Bhojpuri text — real voice when one exists, labelled fallback otherwise.

    ``synthesize_fn`` is ``text -> wav bytes | None`` (the Hindi Piper
    voice by default). :meth:`speak` returns ``(wav, label)`` where
    ``label`` is one of:

    * ``"real-bhojpuri"`` — only when a real Bhojpuri voice file is
      installed (``PETER_BHOJPURI_VOICE`` points at it). None exists
      today, so this label is currently unreachable — by design.
    * ``"fallback-hindi-voice"`` — Bhojpuri words, Hindi pronunciation.
    * ``"cloud-panini-opt-in"`` — only with explicit opt-in + key.
    * ``"none"`` — nothing could be synthesised at all.
    """

    def __init__(self, synthesize_fn=None, real_voice_path: str | None = None):
        self._synthesize_fn = synthesize_fn
        self.real_voice_path = real_voice_path or os.environ.get(
            "PETER_BHOJPURI_VOICE", ""
        ).strip()
        self.last_label = "none"

    def _hindi_voice_wav(self, text: str) -> bytes | None:
        """Bhojpuri words through the Hindi voice (the fallback)."""
        if self._synthesize_fn is not None:
            try:
                return self._synthesize_fn(text)
            except Exception:
                log.exception("Injected Bhojpuri synthesiser failed.")
                return None
        from ..piper_tts import PiperSpeaker

        piper = PiperSpeaker(lang="hi")
        if not piper.available():
            return None
        return piper.synthesize_wav(text)

    def speak(self, text: str) -> tuple[bytes | None, str]:
        """(wav bytes or None, label). The label is the honesty."""
        if self.real_voice_path and os.path.isfile(self.real_voice_path):
            # A real Bhojpuri voice file, when one exists. Today no
            # such file is verified to exist anywhere — this branch
            # is the unblock path, not a live one.
            log.warning(
                "Real Bhojpuri voice file configured at %s but no "
                "verified playback path exists for it yet.",
                self.real_voice_path,
            )
            self.last_label = "real-bhojpuri-unverified"
            return None, self.last_label
        cloud = os.environ.get("PETER_BHOJPURI_CLOUD", "").strip().lower()
        cloud_key = os.environ.get("PETER_BHOJPURI_CLOUD_KEY", "").strip()
        if cloud == "panini" and cloud_key:
            # Opt-in cloud voice. No key is stored here and no call
            # is made without the user's explicit opt-in + key; the
            # network call itself is Phase 7 work (integrations),
            # not a silent default.
            self.last_label = "cloud-panini-opt-in"
            log.info("Cloud Bhojpuri (Panini) opted in, but no cloud "
                     "TTS call is implemented in this phase.")
            return None, self.last_label
        wav = self._hindi_voice_wav(text)
        self.last_label = "fallback-hindi-voice" if wav else "none"
        return wav, self.last_label
