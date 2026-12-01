"""AI model selector (PETER 4.0, Phase 7 — 3H.61; PETER 4.1, P3).

The user picks which model answers: the local on-device model
(default, always available when downloaded) or a cloud provider —
but only through the Phase 2 opt-in gate (:func:`peter.brain.cloud_allowed`
for Gemini, :func:`peter.claude.claude_allowed` for Claude):
cloud needs the user's explicit opt-in AND their own key, and is
never the default. Selecting a cloud provider without the gate
simply refuses, with the reason.

Selection is stored in the user's profile directory
(``~/.peter/model-selection.json``): ``{"provider": "local",
"model": "qwen2.5-1.5b-instruct-q4_k_m.gguf"}``. Local models are
the ``.gguf`` files in ``~/.peter/models/``; when none is downloaded
the selector says so instead of inventing a model name.

PETER 4.1 adds task-aware routing (:func:`route_for_task`): instead
of the stored mode deciding every turn, each prompt is classified
by complexity, privacy, latency and cost, and the best available
provider is scored for that task. The stored selection is still
the default when no task information exists, and it still supplies
the local model name — but it no longer overrides the per-task
decision (see :func:`route_for_task`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from . import claude as _claude
from .brain import cloud_allowed, cloud_block_reason

DEFAULT_SELECTION_PATH = os.path.join(
    os.path.expanduser("~"), ".peter", "model-selection.json")
DEFAULT_MODELS_DIR = os.path.join(
    os.path.expanduser("~"), ".peter", "models")

#: Local models Peter knows by file name (the on-device Qwen line
#: plus Gemma 2B). The 3B and Gemma entries are registered options
#: only — neither model has been downloaded or run here, so their
#: sizes are estimates and their speed/quality on the phone is
#: unverified (see :mod:`peter.llm`). A 7B model is deliberately
#: ABSENT: it does not fit a 6 GB phone (see
#: ``RULED_OUT_LOCAL_MODELS`` in :mod:`peter.llm`).
KNOWN_LOCAL_MODELS = (
    "qwen2.5-1.5b-instruct-q4_k_m.gguf",
    "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf",
    "qwen2.5-3b-instruct-q4_k_m.gguf",
    "gemma-2-2b-it-Q4_K_M.gguf",
)

#: Honest hardware notes per known local model. ``phone_usable``
#: means "can run on a 6 GB phone at all", not "runs well" — the
#: 3B/Gemma rows carry their caveats in ``note``. Sizes for the 3B
#: and Gemma rows are estimates (not measured downloads).
HARDWARE_NOTES = {
    "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf": {
        "size_human": "~380 MB",
        "ram_while_answering": "~1 GB free RAM",
        "phone_usable": True,
        "note": "Smallest option; runs on low-RAM phones but gives "
                "shorter, weaker answers than the 1.5B model.",
    },
    "qwen2.5-1.5b-instruct-q4_k_m.gguf": {
        "size_human": "~1.0 GB",
        "ram_while_answering": "~2 GB free RAM",
        "phone_usable": True,
        "note": "Default / recommended: the biggest model that still "
                "runs comfortably on the phone.",
    },
    "qwen2.5-3b-instruct-q4_k_m.gguf": {
        "size_human": "~1.9 GB (estimate)",
        "ram_while_answering": "~3 GB free RAM",
        "phone_usable": True,
        "note": "Fits a 6 GB phone ONLY with headroom: needs ~3 GB "
                "free RAM while answering and is slower than the "
                "1.5B model. Size, speed and quality gain over 1.5B "
                "are unverified — not downloaded or run here.",
    },
    "gemma-2-2b-it-Q4_K_M.gguf": {
        "size_human": "~1.6 GB (estimate)",
        "ram_while_answering": "~2-3 GB free RAM",
        "phone_usable": True,
        "note": "Alternative to Qwen 1.5B, roughly on par — not an "
                "upgrade. GGUF form is for llama.cpp; in-app "
                "MediaPipe use needs a .task conversion. Size, "
                "speed and quality unverified — not downloaded.",
    },
}

#: Cloud providers behind the opt-in gate (adapters in peter.providers).
CLOUD_PROVIDERS = ("gemini", "claude")


def provider_allowed(provider: str, config=None,
                     project_root: str | None = None) -> bool:
    """True when a provider may be used: local always, cloud only
    behind its own opt-in + own-key gate."""
    if provider == "local":
        return True
    if provider == "gemini":
        return cloud_allowed(config, project_root)
    if provider == "claude":
        return _claude.claude_allowed(config, project_root)
    return False


def provider_block_reason(provider: str, config=None,
                          project_root: str | None = None) -> str:
    """Why a provider is unavailable, in words the user can act on."""
    if provider == "local":
        return ""
    if provider == "gemini":
        return cloud_block_reason(config, project_root)
    if provider == "claude":
        return _claude.claude_block_reason(config, project_root)
    return f"unknown provider {provider!r}"


def hardware_note(model: str) -> dict[str, Any] | None:
    """Hardware notes for a known local model, or None when unknown."""
    note = HARDWARE_NOTES.get(model)
    return dict(note) if note is not None else None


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
        note = HARDWARE_NOTES.get(path.name)
        found.append({"name": path.name, "path": str(path),
                      "size_mb": round(path.stat().st_size / 1_000_000, 1),
                      "known": path.name in KNOWN_LOCAL_MODELS,
                      "phone_usable": (note or {}).get("phone_usable"),
                      "hardware_note": (note or {}).get("note")})
    return found


def available_providers(config=None, project_root: str | None = None) -> list[dict[str, Any]]:
    """Providers the user can select right now (local always; cloud gated)."""
    providers = [{"name": "local", "kind": "local",
                  "available": True,
                  "note": "On-device model; works offline."}]
    for name in CLOUD_PROVIDERS:
        allowed = provider_allowed(name, config, project_root)
        providers.append({
            "name": name, "kind": "cloud",
            "available": allowed,
            "note": ("Opted in with your own key."
                     if allowed else provider_block_reason(
                         name, config, project_root)),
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
        if not provider_allowed(provider, config, project_root):
            raise ValueError(provider_block_reason(
                provider, config, project_root))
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


# ---------------------------------------------------------------------------
# Task-aware routing (PETER 4.1, items 64–65)
#
# The stored mode ("local-first" / "cloud-first") used to decide
# every turn. The policy below scores each available provider for
# THIS prompt on four dimensions — task complexity, cost, latency
# and privacy — and picks the best. It is a transparent keyword
# heuristic, not an LLM judge: the signals it looked at are
# returned in the task dict, so a wrong pick can be inspected and
# argued with. Weights: privacy 0.35, complexity 0.30, latency
# 0.20, cost 0.15. The task policy REPLACES the stored-mode-only
# choice: a stored "cloud-first" does not drag a private prompt to
# the cloud, and a stored "local" does not keep a complex prompt
# local. The stored selection survives only as the local model name
# (which .gguf to load) — see :func:`route_for_task`. Exact score
# ties go to local (privacy + free), then alphabetically, so the
# pick is deterministic.
# ---------------------------------------------------------------------------

#: Words that mark a prompt as complex (needs a bigger model).
_COMPLEX_SIGNALS = (
    "explain", "compare", "analyse", "analyze", "write", "draft",
    "code", "debug", "program", "plan", "research", "summarise",
    "summarize", "translate", "step by step", "pros and cons",
    "why does", "how does", "how do", "difference between",
    "essay", "story", "poem",
)
#: Words that mark a prompt as simple (a small local model can do it).
_SIMPLE_SIGNALS = (
    "what time", "what's the time", "what is the time",
    "set a timer", "set an alarm", "remind me", "weather",
    "turn on", "turn off", "open ", "play ", "hello", "hi ",
    "thank", "good morning", "good night", "who are you",
)
#: Words that mark a prompt as private (must stay on-device).
_PRIVATE_SIGNALS = (
    "my password", "password", "otp", "one-time password",
    "my diary", "diary", "my contact", "phone number",
    "my address", "home address", "bank", "account number",
    "credit card", "debit card", "upi pin", "my pin",
    "private", "secret", "remember my", "my name is",
    "my birthday", "date of birth",
)

#: Score weights, in descending importance.
_ROUTE_WEIGHTS = {"privacy": 0.35, "complexity": 0.30,
                  "latency": 0.20, "cost": 0.15}


def classify_task(prompt: str) -> dict[str, Any]:
    """Classify one prompt for routing.

    Returns ``complexity`` ("low" / "medium" / "high"), ``privacy``
    ("high" / "low"), ``latency_sensitive`` (bool), the prompt
    length, and the ``signals`` (keywords) that fired — so the
    decision is inspectable. Long prompts count as complex: over
    400 chars is at least medium, over 1000 chars is high.
    """
    text = (prompt or "").strip()
    lowered = text.lower()
    signals = [s for s in _COMPLEX_SIGNALS if s in lowered]
    simple = [s for s in _SIMPLE_SIGNALS if s in lowered]
    private = [s for s in _PRIVATE_SIGNALS if s in lowered]
    length = len(text)
    if signals or length > 1000:
        complexity = "high"
    elif length > 400:
        complexity = "medium"
    elif simple and not signals:
        complexity = "low"
    else:
        complexity = "medium"
    return {
        "complexity": complexity,
        "privacy": "high" if private else "low",
        # Short, simple prompts are voice turns: the user is waiting
        # for the first spoken word, so latency matters most there.
        "latency_sensitive": complexity == "low" and length <= 200,
        "length_chars": length,
        "signals": sorted(set(signals + simple + private)),
    }


def _dimension_scores(provider: str, task: dict[str, Any]) -> dict[str, float]:
    """Per-dimension scores (0–1) for one provider on one task."""
    complexity = task.get("complexity", "medium")
    privacy = task.get("privacy", "low")
    latency_sensitive = bool(task.get("latency_sensitive"))
    if provider == "local":
        return {
            # Nothing leaves the device.
            "privacy": 1.0,
            # Free and offline.
            "cost": 1.0,
            # No network round-trip; but a small model is slow on
            # long, complex prompts, so latency drops there.
            "latency": 1.0 if complexity == "low" else (
                0.7 if complexity == "medium" else 0.4),
            # Small model: fine for simple, weaker for complex.
            "complexity": {"low": 1.0, "medium": 0.7,
                           "high": 0.3}[complexity],
        }
    # Cloud providers (gemini / claude): same shape for both — the
    # difference between them is the model, not the routing math.
    return {
        # The prompt leaves the device. Acceptable for general
        # questions; bad for private ones.
        "privacy": 0.2 if privacy == "high" else 0.8,
        # Needs the user's own key and paid usage / quota.
        "cost": 0.5,
        # Network round-trip; latency matters less when the answer
        # is long and complex anyway.
        "latency": 0.6 if latency_sensitive else 0.7,
        # Bigger model: best for complex, overkill for simple.
        "complexity": {"low": 0.5, "medium": 0.8,
                       "high": 0.9}[complexity],
    }


def score_providers(task: dict[str, Any],
                    candidates: list[str] | None = None,
                    config=None, project_root: str | None = None,
                    ) -> dict[str, dict[str, Any]]:
    """Score each candidate provider for a classified task.

    Returns ``{provider: {"score": float, "dimensions": {...},
    "available": bool, "reasons": [...]}}``. A provider behind a
    failed gate scores 0 and is marked unavailable — it can never
    win a route, whatever the task. ``candidates`` defaults to all
    known providers (local + cloud).
    """
    names = list(candidates) if candidates else ["local", *CLOUD_PROVIDERS]
    scores: dict[str, dict[str, Any]] = {}
    for name in names:
        if name not in ("local", *CLOUD_PROVIDERS):
            continue
        available = provider_allowed(name, config, project_root)
        if not available:
            scores[name] = {
                "score": 0.0,
                "dimensions": {},
                "available": False,
                "reasons": [provider_block_reason(
                    name, config, project_root) or
                    f"{name} is not available."],
            }
            continue
        dims = _dimension_scores(name, task)
        total = sum(_ROUTE_WEIGHTS[k] * dims[k] for k in _ROUTE_WEIGHTS)
        reasons = []
        if task.get("privacy") == "high" and name == "local":
            reasons.append("private task — stays on-device")
        if task.get("complexity") == "high" and name != "local":
            reasons.append("complex task — needs the bigger cloud model")
        if task.get("complexity") == "low" and name == "local":
            reasons.append("simple task — local is fastest and free")
        if task.get("latency_sensitive") and name == "local":
            reasons.append("latency-sensitive — no network round-trip")
        if task.get("complexity") == "high" and name == "local":
            reasons.append("complex task — small local model is weaker")
        scores[name] = {
            "score": round(total, 3),
            "dimensions": dims,
            "available": True,
            "reasons": reasons or ["best available fit for this task"],
        }
    return scores


def route_for_task(prompt: str, *, config=None,
                   project_root: str | None = None,
                   candidates: list[str] | None = None,
                   task: dict[str, Any] | None = None,
                   stored: dict[str, Any] | None = None,
                   ) -> dict[str, Any]:
    """Pick the provider for one prompt, by task requirements.

    Returns ``{"provider", "model", "fallback", "task", "scores",
    "reason"}``. ``provider`` is the best-scoring AVAILABLE
    provider; ``fallback`` is the next-best available provider (or
    None when only one is available) so the caller can still fall
    back on failure — the stored-mode fallback behaviour is kept,
    it is just no longer the only decision. ``model`` is the stored
    local model for a local route, else None (cloud providers use
    their current model).

    The fallback is chosen for meaning, not just rank: when the
    winner is a cloud provider the fallback is local (if the cloud
    failed, the other cloud most likely fails too — same network —
    while local still works offline); when the winner is local the
    fallback is the best-scoring available cloud provider.
    Cloud providers can only win when the gate passes for them.
    The stored selection does NOT override the task decision — the
    task policy replaces the stored-mode-only choice; ``stored`` is
    only read for the local model name.
    """
    task = dict(task) if task is not None else classify_task(prompt)
    scores = score_providers(task, candidates=candidates,
                             config=config, project_root=project_root)
    ranked = sorted(
        ((name, row) for name, row in scores.items() if row["available"]),
        key=lambda item: (-item[1]["score"], item[0] != "local", item[0]),
    )
    if not ranked:
        # Nothing available — local is always listed, so this only
        # happens when the caller passed an empty candidate list.
        return {"provider": "local", "model": None, "fallback": None,
                "task": task, "scores": scores,
                "reason": "no provider available; local as last resort"}
    best_name, best = ranked[0]
    others = [name for name, _ in ranked if name != best_name]
    if best_name == "local":
        # Best cloud provider as the fallback.
        fallback = next((n for n in others if n != "local"), None)
    else:
        # Local is the meaningful fallback for a failed cloud pick.
        fallback = "local" if "local" in others else (
            others[0] if others else None)
    model = None
    if best_name == "local":
        model = (stored or {}).get("model")
    reasons = list(best["reasons"])
    reason = "; ".join(reasons) if reasons else "best available fit"
    return {"provider": best_name, "model": model, "fallback": fallback,
            "task": task, "scores": scores, "reason": reason}
