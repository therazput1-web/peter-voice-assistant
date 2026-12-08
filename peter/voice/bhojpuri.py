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

Re-checked 1 Dec 2026 (PETER 4.1, P4 item 95) — MMS-TTS Bhojpuri
is STILL gated (HTTP 401 from the Hugging Face API, same as
1 Dec morning), and no Piper ``bho`` voice exists anywhere in the
official Piper voice set. New downloadable leads found that day —
all UNVERIFIED, none downloaded, none listened to by a fluent
speaker, so the item stays MISSING:

* ``Harshil748/VoiceAPI-Models`` (MIT, gated: false): VITS
  checkpoints ``bho_male/checkpoint_200000.pth`` and
  ``bho_female/checkpoint_340000.pth`` + ``config.json`` each.
  Most concrete lead (a real downloadable Bhojpuri checkpoint),
  but per-file sizes were not checked, the repo carries a
  Hugging Face "files scanned as suspicious" flag (18 files),
  and nothing about quality is known. Needs a size check, a
  sandboxed download, and a fluent-speaker listening test before
  anything ships. Reported to the coordinator, NOT downloaded.
* ``Vpedux-Vardan/bhojpuri-f5-tts-v2``: F5-TTS DiT, 1.35 GB
  ``model.pt`` (Apache 2.0), needs torch + f5-tts + vocos and a
  reference recording; 41 downloads last month. GPU-class model,
  not phone-ready, quality unverified.
* ``gentleman101/bhojpuri-f5-tts``: IndicF5 LoRA on 9.4 h of the
  SYSPIN Bhojpuri corpus; the author states plainly that no
  native-speaker listening evaluation has been done yet.
* ``SYSPIN/tts-hifigan-BhojpuriMale``: a 55.8 MB HiFi-GAN vocoder
  checkpoint only — not a complete TTS system.
* ``vikash06/bhojpuri_tts``: SpeechT5 fine-tune, 578 MB, still
  "training in progress", unevaluated.
* ``twomuchlabs/sarvavox-bhojpuri-v1``: model card only — "Model
  weights and checkpoints are not publicly distributed."
* ``hik63382/TTS-Multi_language_High_Quality`` (OmniVoice, Qwen3):
  claims Bhojpuri among 600+ languages, but it is a large
  zero-shot cloning model, not a downloadable Bhojpuri voice,
  and the claim is unverified here.

Unblock path, unchanged: a downloadable Bhojpuri checkpoint that
a fluent Bhojpuri speaker has judged on real sentences. The
Harshil748 VITS checkpoints are the first lead worth that test.

PETER 6.0 Phase 3 (8 Dec 2026) — the Harshil748 lead is now
VERIFIED SYNTHESISING, still NOT listening-verified. Both
checkpoints were downloaded to ``~/.peter/models/bhojpuri-vits/``
(female 997,764,677 bytes, male 997,766,981 bytes — exact sizes,
SHA-256 recorded in ``docs/multilingual.md`` §5), load cleanly
with torch, and synthesise real Bhojpuri audio through Coqui TTS
0.27.0 (CPU): 5/5 everyday sentences per voice, 1.5–2.5 s each,
RMS 3,900–5,800, speech-band energy 0.72–0.97, and the Hindi
Vosk model recovers the words back — including one full Bhojpuri
sentence verbatim ("कल हमार परीक्षा बा", female voice). Female
mean F0 ~230–251 Hz, male ~156–193 Hz: two distinct voices.
What is still NOT verified: no fluent Bhojpuri speaker has
listened to any of it. The listening check stays open (owner:
user recruits), so the item stays MISSING as a *verified* voice
and ``bhojpuri_tts_status()["real_bhojpuri_voice"]`` stays False.

OPT-IN WIRING (this module, default OFF): set
``PETER_BHOJPURI_VITS_MODEL`` to a checkpoint ``.pth`` and
``PETER_BHOJPURI_VITS_CONFIG`` to its ``config.json`` and
:meth:`BhojpuriSpeaker.speak` uses the VITS voice (label
``"real-bhojpuri-vits"``). ``PETER_BHOJPURI_VOICE`` pointing at a
``.pth`` file works too (config from the env var, else a sibling
``config.json``). Anything missing — files, config, or the
``coqui_tts`` package — falls back to the labelled Hindi voice,
never to silence and never to a fake "real" label. This is a
LAPTOP-ONLY path: Coqui TTS + torch is ~4 GB of dependencies and
each checkpoint is ~1 GB — it cannot ship on the phone, and the
phone keeps the Piper Hindi fallback. The female checkpoint
verified marginally better in the round-trip (one exact sentence
recovered vs none for male), so it is the recommended one; the
wiring itself takes whichever checkpoint the variables point at.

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
import tempfile
from typing import Any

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

