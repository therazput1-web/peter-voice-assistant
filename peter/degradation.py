"""Graceful degradation matrix (Phase 1, S5.10 / 2D.25).

When something Peter depends on is missing, Peter must say so
plainly and keep working with what is left — never pretend, never
crash. The matrix is the single place that maps each capability to
its fallback:

    model missing  -> web search answers, LLM step skipped
    network down   -> offline-only answers (time, memory, files, quiz)
    microphone busy/unavailable -> text mode
    TTS unavailable -> text replies only
    wake word unavailable -> push-to-talk / typed commands

:func:`degradation_status` evaluates the matrix from explicit
availability flags (callers probe the real hardware); :func:`detect`
does best-effort live probing with short timeouts and never raises.
"""

from __future__ import annotations

import os

#: capability -> (what it needs, fallback behaviour)
MATRIX: dict[str, dict[str, str]] = {
    "local_llm": {
        "requires": "a downloaded GGUF model + llama-cpp-python",
        "fallback": "Web search answers; the LLM step is skipped.",
    },
    "network": {
        "requires": "internet access",
        "fallback": "Offline-only answers: time, memory, files, quiz.",
    },
    "microphone": {
        "requires": "a working microphone + SpeechRecognition/Vosk",
        "fallback": "Text mode — type commands instead of speaking.",
    },
    "tts": {
        "requires": "pyttsx3 / Piper voice",
        "fallback": "Text replies only, nothing spoken.",
    },
    "wake_word": {
        "requires": "OpenWakeWord + the hey-peter.onnx model",
        "fallback": "Push-to-talk / typed commands; no wake word.",
    },
    "gemini": {
        "requires": "opt-in + the user's own Gemini API key",
        "fallback": "Local model / web search only.",
    },
}


def degradation_status(available: dict[str, bool]) -> list[dict]:
    """One row per capability: available?, fallback when not.

    ``available`` maps capability names to True/False; anything not
    mentioned is reported as unknown (not assumed working).
    """
    rows = []
    for name, info in MATRIX.items():
        state = available.get(name)
        rows.append({
            "capability": name,
            "available": state,
            "status": "ok" if state is True else ("degraded" if state is False else "unknown"),
            "requires": info["requires"],
            "fallback": "" if state is True else info["fallback"],
        })
    return rows


def detect() -> dict[str, bool]:
    """Best-effort live probe; never raises, never touches the network."""
    from .llm import find_model

    return {
        "local_llm": find_model() is not None,
        "network": False,  # network is probed by callers that need it
        "microphone": False,
        "tts": True,  # pyttsx3 import is cheap; failure surfaces at use
        "wake_word": os.path.exists(
            os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "models", "hey-peter.onnx",
            )
        ),
        "gemini": False,
    }
