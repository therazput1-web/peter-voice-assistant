"""Moved verbatim from android/peter_android.py (Phase 7.1).

Extracted with extract.py (AST source segments); behaviour
unchanged. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations

import json
from pa_config import VOICEPRINT_EMBEDDING_DIM, VOICEPRINT_ENROLL_SAMPLES



def next_voice_index(current: int, total: int) -> int | None:
    """Next voice index when cycling voices. None when there are none."""
    if total <= 0:
        return None
    return (current + 1) % total


def load_voiceprint(path: str) -> dict | None:
    """Stored enrollment ({"embedding": [...], ...}) or None."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    embedding = data.get("embedding")
    if not isinstance(embedding, list) or len(embedding) != VOICEPRINT_EMBEDDING_DIM:
        return None
    return data


def save_voiceprint(path: str, embedding, samples: int = VOICEPRINT_ENROLL_SAMPLES) -> bool:
    """Store an enrollment embedding (numbers only, no audio)."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {"embedding": [float(v) for v in embedding], "samples": int(samples)},
                f,
            )
        return True
    except OSError:
        return False


def _check_speaker(ctx) -> bool:
    """The voice check gate (True when no voiceprint is enrolled).

    A handler context without a speaker check (e.g. FakeCtx in tests)
    is treated as "no voiceprint enrolled" and allowed through.
    """
    check = getattr(ctx, "check_speaker", None)
    return check() if callable(check) else True