#: Downloadable Bhojpuri TTS leads found 1 Dec 2026 (PETER 4.1).
#: Every entry is UNVERIFIED — found by web search, never
#: downloaded, never listened to. The item stays MISSING until one
#: of them passes a fluent-speaker listening test.
BHOJPURI_RESEARCH_2026_12_01 = (
    "Harshil748/VoiceAPI-Models bho_male/bho_female VITS checkpoints "
    "(most concrete lead; sizes unchecked, repo flagged suspicious); "
    "Vpedux-Vardan/bhojpuri-f5-tts-v2 (1.35 GB F5-TTS, GPU-class); "
    "gentleman101/bhojpuri-f5-tts (IndicF5 LoRA, no listening eval); "
    "SYSPIN/tts-hifigan-BhojpuriMale (vocoder only); "
    "vikash06/bhojpuri_tts (SpeechT5, training in progress); "
    "twomuchlabs/sarvavox-bhojpuri-v1 (docs only, no weights); "
    "no Piper bho voice exists."
)


#: Optional VITS voice (PETER 6.0 Phase 3, verified synthesising
#: 8 Dec 2026 — see the module docstring). Default OFF: both env
#: vars unset means the Hindi fallback, exactly as before.
#: ``PETER_BHOJPURI_VITS_MODEL`` is a Coqui TTS VITS checkpoint
#: (``.pth``); ``PETER_BHOJPURI_VITS_CONFIG`` is its ``config.json``.
#: ``PETER_BHOJPURI_VOICE`` pointing at a ``.pth`` file also works
#: as the model path (config from the env var, else a sibling
#: ``config.json`` next to the checkpoint).
VITS_MODEL_ENV = "PETER_BHOJPURI_VITS_MODEL"
VITS_CONFIG_ENV = "PETER_BHOJPURI_VITS_CONFIG"

#: What "verified" means for the VITS voice. Synthesis was verified
#: 8 Dec 2026 (10/10 sentences, audio stats, STT round-trip — see
#: docs/multilingual.md §5). The fluent-speaker LISTENING check is
#: still open, so the voice is never reported as fully verified.
VITS_LISTENING_VERIFIED = False


def resolve_vits_paths(real_voice_path: str = "") -> tuple[str, str] | None:
    """(checkpoint, config) for the optional VITS voice, or None.

    None means "not configured" — a var unset, or a named file
    absent. Callers fall back to the Hindi voice on None; they must
    never treat None as an error worth surfacing to the user.
    """
    model = os.environ.get(VITS_MODEL_ENV, "").strip()
    if not model and real_voice_path.endswith(".pth"):
        model = real_voice_path
    config = os.environ.get(VITS_CONFIG_ENV, "").strip()
    if not config and model:
        sibling = os.path.join(os.path.dirname(model), "config.json")
        if os.path.isfile(sibling):
            config = sibling
    if model and config and os.path.isfile(model) and os.path.isfile(config):
        return model, config
    return None


def bhojpuri_tts_status() -> dict:
    """The checkable truth about Bhojpuri TTS right now."""
    cloud = os.environ.get("PETER_BHOJPURI_CLOUD", "").strip().lower()
    cloud_key = os.environ.get("PETER_BHOJPURI_CLOUD_KEY", "").strip()
    vits = resolve_vits_paths(
        os.environ.get("PETER_BHOJPURI_VOICE", "").strip())
    return {
        "real_bhojpuri_voice": False,
        "mms_tts_bho": MMS_BHO_STATUS,
        "mms_bho_last_check": MMS_BHO_LAST_CHECK,
        "mms_bho_unblock": MMS_BHO_UNBLOCK,
        "piper_bhojpuri_voice": False,
        "espeak_bhojpuri_voice": False,
        "fallback": "hindi-voice (labelled)",
        "fallback_disclosure": FALLBACK_DISCLOSURE,
        "research_2026_12_01": BHOJPURI_RESEARCH_2026_12_01,
        "cloud_opt_in": cloud == "panini" and bool(cloud_key),
        "cloud_provider": cloud or None,
        # Optional VITS voice (Phase 3): synthesis verified, listening
        # NOT verified — so "real_bhojpuri_voice" above stays False.
        "vits_voice_configured": vits is not None,
        "vits_model": vits[0] if vits else None,
        "vits_config": vits[1] if vits else None,
        "vits_synthesis_verified": "2026-12-08 (10/10 sentences, "
                                   "see docs/multilingual.md §5)",
        "vits_listening_verified": VITS_LISTENING_VERIFIED,
        "vits_note": "Optional laptop-only Coqui TTS VITS voice "
                     "(Harshil748 checkpoints); needs Coqui TTS + "
                     "torch and a ~1 GB checkpoint — NOT "
                     "phone-shippable. Set PETER_BHOJPURI_VITS_MODEL "
                     "+ PETER_BHOJPURI_VITS_CONFIG to opt in.",
    }


