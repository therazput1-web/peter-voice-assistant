"""Custom wake words + voice profiles (PETER 4.0, Phase 7 — 3H.65).

Two separate ideas, kept separate on purpose:

**Custom wake words.** A user may register a new wake phrase (e.g.
"Hey Peter" is the shipped one). Registration only *records* the
phrase and its candidate model; the word SHIPS only when the
candidate clears the Phase 4 ship bars through the retrain harness
(:func:`peter.voice.retrain.evaluate` /
:func:`peter.voice.retrain.passes_thresholds`): TPR >= 0.90,
FAR <= 0.05, "peter pan" confusion < 0.50. A candidate that fails
is recorded ``"rejected"`` with the measured numbers — never
shipped, never silently enabled. Until a candidate ships, the
shipped wake word is the only one that listens.

**Voice profiles.** A profile is a *hint* only: a name, an optional
preferred voice/language, a speaking rate, and a free-form note
(e.g. "Alex prefers short replies"). Voice recognition alone NEVER
authorises a financial or sensitive action — :func:`voice_authorises`
always returns False, and the PIN gate (S5.3 / G12) is the only
authorisation. Profiles change how Peter talks to a recognised
speaker, never what it is allowed to do.

Speaking rate (P4 item 106): ``speech_rate`` is a multiplier on
normal speed (1.0 = normal, >1 faster, <1 slower, clamped to
[0.5, 2.0]) and is passed to Piper as ``length_scale = 1/rate``.
``preferred_voice`` is a Piper ``voice_id`` from
``peter.piper_tts.list_available_voices`` — only an installed voice
file can be selected. On 1 Dec 2026 the only installed voice is
``hi_IN-pratham-medium`` (Hindi, India); no other accent exists
until another voice file is installed.

Both live in the user's profile directory
(``~/.peter/voice-profiles.json``) — never in the repo.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

DEFAULT_PROFILES_PATH = os.path.join(
    os.path.expanduser("~"), ".peter", "voice-profiles.json")

_PHRASE_RE = re.compile(r"^[a-z][a-z ]{1,63}$")
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 _-]{0,63}$")

#: The only wake word that ships until a candidate clears the bars.
SHIPPED_WAKE_WORD = "hey peter"


def profiles_path(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    return Path(os.environ.get("PETER_VOICE_PROFILES_FILE", "")
                or DEFAULT_PROFILES_PATH)


def _load(path=None) -> dict[str, Any]:
    try:
        data = json.loads(profiles_path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"wake_words": [], "profiles": []}
    if not isinstance(data, dict):
        return {"wake_words": [], "profiles": []}
    data.setdefault("wake_words", [])
    data.setdefault("profiles", [])
    return data


def _save(data: dict, path=None) -> None:
    target = profiles_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def voice_authorises(action: str) -> bool:
    """Voice recognition NEVER authorises an action (G12).

    Always False, by design: a voice match is a hint about *who* is
    speaking, not a credential. Financial and sensitive actions need
    the PIN (``peter.pin``), whatever the voice score says.
    """
    return False


# -- custom wake words ------------------------------------------------------

def list_wake_words(path=None) -> list[dict[str, Any]]:
    """Registered wake words (shipped one first, then candidates)."""
    data = _load(path)
    shipped = [w for w in data["wake_words"] if w.get("status") == "shipped"]
    rest = [w for w in data["wake_words"] if w.get("status") != "shipped"]
    return shipped + rest


def active_wake_word(path=None) -> str:
    """The wake word that actually listens (shipped only)."""
    words = list_wake_words(path)
    shipped = [w["phrase"] for w in words if w.get("status") == "shipped"]
    return shipped[0] if shipped else SHIPPED_WAKE_WORD


def register_wake_word(phrase: str, model_path: str | None = None,
                       path=None) -> dict[str, Any]:
    """Register a candidate wake word (status ``"candidate"``).

    Registration is not shipping: the word does nothing until
    :func:`evaluate_wake_word` measures it and it passes the bars.
    """
    phrase = (phrase or "").strip().lower()
    if not _PHRASE_RE.match(phrase):
        raise ValueError(
            "wake word must be lowercase words (e.g. 'hey peter', 'ok peter')")
    data = _load(path)
    if any(w["phrase"] == phrase for w in data["wake_words"]):
        raise ValueError(f"wake word {phrase!r} is already registered")
    entry: dict[str, Any] = {"phrase": phrase, "status": "candidate",
                             "model_path": model_path, "eval": None}
    data["wake_words"].append(entry)
    _save(data, path)
    return entry


def evaluate_wake_word(phrase: str, positives_dir: str, negatives_dir: str,
                       *, model_path: str | None = None, threshold: float = 0.7,
                       path=None) -> dict[str, Any]:
    """Measure a candidate wake word against the Phase 4 ship bars.

    Scores the candidate model on the user's own recordings
    (``positives_dir`` = clips of the wake word, ``negatives_dir`` =
    everything else, including "peter pan" clips) and records the
    verdict: ``"shipped"`` only when every bar passes, otherwise
    ``"rejected"`` with the measured numbers and the failing reasons.
    """
    from .voice import retrain as _retrain

    data = _load(path)
    entry = next((w for w in data["wake_words"] if w["phrase"] == phrase), None)
    if entry is None:
        raise ValueError(f"wake word {phrase!r} is not registered")
    model = model_path or entry.get("model_path") or ""
    if not model:
        raise ValueError(
            "no wake-word model to evaluate: pass --model <onnx file> "
            "(the candidate model for this phrase)")
    scorer = _retrain.OpenWakeWordScorer(model)
    result = _retrain.evaluate(positives_dir, negatives_dir,
                               scorer, threshold=threshold)
    ok, reasons = _retrain.passes_thresholds(result)
    entry["eval"] = result.to_dict()
    entry["status"] = "shipped" if ok else "rejected"
    entry["reasons"] = [] if ok else reasons
    _save(data, path)
    return {"phrase": phrase, "status": entry["status"],
            "eval": entry["eval"], "reasons": entry.get("reasons", [])}


# -- voice profiles -----------------------------------------------------------

def list_profiles(path=None) -> list[dict[str, Any]]:
    """Stored voice profiles (hints only)."""
    return _load(path)["profiles"]


def add_profile(name: str, *, preferred_language: str | None = None,
                note: str = "", path=None,
                speech_rate: float | None = None,
                preferred_voice: str | None = None) -> dict[str, Any]:
    """Add a voice profile (a hint, never an authorisation).

    ``speech_rate`` (default 1.0, clamped to [0.5, 2.0]) is the
    speaking-speed multiplier; ``preferred_voice`` must be an
    installed Piper voice id (see
    ``peter.piper_tts.list_available_voices``) — an accent with no
    voice file cannot be selected and raises ValueError.
    """
    from ..piper_tts import (
        DEFAULT_SPEECH_RATE, clamp_speech_rate, list_available_voices)

    name = (name or "").strip()
    if not _NAME_RE.match(name):
        raise ValueError("profile name must start with a letter")
    if preferred_language is not None and preferred_language not in ("hi", "en", "bho"):
        raise ValueError("preferred_language must be hi, en or bho")
    rate = (DEFAULT_SPEECH_RATE if speech_rate is None
            else clamp_speech_rate(speech_rate))
    voice_id = None
    if preferred_voice is not None:
        installed = {v["voice_id"] for v in list_available_voices()}
        if preferred_voice not in installed:
            raise ValueError(
                f"voice {preferred_voice!r} is not installed; installed "
                f"voices: {sorted(installed) or ['none']}")
        voice_id = preferred_voice
    data = _load(path)
    if any(p["name"].lower() == name.lower() for p in data["profiles"]):
        raise ValueError(f"voice profile {name!r} already exists")
    entry = {"name": name, "preferred_language": preferred_language,
             "note": note, "speech_rate": rate,
             "preferred_voice": voice_id}
    data["profiles"].append(entry)
    _save(data, path)
    return entry


def set_speech_rate(name: str, speech_rate: float, path=None) -> dict[str, Any]:
    """Change a profile's speaking rate (clamped to [0.5, 2.0])."""
    from ..piper_tts import clamp_speech_rate

    data = _load(path)
    entry = next((p for p in data["profiles"]
                  if p["name"].lower() == name.lower()), None)
    if entry is None:
        raise ValueError(f"voice profile {name!r} does not exist")
    entry["speech_rate"] = clamp_speech_rate(speech_rate)
    _save(data, path)
    return entry


