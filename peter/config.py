"""Configuration loading for Peter.

Looks for ``config.json`` next to the project root, then applies
``Peter_*`` environment variable overrides. Never put secrets in here.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

DEFAULTS = {
    "user_name": "Alex",
    "assistant_name": "Peter",
    "voice_rate": 175,
    "language": "en-IN",
    "default_city": "Example City",
    "vad_enabled": True,
    "offline": False,
    "gemini_enabled": False,
    "tts_engine": "auto",
    "battery_saver": False,
}

_ENV_MAP = {
    "PETER_USER_NAME": "user_name",
    "PETER_ASSISTANT_NAME": "assistant_name",
    "PETER_VOICE_RATE": "voice_rate",
    "PETER_LANGUAGE": "language",
    "PETER_DEFAULT_CITY": "default_city",
    "PETER_VAD": "vad_enabled",
    "PETER_OFFLINE": "offline",
    "PETER_GEMINI": "gemini_enabled",
    "PETER_TTS_ENGINE": "tts_engine",
    "PETER_BATTERY_SAVER": "battery_saver",
}

_BOOL_KEYS = {"vad_enabled", "offline", "gemini_enabled", "battery_saver"}


@dataclass
class Config:
    user_name: str = "Alex"
    assistant_name: str = "Peter"
    voice_rate: int = 175
    language: str = "en-IN"
    default_city: str = "Example City"
    vad_enabled: bool = True
    offline: bool = False
    gemini_enabled: bool = False
    # TTS engine preference: "auto" (pyttsx3, then fallbacks) or "piper"
    # (natural Hindi voice, needs the one-time voice model download).
    tts_engine: str = "auto"
    # Speech-recognition language override (Bhojpuri replies use the
    # Hindi recogniser). Empty means "same as language".
    recognition_language: str = ""
    # Battery saver (v3.4.0): wake word off, nudges off, short replies.
    battery_saver: bool = False

    @classmethod
    def load(cls, path: str | None = None) -> "Config":
        data = dict(DEFAULTS)
        if path and os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data.update(json.load(f))
        for env_key, cfg_key in _ENV_MAP.items():
            if env_key in os.environ:
                value = os.environ[env_key]
                if cfg_key == "voice_rate":
                    value = int(value)
                elif cfg_key in _BOOL_KEYS:
                    value = str(value).strip().lower() in ("1", "true", "yes", "on")
                data[cfg_key] = value
        return cls(**{key: data[key] for key in DEFAULTS})
