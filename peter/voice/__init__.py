"""On-device voice helpers (PETER 4.0, Phase 4 prep).

This package holds groundwork for the voice phase: wake-word retraining
evaluation, streaming-STT notes and TTS research. Nothing here claims a
model or voice works until it has been measured — see ``docs/voice/``.

The retrain harness is imported lazily (``__getattr__``) so that
``python -m peter.voice.retrain`` does not import the module twice
once as part of the package, once as ``__main__``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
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
    "evaluate",
    "passes_thresholds",
]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from peter.voice import retrain as _retrain

        return getattr(_retrain, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
