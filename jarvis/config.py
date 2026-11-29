"""Configuration loading for JARVIS.

Looks for ``config.json`` next to the project root, then applies
``JARVIS_*`` environment variable overrides. Never put secrets in here.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

DEFAULTS = {
    "user_name": "Alex",
    "assistant_name": "JARVIS",
    "voice_rate": 175,
    "language": "en-IN",
    "default_city": "Example City",
}

_ENV_MAP = {
    "JARVIS_USER_NAME": "user_name",
    "JARVIS_ASSISTANT_NAME": "assistant_name",
    "JARVIS_VOICE_RATE": "voice_rate",
    "JARVIS_LANGUAGE": "language",
    "JARVIS_DEFAULT_CITY": "default_city",
}


@dataclass
class Config:
    user_name: str = "Alex"
    assistant_name: str = "JARVIS"
    voice_rate: int = 175
    language: str = "en-IN"
    default_city: str = "Example City"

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
                data[cfg_key] = value
        return cls(**{key: data[key] for key in DEFAULTS})
