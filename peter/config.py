"""Configuration loading for Peter.

Resolution order (first file that exists wins):

1. An explicit ``--config`` path, when given.
2. ``~/.peter/profile/config.json`` — the user's own local profile
   (``PETER_PROFILE_DIR`` overrides the location). Never in the repo.
3. ``config.json`` next to the project root — a local file, kept for
   backwards compatibility. Gitignored, never pushed.
4. ``config.example.json`` — the shipped template (placeholders only).

Then ``Peter_*`` environment variable overrides apply. Never put
secrets in here.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

from .knowledge import profile_dir

CONFIG_FILENAME = "config.json"
CONFIG_EXAMPLE_FILENAME = "config.example.json"

DEFAULTS = {
    "user_name": "",
    "assistant_name": "Peter",
    "voice_rate": 175,
    "language": "en-IN",
    "default_city": "",
    "vad_enabled": True,
    "offline": False,
    "gemini_enabled": False,
    "tts_engine": "auto",
    "battery_saver": False,
    # On-device LLM brain (v3.5.0): on by default when a model is
    # downloaded; a missing model just means the LLM step is skipped.
    "llm_enabled": True,
    # Folder for the second brain's own files ("" = ~/peter-files/).
    "peter_files_dir": "",
    # Voice Intelligence (Phase 4): STT engine preference — "auto"
    # (sherpa IndicConformer when its model is present, else Vosk),
    # "sherpa", "vosk" or "sravaani" (streaming candidate, not default).
    "stt_engine": "auto",
    # No-wake-word continuation after a reply (3C.14): OPT-IN ONLY.
    # False by default — the microphone is never left open unless
    # the user explicitly enables this.
    "voice_continuation": False,
    # Second-stage wake-word verification (V3.1): after the model
    # fires, require real speech in the next ~2 s before waking.
    "wake_verify": True,
    # Update check on startup (Phase 8, 2F.34): off by default — an
    # update check is a network call, so it only runs when the user
    # turns it on (or passes --check-update). Check-only, never installs.
    "update_check_on_startup": False,
    # Piper speaking-speed multiplier (P4 item 106): 1.0 = normal,
    # 0.5–2.0 (clamped by PiperSpeaker). Only the Piper path uses it;
    # pyttsx3 keeps using voice_rate above.
    "speech_rate": 1.0,
    # PIN hash (Phase 5.0, 6.2): the salted Argon2id/scrypt hash from
    # ``peter.pin.hash_pin`` — NEVER a plaintext PIN, and never set
    # from an environment variable (no _ENV_MAP entry on purpose).
    # Empty means no PIN is set up, and the PIN gate then FAILS
    # CLOSED for sensitive tools instead of letting them through.
    # Lives only in the local profile / local config.json (both
    # gitignored, never pushed); config.example.json must never
    # carry a value for it.
    "pin_hash": "",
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
    "PETER_LLM": "llm_enabled",
    "PETER_FILES_DIR": "peter_files_dir",
    "PETER_STT_ENGINE": "stt_engine",
    "PETER_VOICE_CONTINUATION": "voice_continuation",
    "PETER_WAKE_VERIFY": "wake_verify",
    "PETER_UPDATE_CHECK": "update_check_on_startup",
    "PETER_SPEECH_RATE": "speech_rate",
}

_BOOL_KEYS = {"vad_enabled", "offline", "gemini_enabled", "battery_saver",
              "llm_enabled", "voice_continuation", "wake_verify",
              "update_check_on_startup"}


@dataclass
class Config:
    user_name: str = ""
    assistant_name: str = "Peter"
    voice_rate: int = 175
    language: str = "en-IN"
    default_city: str = ""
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
    # On-device LLM brain (v3.5.0): free-form questions reach the local
    # model when one is downloaded; a missing model skips that step.
    llm_enabled: bool = True
    # Second-brain folder ("": ~/peter-files/ on this device).
    peter_files_dir: str = ""
    # Voice Intelligence (Phase 4): see DEFAULTS.
    stt_engine: str = "auto"
    voice_continuation: bool = False
    wake_verify: bool = True
    # Update check on startup (Phase 8, 2F.34): off by default.
    update_check_on_startup: bool = False
    # Piper speaking-speed multiplier (P4 item 106): 1.0 = normal.
    speech_rate: float = 1.0
    # Salted PIN hash (``peter.pin.hash_pin`` output, or a legacy
    # SHA-256 hash still accepted by ``verify_pin``). Empty = no PIN
    # set up; the PIN gate fails closed in that state.
    pin_hash: str = ""

    @property
    def display_name(self) -> str:
        """Name used in spoken greetings ("friend" until setup runs)."""
        return self.user_name.strip() or "friend"






    def validate(self) -> list[str]:
        """Validate the loaded config; returns a list of problems.

        Raises :class:`peter.errors.ConfigError` on the first fatal
        problem (a value Peter cannot run with); non-fatal problems
        are returned as warnings.
        """
        from .errors import ConfigError

        problems: list[str] = []
        if self.voice_rate < 50 or self.voice_rate > 400:
            raise ConfigError(
                f"voice_rate must be 50-400, got {self.voice_rate}")
        if self.speech_rate < 0.5 or self.speech_rate > 2.0:
            raise ConfigError(
                f"speech_rate must be 0.5-2.0, got {self.speech_rate}")
        if self.language not in ("en-IN", "hi-IN", "bho-IN", "en", "hi", "bho"):
            raise ConfigError(f"unsupported language: {self.language!r}")
        if self.tts_engine not in ("auto", "piper"):
            raise ConfigError(f"unsupported tts_engine: {self.tts_engine!r}")
        if self.stt_engine not in ("auto", "sherpa", "vosk", "sravaani"):
            raise ConfigError(f"unsupported stt_engine: {self.stt_engine!r}")
        if self.user_name and len(self.user_name) > 100:
            problems.append("user_name is unusually long")
        return problems

    @staticmethod
    def resolve_config_path(
        explicit: str | None = None, project_root: str | None = None
    ) -> str | None:
        """First existing config file in the resolution order (None if none).

        An explicit path wins even over the local profile; a missing
        explicit path falls through to the profile, not to defaults.
        """
        if explicit and os.path.exists(explicit):
            return explicit
        profile_path = os.path.join(profile_dir(), CONFIG_FILENAME)
        if os.path.exists(profile_path):
            return profile_path
        if project_root:
            repo_path = os.path.join(project_root, CONFIG_FILENAME)
            if os.path.exists(repo_path):
                return repo_path
            example_path = os.path.join(project_root, CONFIG_EXAMPLE_FILENAME)
            if os.path.exists(example_path):
                return example_path
        return None

    @classmethod
    def load(cls, path: str | None = None, project_root: str | None = None) -> "Config":
        """Load config: ``path`` if given, else the resolved profile path.

        ``project_root`` is used only when ``path`` is None (or points
        at a missing file) to find the repo ``config.json`` /
        ``config.example.json`` fallback. Callers that pass an explicit
        ``--config`` path keep the old behaviour exactly.
        """
        data: dict[str, Any] = dict(DEFAULTS)
        resolved = path if path else cls.resolve_config_path(None, project_root)
        if resolved and os.path.exists(resolved):
            with open(resolved, "r", encoding="utf-8") as f:
                data.update(json.load(f))
        for env_key, cfg_key in _ENV_MAP.items():
            if env_key in os.environ:
                value: Any = os.environ[env_key]
                if cfg_key == "voice_rate":
                    value = int(value)
                elif cfg_key == "speech_rate":
                    value = float(value)
                elif cfg_key in _BOOL_KEYS:
                    value = str(value).strip().lower() in ("1", "true", "yes", "on")
                data[cfg_key] = value
        config = cls(**{key: data[key] for key in DEFAULTS})
        config.validate()
        return config


def persist_pin_hash(
    stored: str, project_root: str | None = None, path: str | None = None
) -> str | None:
    """Persist a PIN *hash* to the local config file (Phase 5.0, 6.2).

    ``stored`` must already be a ``hash_pin`` output (or a legacy
    SHA-256 hash); a plaintext PIN must never be passed here — the
    function cannot tell one from a legacy hash, so callers must
    only pass hashes. Writes only the ``pin_hash`` key into the
    resolved config file (profile config first, else the repo-local
    ``config.json``), preserving every other key, and sets mode
    0600 on the file. Returns the path written, or None when the
    write failed. Never logs the hash.
    """
    target = path or Config.resolve_config_path(None, project_root)
    if target is None:
        target = os.path.join(profile_dir(), CONFIG_FILENAME)
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
    except OSError:
        return None
    data: dict = {}
    try:
        with open(target, encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, ValueError):
        data = {}
    if stored:
        data["pin_hash"] = stored
    else:
        data.pop("pin_hash", None)
    try:
        with open(target, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    except OSError:
        return None
    return target