class BhojpuriSpeaker:
    """Speak Bhojpuri text — real voice when one exists, labelled fallback otherwise.

    ``synthesize_fn`` is ``text -> wav bytes | None`` (the Hindi Piper
    voice by default). :meth:`speak` returns ``(wav, label)`` where
    ``label`` is one of:

    * ``"real-bhojpuri-vits"`` — the optional Coqui TTS VITS voice,
      only when ``PETER_BHOJPURI_VITS_MODEL`` + ``..._CONFIG`` point
      at real files (or ``PETER_BHOJPURI_VOICE`` at a ``.pth``) and
      the ``coqui_tts`` package is importable. Synthesis verified
      8 Dec 2026; the fluent-speaker LISTENING check is still open,
      so the label means "Bhojpuri-trained VITS model", not
      "listening-verified".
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
        #: Lazily built Coqui TTS instance (loading a ~1 GB VITS
        #: checkpoint takes seconds — build once, reuse). None until
        #: the VITS path is actually used. Typed Any: Coqui TTS is an
        #: optional heavy dependency with no stubs guaranteed.
        self._vits_tts: Any = None

    def _vits_wav(self, text: str) -> bytes | None:
        """Bhojpuri words through the optional VITS voice.

        Returns None on ANY failure (missing package, bad files,
        synthesis error) — the caller falls back to the Hindi voice.
        The Coqui TTS import is lazy and local: importing it at
        module load would drag torch into every Peter process, and
        the package is not installed on the phone at all.
        """
        paths = resolve_vits_paths(self.real_voice_path)
        if paths is None:
            return None
        model_path, config_path = paths
        try:
            if self._vits_tts is None:
                from TTS.api import TTS

                self._vits_tts = TTS(
                    model_path=model_path, config_path=config_path,
                    gpu=False)
            with tempfile.NamedTemporaryFile(
                    suffix=".wav", delete=False) as tmp:
                out_path = tmp.name
            try:
                self._vits_tts.tts_to_file(text=text, file_path=out_path)
                with open(out_path, "rb") as handle:
                    return handle.read()
            finally:
                try:
                    os.unlink(out_path)
                except OSError:
                    pass
        except Exception:  # noqa: BLE001 - DELIBERATE broad: ANY VITS failure means "fall back", never crash the reply
            log.exception(
                "Bhojpuri VITS voice failed; falling back to Hindi voice.")
            self._vits_tts = None
            return None

    def _hindi_voice_wav(self, text: str) -> bytes | None:
        """Bhojpuri words through the Hindi voice (the fallback)."""
        if self._synthesize_fn is not None:
            try:
                return self._synthesize_fn(text)
            except Exception:  # noqa: BLE001 - DELIBERATE broad: the synthesiser is injected; ANY injected failure means "no audio"
                log.exception("Injected Bhojpuri synthesiser failed.")
                return None
        from ..piper_tts import PiperSpeaker

        piper = PiperSpeaker(lang="hi")
        if not piper.available():
            return None
        return piper.synthesize_wav(text)

    def speak(self, text: str) -> tuple[bytes | None, str]:
        """(wav bytes or None, label). The label is the honesty."""
        wav = self._vits_wav(text)
        if wav:
            self.last_label = "real-bhojpuri-vits"
            return wav, self.last_label
        if self.real_voice_path and os.path.isfile(self.real_voice_path):
            # A real Bhojpuri voice file, when one exists. Today no
            # such file is verified to exist anywhere — this branch
            # is the unblock path, not a live one. (A ``.pth`` file
            # is handled above by the VITS path; anything else lands
            # here.)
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