def get_speech_rate(name: str, path=None) -> float:
    """A profile's speaking rate (1.0 when unset or unknown)."""
    from ..piper_tts import DEFAULT_SPEECH_RATE, clamp_speech_rate

    data = _load(path)
    entry = next((p for p in data["profiles"]
                  if p["name"].lower() == name.lower()), None)
    if entry is None:
        return DEFAULT_SPEECH_RATE
    return clamp_speech_rate(entry.get("speech_rate", DEFAULT_SPEECH_RATE))


def set_preferred_voice(name: str, voice_id: str, path=None) -> dict[str, Any]:
    """Change a profile's Piper voice (must be installed)."""
    from ..piper_tts import list_available_voices

    installed = {v["voice_id"] for v in list_available_voices()}
    if voice_id not in installed:
        raise ValueError(
            f"voice {voice_id!r} is not installed; installed voices: "
            f"{sorted(installed) or ['none']}")
    data = _load(path)
    entry = next((p for p in data["profiles"]
                  if p["name"].lower() == name.lower()), None)
    if entry is None:
        raise ValueError(f"voice profile {name!r} does not exist")
    entry["preferred_voice"] = voice_id
    _save(data, path)
    return entry


def delete_profile(name: str, path=None) -> bool:
    """Delete a voice profile; False when absent."""
    data = _load(path)
    before = len(data["profiles"])
    data["profiles"] = [p for p in data["profiles"]
                        if p["name"].lower() != name.lower()]
    if len(data["profiles"]) == before:
        return False
    _save(data, path)
    return True
