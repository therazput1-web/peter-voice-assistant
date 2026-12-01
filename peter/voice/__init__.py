"""On-device voice helpers (PETER 4.0, Phase 4).

Wake-word retraining evaluation, streaming STT, streaming TTS,
barge-in, VAD endpointing, multilingual support, the voice pipeline
and speaker authentication. Nothing here claims a model or voice
works until it has been measured — see ``docs/voice/``.

Imports are lazy (``__getattr__``) so that importing ``peter.voice``
loads no model and no heavy dependency; each submodule imports its
own optional packages (sherpa-onnx, openwakeword, piper) on use.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from peter.voice import auth as auth
    from peter.voice import bargein as bargein
    from peter.voice import bhojpuri as bhojpuri
    from peter.voice import endpointing as endpointing
    from peter.voice import languages as languages
    from peter.voice import latency as latency
    from peter.voice import pipeline as pipeline
    from peter.voice import retrain as retrain
    from peter.voice import stt as stt
    from peter.voice import tts as tts
    from peter.voice import verifier as verifier
    from peter.voice.retrain import (
        SHIP_FAR_MAX,
        SHIP_PETER_PAN_FAR_MAX,
        SHIP_TPR_MIN,
        evaluate,
        passes_thresholds,
    )

__all__ = [
    "SHIP_FAR_MAX",
    "SHIP_PETER_PAN_FAR_MAX",
    "SHIP_TPR_MIN",
    "auth",
    "bargein",
    "bhojpuri",
    "endpointing",
    "evaluate",
    "languages",
    "latency",
    "passes_thresholds",
    "pipeline",
    "retrain",
    "stt",
    "tts",
    "verifier",
]

_LAZY_MODULES = {
    "auth", "bargein", "bhojpuri", "endpointing", "languages",
    "latency", "pipeline", "retrain", "stt", "tts", "verifier",
}


def __getattr__(name: str) -> Any:
    if name in _LAZY_MODULES:
        import importlib

        return importlib.import_module(f"peter.voice.{name}")
    if name in ("SHIP_FAR_MAX", "SHIP_PETER_PAN_FAR_MAX", "SHIP_TPR_MIN",
                "evaluate", "passes_thresholds"):
        from peter.voice import retrain as _retrain

        return getattr(_retrain, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
