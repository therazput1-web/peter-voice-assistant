"""AI model selector (PETER 4.0, Phase 7 — 3H.61).

The user picks which model answers: the local on-device model
(default, always available when downloaded) or a cloud provider —
but only through the Phase 2 opt-in gate (:func:`peter.brain.cloud_allowed`):
cloud needs the user's explicit opt-in AND their own key, and is
never the default. Selecting a cloud provider without the gate
simply refuses, with the reason.

Selection is stored in the user's profile directory
(``~/.peter/model-selection.json``): ``{"provider": "local",
"model": "qwen2.5-1.5b-instruct-q4_k_m.gguf"}``. Local models are
the ``.gguf`` files in ``~/.peter/models/``; when none is downloaded
the selector says so instead of inventing a model name.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .brain import cloud_allowed, cloud_block_reason

DEFAULT_SELECTION_PATH = os.path.join(
    os.path.expanduser("~"), ".peter", "model-selection.json")
DEFAULT_MODELS_DIR = os.path.join(
    os.path.expanduser("~"), ".peter", "models")

#: Local models Peter knows by file name (the on-device Qwen line).
KNOWN_LOCAL_MODELS = (
    "qwen2.5-1.5b-instruct-q4_k_m.gguf",
    "qwen2.5-0.5b-instruct-q4_k_m.gguf",
)
#: Cloud providers behind the opt-in gate (adapters in peter.providers).
CLOUD_PROVIDERS = ("gemini",)


def models_dir(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    return Path(os.environ.get("PETER_MODELS_DIR", "") or DEFAULT_MODELS_DIR)


def selection_path(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    return Path(os.environ.get("PETER_MODEL_SELECTION_FILE", "")
                or DEFAULT_SELECTION_PATH)


def list_local_models(directory: str | Path | None = None) -> list[dict[str, Any]]:
    """Downloaded ``.gguf`` models in the models directory."""
    target = models_dir(directory)
    if not target.is_dir():
        return []
    found = []
    for path in sorted(target.glob("*.gguf")):
        found.append({"name": path.name, "path": str(path),
                      "size_mb": round(path.stat().st_size / 1_000_000, 1),
                      "known": path.name in KNOWN_LOCAL_MODELS})
    return found


def available_providers(config=None, project_root: str | None = None) -> list[dict[str, Any]]:
    """Providers the user can select right now (local always; cloud gated)."""
    providers = [{"name": "local", "kind": "local",
                  "available": True,
                  "note": "On-device model; works offline."}]
    allowed = cloud_allowed(config, project_root)
    for name in CLOUD_PROVIDERS:
        providers.append({
            "name": name, "kind": "cloud",
            "available": allowed,
            "note": ("Opted in with your own key."
                     if allowed else cloud_block_reason(config, project_root)),
        })
    return providers


def current_selection(path: str | Path | None = None) -> dict[str, Any]:
    """The stored selection, or the local-first default when none exists."""
    try:
        data = json.loads(selection_path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {"provider": data.get("provider", "local"),
            "model": data.get("model")}


def select(provider: str, model: str | None = None, *,
           config=None, project_root: str | None = None,
           path: str | Path | None = None,
           directory: str | Path | None = None) -> dict[str, Any]:
    """Select a provider/model; raises ValueError when it is not allowed.

    * ``local`` — the model must be a downloaded ``.gguf`` (or None,
      meaning "whichever local model is present").
    * a cloud provider — refused unless the opt-in gate passes.
    """
    if provider == "local":
        if model is not None:
            downloaded = {m["name"] for m in list_local_models(directory)}
            if model not in downloaded:
                raise ValueError(
                    f"local model {model!r} is not downloaded "
                    f"(in {models_dir(directory)}). Download it first — "
                    "Peter never pretends a missing model exists.")
    elif provider in CLOUD_PROVIDERS:
        if not cloud_allowed(config, project_root):
            raise ValueError(cloud_block_reason(config, project_root))
        if model is not None:
            raise ValueError(
                f"provider {provider!r} takes no model name — it uses "
                "the provider's current model.")
    else:
        raise ValueError(f"unknown provider {provider!r} "
                         f"(local or {', '.join(CLOUD_PROVIDERS)})")
    selection = {"provider": provider, "model": model}
    target = selection_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    return selection


def status(config=None, project_root: str | None = None, *,
           path: str | Path | None = None,
           directory: str | Path | None = None) -> dict[str, Any]:
    """Full selector status: selection + local models + providers."""
    return {
        "selection": current_selection(path),
        "local_models": list_local_models(directory),
        "providers": available_providers(config, project_root),
    }
