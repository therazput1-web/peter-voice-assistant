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

PETER 5.0 Phase 3 task 3.7 adds hardware-aware LOCAL model
selection (:func:`select_hardware_aware` + :data:`MODEL_CATALOGUE`):
the machine's real RAM/CPU/GPU/disk/battery/thermal readings pick
which downloaded ``.gguf`` fits and answers fastest for the task's
complexity and latency budget, degrading gracefully to a smaller
downloaded model (never a cloud model, never a crash) when the
preferred model cannot load. Every decision is recorded for the
diagnostics log (:func:`record_selection_decision`). Measured
per-model numbers live in the catalogue's ``measured`` field and in
``docs/model-selection.md``; a model with no measured numbers says
so instead of borrowing another model's score.

PETER 6.0 Phase 6 adds an advisory-only consult of the 2026
small-model catalog (:func:`catalog_2026_advice`): the selection
path surfaces the catalog's recommendation / fit-check alongside
the existing selection, but the catalog never changes a default,
never triggers a download, and loses every disagreement with
``MODEL_CATALOGUE`` — its sizes are reported, not measured, and no
2026 model has been run on PETER yet.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import time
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
           directory: str | Path | None = None,
           auto_downgrade: bool = False,
           resources: dict[str, Any] | None = None,
           reader=None, battery_saver: bool = False) -> dict[str, Any]:
    """Select a provider/model; raises ValueError when it is not allowed.

    * ``local`` — the model must be a downloaded ``.gguf`` (or None,
      meaning "whichever local model is present").
    * a cloud provider — refused unless the opt-in gate passes.
    * ``auto_downgrade=True`` (local only) — instead of refusing a
      missing or too-big model, pick the biggest downloaded model
      that fits the measured resources (see
      :func:`select_resource_aware`); still raises when nothing is
      downloaded at all.
    """
    if provider == "local":
        if model is not None:
            downloaded = {m["name"] for m in list_local_models(directory)}
            if model not in downloaded:
                if not auto_downgrade:
                    raise ValueError(
                        f"local model {model!r} is not downloaded "
                        f"(in {models_dir(directory)}). Download it first — "
                        "Peter never pretends a missing model exists.")
                measured = dict(resources) if resources is not None else read_resources(reader)
                rec = recommend_model(measured, sorted(downloaded),
                                      battery_saver=battery_saver)
                if rec["model"] is None:
                    raise ValueError("no local model downloaded")
                model = rec["model"]
            else:
                # Requested model exists — but check it fits the RAM
                # headroom when resources are supplied / measurable.
                if auto_downgrade:
                    measured = dict(resources) if resources is not None else read_resources(reader)
                    need = MODEL_MIN_FREE_RAM_BYTES.get(model, 0)
                    free = measured.get("ram_free_bytes")
                    if free is not None and free < need:
                        rec = recommend_model(measured, sorted(downloaded),
                                              battery_saver=battery_saver)
                        if rec["model"] is not None and rec["fits"]:
                            model = rec["model"]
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


# ---------------------------------------------------------------------------
# Resource-aware model selection (PETER 4.1, item 180)
#
# ``select()`` picks by name only. These helpers read the machine's
# real resources first (psutil when installed — it is in
# requirements.txt — else the stdlib readers in peter.pairing.health)
# and pick the biggest downloaded model that fits the measured
# headroom. GPU: there is no stdlib/psutil GPU API, so GPU is
# honestly reported as unavailable, never invented. ``reader`` is
# injectable so tests can fake readings; production always reads
# the real machine.
# ---------------------------------------------------------------------------

#: Minimum free RAM a model needs while answering (bytes), from the
#: HARDWARE_NOTES "ram_while_answering" figures (0.5B ~1 GB, 1.5B
#: ~2 GB, 3B ~3 GB, Gemma 2B ~2-3 GB -> 2.5 GB midpoint).
MODEL_MIN_FREE_RAM_BYTES = {
    "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf": 1 * 1024 ** 3,
    "qwen2.5-1.5b-instruct-q4_k_m.gguf": 2 * 1024 ** 3,
    "qwen2.5-3b-instruct-q4_k_m.gguf": 3 * 1024 ** 3,
    "gemma-2-2b-it-Q4_K_M.gguf": int(2.5 * 1024 ** 3),
}

#: Preference order: biggest first (best answers), smallest last.
MODEL_PREFERENCE = (
    "qwen2.5-3b-instruct-q4_k_m.gguf",
    "gemma-2-2b-it-Q4_K_M.gguf",
    "qwen2.5-1.5b-instruct-q4_k_m.gguf",
    "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf",
)


def read_resources(reader=None) -> dict[str, Any]:
    """Real resource readings for this machine.

    ``reader`` (tests only) is a ``() -> dict`` returning the same
    shape; production reads psutil, falling back to the stdlib
    readers in :mod:`peter.pairing.health`. GPU is always
    ``available: False`` — no GPU API exists in stdlib/psutil.
    """
    if reader is not None:
        return dict(reader())
    result: dict[str, Any] = {"gpu": {"available": False,
                                      "reason": "no GPU API in stdlib/psutil"}}
    try:
        import psutil

        mem = psutil.virtual_memory()
        battery = psutil.sensors_battery()
        result["ram_total_bytes"] = int(mem.total)
        result["ram_free_bytes"] = int(mem.available)
        result["cpu_percent"] = float(psutil.cpu_percent(interval=0.1))
        result["cpu_count"] = int(psutil.cpu_count() or 0)
        result["battery"] = {
            "percent": (int(battery.percent) if battery is not None else None),
            "charging": (bool(battery.power_plugged) if battery is not None else None),
            "available": battery is not None,
            "reason": "" if battery is not None else "no battery sensor (psutil)",
        }
        return result
    except ImportError:
        pass
    # psutil missing: stdlib-only fallback (same readers as health.py).
    from .pairing.health import read_battery, read_memory

    mem_info = read_memory()
    batt = read_battery()
    result["ram_total_bytes"] = mem_info.total_bytes
    result["ram_free_bytes"] = mem_info.available_bytes
    result["cpu_percent"] = None
    result["cpu_count"] = os.cpu_count() or 0
    result["battery"] = {"percent": batt.percent, "charging": batt.charging,
                         "available": batt.available, "reason": batt.reason}
    return result


def recommend_model(resources: dict[str, Any], downloaded: list[str],
                    *, battery_saver: bool = False) -> dict[str, Any]:
    """Pick the model that fits ``resources`` from ``downloaded`` names.

    Biggest fitting model first; battery-saver (or a low battery
    that is not charging) prefers the smallest fitting model.
    When nothing fits, the smallest downloaded model is returned
    with ``fits: False`` and an honest reason — Peter never refuses
    to answer, it just says the headroom is short.
    """
    free = resources.get("ram_free_bytes")
    battery = resources.get("battery") or {}
    low_battery = (
        battery.get("available") and battery.get("percent") is not None
        and battery["percent"] <= 20 and not battery.get("charging")
    )
    prefer_small = bool(battery_saver or low_battery)
    known = [m for m in MODEL_PREFERENCE if m in downloaded]
    unknown = sorted(set(downloaded) - set(MODEL_PREFERENCE))
    ordered = list(reversed(known)) if prefer_small else known
    for name in ordered:
        need = MODEL_MIN_FREE_RAM_BYTES.get(name, 0)
        if free is None or free >= need:
            return {"model": name, "fits": True,
                    "reason": ("smallest model: battery saver" if prefer_small
                               else f"free RAM {free} >= {need} bytes needed")
                    if free is not None else "no RAM reading; biggest downloaded model",
                    "battery_saver": prefer_small, "low_battery": bool(low_battery)}
    if known:
        smallest = known[-1]
        return {"model": smallest, "fits": False,
                "reason": (f"free RAM {free} is below every model's minimum; "
                           f"smallest downloaded model {smallest!r} chosen anyway"),
                "battery_saver": prefer_small, "low_battery": bool(low_battery)}
    if unknown:
        return {"model": unknown[0], "fits": free is None,
                "reason": "unknown model (no RAM requirement on file)",
                "battery_saver": prefer_small, "low_battery": bool(low_battery)}
    return {"model": None, "fits": False, "reason": "no local model downloaded",
            "battery_saver": prefer_small, "low_battery": bool(low_battery)}


def select_resource_aware(*, config=None, project_root: str | None = None,
                          path: str | Path | None = None,
                          directory: str | Path | None = None,
                          resources: dict[str, Any] | None = None,
                          reader=None, battery_saver: bool = False) -> dict[str, Any]:
    """Select the local model that fits the measured resources.

    Reads real resources (or the injected ``resources``/``reader``
    in tests), picks via :func:`recommend_model`, stores the choice
    with :func:`select`, and returns the selection plus the
    ``resources`` and ``recommendation`` it was based on.
    Raises ValueError when no local model is downloaded.
    """
    measured = dict(resources) if resources is not None else read_resources(reader)
    downloaded = [m["name"] for m in list_local_models(directory)]
    rec = recommend_model(measured, downloaded, battery_saver=battery_saver)
    if rec["model"] is None:
        raise ValueError("no local model downloaded — download one first; "
                         "Peter never pretends a missing model exists.")
    selection = select("local", rec["model"], config=config,
                       project_root=project_root, path=path, directory=directory)
    return {"selection": selection, "resources": measured,
            "recommendation": rec}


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


# ---------------------------------------------------------------------------
# Hardware-aware local model selection (PETER 5.0, Phase 3, task 3.7)
#
# ``recommend_model`` / ``select_resource_aware`` above pick by RAM
# alone. This section adds the full hardware picture — RAM, CPU
# count/model/SIMD, GPU (honestly detected, never invented), disk,
# battery and thermal state — plus a per-model catalogue with
# measured characteristics, and picks the best DOWNLOADED local
# model for the task's complexity and latency budget. It is
# local-only by construction: it can never return a cloud provider,
# and it never raises for a missing/too-big model — it degrades to
# the smallest downloaded model and says so in the decision record.
# ---------------------------------------------------------------------------

#: 1 GiB, for the byte figures below.
_GB = 1024 ** 3

#: Default latency budgets (ms) per task complexity, used when the
#: caller passes no explicit budget. "low" is a voice turn: the user
#: is waiting for the first spoken word. "high" is a background /
#: long-form answer where waiting longer is acceptable.
DEFAULT_LATENCY_BUDGET_MS = {"low": 2000, "medium": 5000, "high": 15000}

#: Long-context prompts need a bigger KV cache: add this to a
#: model's minimum free RAM when the prompt + history exceeds
#: ``LONG_CONTEXT_CHARS``. An estimate, not a measured figure.
LONG_CONTEXT_CHARS = 4000
LONG_CONTEXT_EXTRA_RAM_BYTES = 256 * 1024 ** 2

#: A phone's free RAM at answer time is roughly half its total RAM
#: (OS + apps hold the rest). ``phone_fits`` uses this documented
#: assumption; it is a planning heuristic, not a measurement.
PHONE_FREE_RAM_FRACTION = 0.5

#: Thermal throttling heuristic: the hottest thermal zone at or
#: above this temperature counts as throttled (the selector then
#: prefers the smallest model). It is a heuristic, not a kernel
#: throttle flag — see :func:`_read_thermal`.
THROTTLE_TEMP_C = 85.0

#: Fields every catalogue entry must carry (checked by
#: :func:`validate_catalogue` and by tests).
CATALOGUE_REQUIRED_FIELDS = (
    "family", "params_b", "quant", "repo", "url", "file",
    "file_size_bytes", "size_estimated", "size_human",
    "min_ram_free_bytes", "min_cpu_count", "simd_preferred",
    "context_tokens", "quality_tier", "speed_tier",
    "phone_usable", "phone_note", "ruled_out", "measured",
)

#: The model catalogue. Sizes marked ``size_estimated: True`` are
#: estimates (see the note on each entry), never measured downloads.
#: NOTE (3.7, verified 2 Dec 2026 via the Hugging Face API): Qwen3
#: has NO 3B size — ``Qwen/Qwen3-3B-GGUF`` does not exist. The
#: task's "Qwen3 3B" is therefore evaluated as Qwen3-4B, the nearest
#: Qwen3 size in that class; likewise "Qwen3 7B" maps to Qwen3-8B,
#: the nearest size, which is ruled out below.
#: ``measured`` is None until the model has actually been run here
#: with the fixed 20-prompt set — a model with ``measured: None``
#: has NO measured latency/accuracy, and nothing in this module
#: borrows another model's numbers for it. ``quality_tier`` /
#: ``speed_tier`` are 1 (lowest/fastest) to 3 (highest/slowest) and
#: are used only to order candidates; they are judgements, not
#: measurements, and are labelled as such in docs/model-selection.md.
#: ``ruled_out`` models are listed so the exclusion is explicit:
#: they are never selected, on any hardware.
MODEL_CATALOGUE: dict[str, dict[str, Any]] = {
    "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf": {
        "family": "Qwen2.5", "params_b": 0.5, "quant": "Q4_K_M",
        "repo": "bartowski/Qwen2.5-0.5B-Instruct-GGUF",
        "url": ("https://huggingface.co/bartowski/Qwen2.5-0.5B-Instruct-GGUF/"
                "resolve/main/Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"),
        "file": "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf",
        "file_size_bytes": 397808192, "size_estimated": False,
        "size_human": "~380 MB",
        "min_ram_free_bytes": 1 * _GB, "min_cpu_count": 1,
        "simd_preferred": False, "context_tokens": 2048,
        "quality_tier": 1, "speed_tier": 1,
        "phone_usable": True,
        "phone_note": "Smallest option; runs on low-RAM phones, but "
                      "measured 2 Dec 2026 it is an English-only "
                      "fallback: 12/20 scored (60%), true 10/20 (50%) — "
                      "English 9/9, Roman Hindi facts 1/6, Bhojpuri "
                      "facts 0/3. It echoes Hindi/Bhojpuri questions "
                      "instead of answering them ('Bharat ki rajdhani "
                      "is a popular Indian dish...'). Use only when "
                      "nothing else fits and the user is speaking "
                      "English.",
        "ruled_out": False, "ruled_out_reason": None,
        # Measured 2 Dec 2026 (task 3.7, fixed 20-prompt subset of
        # evals/prompts.json, temp 0.0, max_tokens 256, n_ctx 1024,
        # 4 threads, this VM under parallel load — a benchmark job
        # was running throughout). Raw run:
        # evals/reports/model-selection-2026-12-02-qwen2.5-0.5b.json.
        # Scored accuracy 12/20 (0.6) uses the same rule as the other
        # runs; true accuracy 10/20 (0.5) is the human judgement —
        # the two scored "open" passes (ids 36, 44) only echo the
        # question and do not answer it, so the scorer overstates
        # this model. Latency is host- and load-specific (median
        # 52.2 s here vs 2.7–5.1 s for the first prompts before the
        # benchmark job ramped up); do not quote it as the model's
        # speed on a quiet machine.
        "measured": {
            "latency_median_ms": 52203.3, "latency_p95_ms": 110505.7,
            "latency_mean_ms": 59015.3, "latency_min_ms": 2694.7,
            "latency_max_ms": 171913.7,
            "accuracy": 0.6, "true_accuracy": 0.5, "n_prompts": 20,
            "prompt_ids": [1, 2, 3, 5, 7, 12, 13, 17, 21, 23, 26, 28,
                           33, 40, 41, 42, 49, 20, 36, 44],
            "measured_on": "2026-12-02",
            "load_s": 4.4, "rss_delta_mb": 516.1,
            "file_size_bytes": 397808192,
            "conditions": "this VM, 4 vCPU, shared VM under parallel "
                          "load (benchmark job running), ~2.8 GB free "
                          "RAM at load time; temp 0.0, max_tokens 256, "
                          "n_ctx 1024, 4 threads",
            "report": "evals/reports/model-selection-2026-12-02-"
                      "qwen2.5-0.5b.json",
        },
    },
    "qwen2.5-1.5b-instruct-q4_k_m.gguf": {
        "family": "Qwen2.5", "params_b": 1.5, "quant": "Q4_K_M",
        "repo": "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
        "url": ("https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/"
                "resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf"),
        "file": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "file_size_bytes": 1117320736, "size_estimated": False,
        "size_human": "~1.0 GB",
        "min_ram_free_bytes": 2 * _GB, "min_cpu_count": 2,
        "simd_preferred": True, "context_tokens": 2048,
        "quality_tier": 2, "speed_tier": 2,
        "phone_usable": True,
        "phone_note": "Default / recommended: the biggest model that still "
                      "runs comfortably on the phone.",
        "ruled_out": False, "ruled_out_reason": None,
        # Measured 2 Dec 2026 (task 3.7, fixed 20-prompt subset of
        # evals/prompts.json, temp 0.0, max_tokens 256, n_ctx 1024,
        # 4 threads, this VM under load). Raw run:
        # evals/reports/model-selection-2026-12-02-qwen2.5-1.5b.json.
        # The 15/20 matches the 30 Nov 60-prompt eval exactly on
        # these 20 prompts (same 15 correct, same 5 wrong), so the
        # subset accuracy is NOT comparable to the 48.3% full-set
        # figure — different prompt sets. Latency here is host- and
        # load-specific: the shared VM was under parallel load with
        # ~0.8 GB free RAM at load time (median 9.4 s vs Phase 1's
        # 2.9 s on a quieter VM), so it must not be quoted as the
        # model's speed on a quiet machine.
        "measured": {
            "latency_median_ms": 9411.2, "latency_p95_ms": 32872.1,
            "latency_mean_ms": 12938.4, "latency_min_ms": 3603.7,
            "latency_max_ms": 47924.9,
            "accuracy": 0.75, "n_prompts": 20,
            "prompt_ids": [1, 2, 3, 5, 7, 12, 13, 17, 21, 23, 26, 28,
                           33, 40, 41, 42, 49, 20, 36, 44],
            "measured_on": "2026-12-02",
            "load_s": 11.8, "rss_delta_mb": 1019.8,
            "file_size_bytes": 1117320736,
            "conditions": "this VM, 4 vCPU, shared VM under parallel "
                          "load, ~0.8 GB free RAM at load time; temp 0.0, "
                          "max_tokens 256, n_ctx 1024, 4 threads",
            "report": "evals/reports/model-selection-2026-12-02-"
                      "qwen2.5-1.5b.json",
        },
    },
    "qwen2.5-3b-instruct-q4_k_m.gguf": {
        "family": "Qwen2.5", "params_b": 3.0, "quant": "Q4_K_M",
        "repo": "Qwen/Qwen2.5-3B-Instruct-GGUF",
        "url": ("https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/"
                "resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf"),
        "file": "qwen2.5-3b-instruct-q4_k_m.gguf",
        "file_size_bytes": 1920000000, "size_estimated": True,
        "size_human": "~1.9 GB (estimate)",
        "min_ram_free_bytes": 3 * _GB, "min_cpu_count": 4,
        "simd_preferred": True, "context_tokens": 2048,
        "quality_tier": 3, "speed_tier": 3,
        "phone_usable": True,
        "phone_note": "Fits a 6 GB phone ONLY with headroom: needs ~3 GB "
                      "free RAM while answering and is slower than the "
                      "1.5B model. Size, speed and quality gain over 1.5B "
                      "are unverified — not downloaded or run here.",
        "ruled_out": False, "ruled_out_reason": None,
        "measured": None,
    },
    "gemma-2-2b-it-Q4_K_M.gguf": {
        "family": "Gemma", "params_b": 2.0, "quant": "Q4_K_M",
        "repo": "bartowski/gemma-2-2b-it-GGUF",
        "url": ("https://huggingface.co/bartowski/gemma-2-2b-it-GGUF/"
                "resolve/main/gemma-2-2b-it-Q4_K_M.gguf"),
        "file": "gemma-2-2b-it-Q4_K_M.gguf",
        "file_size_bytes": 1708582752, "size_estimated": False,
        "size_human": "~1.7 GB",
        "min_ram_free_bytes": int(2.5 * _GB), "min_cpu_count": 2,
        "simd_preferred": True, "context_tokens": 2048,
        "quality_tier": 2, "speed_tier": 2,
        "phone_usable": True,
        "phone_note": "Alternative to Qwen 1.5B — measured 2 Dec 2026 "
                      "it is the most accurate of the three measured "
                      "models (true 18/20), driven by Hindi: Roman "
                      "Hindi facts 7/7 true, Bhojpuri 2/4 true. Needs "
                      "~2.2 GB runtime RAM, so it fits a 6 GB phone "
                      "only with headroom. GGUF form is for llama.cpp; "
                      "in-app MediaPipe use needs a .task conversion.",
        "ruled_out": False, "ruled_out_reason": None,
        # Measured 2 Dec 2026 (task 3.7, fixed 20-prompt subset of
        # evals/prompts.json, temp 0.0, max_tokens 256, n_ctx 1024,
        # 4 threads). Raw run:
        # evals/reports/model-selection-2026-12-02-gemma-2-2b.json.
        # The first attempt the same day ran 19/20 prompts under
        # heavy parallel load (~240 s/prompt) and was interrupted by
        # a runtime restart before the last prompt; this clean
        # re-run, on the freshly restarted quiet VM, reproduced all
        # 19 answers exactly (temp 0.0) and finished in ~4 min.
        # Scored accuracy 16/20 (0.8) uses the same rule as the
        # other runs; true accuracy 18/20 (0.9) is the human
        # judgement — ids 21 and 41 answer correctly in Devanagari
        # ("भारत की राजधानी दिल्ली है।", "बिहार का राजधानी है "
        # "पटना।") and the scorer only looks for Latin expected
        # strings, so it marks them wrong. Genuine errors are ids
        # 42 (Chhath deity "रानी लक्ष्मी", correct: Surya) and 49.
        # Latency is host- and load-specific: median 9.8 s on the
        # quiet VM vs ~280 s median in the interrupted loaded run.
        "measured": {
            "latency_median_ms": 9829.2, "latency_p95_ms": 28310.0,
            "latency_mean_ms": 11862.0, "latency_min_ms": 7700.6,
            "latency_max_ms": 31887.0,
            "accuracy": 0.8, "true_accuracy": 0.9, "n_prompts": 20,
            "prompt_ids": [1, 2, 3, 5, 7, 12, 13, 17, 21, 23, 26, 28,
                           33, 40, 41, 42, 49, 20, 36, 44],
            "measured_on": "2026-12-02",
            "load_s": 15.6, "rss_delta_mb": 2153.4,
            "file_size_bytes": 1708582752,
            "conditions": "this VM, 4 vCPU, freshly restarted quiet "
                          "VM, ~1.7 GB free RAM at load time; temp 0.0, "
                          "max_tokens 256, n_ctx 1024, 4 threads; "
                          "Peter's Qwen ChatML template (not Gemma's "
                          "native template) — see docs/model-selection.md",
            "report": "evals/reports/model-selection-2026-12-02-"
                      "gemma-2-2b.json",
        },
    },
    "Qwen3-4B-Q4_K_M.gguf": {
        "family": "Qwen3", "params_b": 4.0, "quant": "Q4_K_M",
        "repo": "Qwen/Qwen3-4B-GGUF",
        "url": ("https://huggingface.co/Qwen/Qwen3-4B-GGUF/"
                "resolve/main/Qwen3-4B-Q4_K_M.gguf"),
        "file": "Qwen3-4B-Q4_K_M.gguf",
        "file_size_bytes": 2497280256, "size_estimated": False,
        "size_human": "~2.5 GB",
        "min_ram_free_bytes": int(3.5 * _GB), "min_cpu_count": 4,
        "simd_preferred": True, "context_tokens": 4096,
        "quality_tier": 3, "speed_tier": 3,
        "phone_usable": False,
        "phone_note": "Needs ~3.5 GB free RAM — more than the ~3 GB "
                      "typically free on a 6 GB phone, so it does not "
                      "fit the Galaxy A15 in practice (it would fit a "
                      "phone with 8 GB+ RAM).",
        "ruled_out": False, "ruled_out_reason": None,
        "measured": None,
    },
    "Qwen3-8B-Q4_K_M.gguf": {
        "family": "Qwen3", "params_b": 8.0, "quant": "Q4_K_M",
        "repo": "Qwen/Qwen3-8B-GGUF",
        "url": ("https://huggingface.co/Qwen/Qwen3-8B-GGUF/"
                "resolve/main/Qwen3-8B-Q4_K_M.gguf"),
        "file": "Qwen3-8B-Q4_K_M.gguf",
        "file_size_bytes": 4900000000, "size_estimated": True,
        "size_human": "~4.9 GB (estimate)",
        "min_ram_free_bytes": 5 * _GB, "min_cpu_count": 4,
        "simd_preferred": True, "context_tokens": 4096,
        "quality_tier": 3, "speed_tier": 3,
        "phone_usable": False,
        "phone_note": "Does not fit a 6 GB phone (~5 GB+ runtime RAM).",
        "ruled_out": True,
        "ruled_out_reason": (
            "Qwen3 has no 7B size — the nearest is 8B, verified to "
            "exist as public repo Qwen/Qwen3-8B-GGUF on 2 Dec 2026. "
            "A Qwen3-8B Q4_K_M file is ~4.9 GB and needs ~5 GB+ "
            "runtime RAM, so it does not fit a 6 GB phone, and it "
            "exceeds this VM's free RAM too. Ruled out as a phone "
            "model and not measurable on this VM."),
        "measured": None,
    },
    "qwen2.5-7b-instruct-q4_k_m.gguf": {
        "family": "Qwen2.5", "params_b": 7.0, "quant": "Q4_K_M",
        "repo": "Qwen/Qwen2.5-7B-Instruct-GGUF",
        "url": ("https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/"
                "resolve/main/qwen2.5-7b-instruct-q4_k_m.gguf"),
        "file": "qwen2.5-7b-instruct-q4_k_m.gguf",
        "file_size_bytes": 4700000000, "size_estimated": True,
        "size_human": "~4.7 GB (estimate)",
        "min_ram_free_bytes": 5 * _GB, "min_cpu_count": 4,
        "simd_preferred": True, "context_tokens": 2048,
        "quality_tier": 3, "speed_tier": 3,
        "phone_usable": False,
        "phone_note": "Does not fit a 6 GB phone (~5 GB+ runtime RAM).",
        "ruled_out": True,
        "ruled_out_reason": (
            "7B Q4_K_M (~4.7 GB file, ~5 GB+ runtime RAM) does not fit "
            "a 6 GB phone — ruled out as a phone model (see also "
            "RULED_OUT_LOCAL_MODELS in peter.llm)."),
        "measured": None,
    },
}


def validate_catalogue(catalogue: dict[str, dict[str, Any]] | None = None
                       ) -> list[str]:
    """Check the model catalogue schema; returns a list of problems.

    An empty list means the catalogue is valid. Every entry must
    carry all :data:`CATALOGUE_REQUIRED_FIELDS` with sane types and
    values; ruled-out entries must say why and must not claim to be
    phone-usable; a present ``measured`` block must carry latency,
    accuracy, prompt count, prompt ids and a measurement date.
    """
    problems: list[str] = []
    catalogue = MODEL_CATALOGUE if catalogue is None else catalogue
    if not catalogue:
        return ["catalogue is empty"]
    for name, entry in catalogue.items():
        if entry.get("file", name) != name:
            problems.append(f"{name}: 'file' does not match its key")
        for field in CATALOGUE_REQUIRED_FIELDS:
            if field not in entry:
                problems.append(f"{name}: missing field {field!r}")
        if not isinstance(entry.get("file_size_bytes"), int) \
                or entry.get("file_size_bytes", 0) <= 0:
            problems.append(f"{name}: file_size_bytes must be a positive int")
        if not isinstance(entry.get("min_ram_free_bytes"), int) \
                or entry.get("min_ram_free_bytes", 0) <= 0:
            problems.append(f"{name}: min_ram_free_bytes must be a positive int")
        for tier in ("quality_tier", "speed_tier"):
            if entry.get(tier) not in (1, 2, 3):
                problems.append(f"{name}: {tier} must be 1, 2 or 3")
        if entry.get("ruled_out"):
            if not entry.get("ruled_out_reason"):
                problems.append(f"{name}: ruled out but no reason given")
            if entry.get("phone_usable"):
                problems.append(f"{name}: ruled out but claims phone_usable")
        else:
            if not entry.get("repo") or not entry.get("url"):
                problems.append(f"{name}: usable model needs repo + url")
        measured = entry.get("measured")
        if measured is not None:
            for field in ("latency_median_ms", "latency_p95_ms", "accuracy",
                          "n_prompts", "prompt_ids", "measured_on"):
                if field not in measured:
                    problems.append(f"{name}: measured block missing {field!r}")
            acc = measured.get("accuracy")
            if acc is not None and not (0.0 <= acc <= 1.0):
                problems.append(f"{name}: measured accuracy out of range")
    return problems


def catalogue_entry(model: str) -> dict[str, Any] | None:
    """A copy of one catalogue entry, or None when unknown."""
    entry = MODEL_CATALOGUE.get(model)
    return dict(entry) if entry is not None else None


# ---------------------------------------------------------------------------
# 2026 small-model catalog consult (PETER 6.0 Phase 6, advisory only)
#
# ``peter/model_catalog_2026.py`` lists 13 small models released in
# 2026 (Qwen3.5, Gemma 4, SmolLM3, Phi-4-mini, Ministral 3, LFM2)
# with REPORTED sizes — Peter has not downloaded or run any of them,
# so no number here is a measurement. The selection path consults
# it through :func:`catalog_2026_advice` and surfaces the advice
# alongside the existing selection:
#
# * ``phone_fits`` gains a ``catalog_2026`` key: the catalog's
#   recommendation for that phone's RAM, plus a fit-check for the
#   queried model when the catalog knows it.
# * ``select_hardware_aware`` gains the same key in its decision
#   dict, for the machine's total RAM.
#
# Advisory means advisory: the catalog never changes a default
# selection, never triggers a download, and never overrides a
# ``MODEL_CATALOGUE`` verdict — where the two disagree (today:
# Qwen3-4B, which the catalog's fit rule admits on a 6 GB phone
# but the catalogue marks ``phone_usable=False``), the catalogue
# entry wins and the disagreement is recorded as info only.
# The import is lazy and optional: a broken or missing catalog
# file degrades to the pre-Phase-6 behaviour, with the failure
# visible in the returned ``error`` field instead of raising.
# ---------------------------------------------------------------------------

#: Disclaimer attached to every 2026-catalog consult result.
CATALOG_2026_ADVISORY = (
    "2026 catalog sizes are reported, not measured, and no 2026 model "
    "has been run on PETER yet — advice only: it never auto-downloads "
    "a model and never changes a default selection."
)

#: Phone RAM (GB) the catalogue's ``phone_usable`` flag is defined
#: against — the same 6 GB reference the catalog disagreements are
#: checked at, so both sides answer "does it run on a 6 GB phone".
CATALOG_2026_REFERENCE_RAM_GB = 6.0


def _catalog_2026_key(name: str) -> str:
    """Normalised name for matching a catalogue file / catalog row.

    Strips the ``.gguf`` suffix and a ``Q4_K_M`` quant suffix, then
    lower-cases — so ``Qwen3-4B-Q4_K_M.gguf`` and the catalog row
    ``Qwen3-4B`` match, while unrelated names never collide.
    """
    base = name[:-5] if name.endswith(".gguf") else name
    for suffix in ("-Q4_K_M", "_Q4_K_M"):
        if base.endswith(suffix):
            base = base[:-len(suffix)]
            break
    return base.lower()


def _load_catalog_2026() -> tuple[Any, str | None]:
    """Import the 2026 catalog lazily; returns ``(module, error)``.

    ``error`` is None on success. Any import failure — missing
    file, syntax error, anything else — returns ``(None, reason)``
    instead of raising, so a broken catalog can never break model
    selection. :func:`importlib.import_module` (not ``from . import``)
    is used on purpose: the ``from`` form would silently return a
    stale ``peter.model_catalog_2026`` package attribute even when
    the module entry is broken or missing.
    """
    try:
        import importlib

        catalog_mod = importlib.import_module("peter.model_catalog_2026")
    except Exception as exc:  # noqa: BLE001 — fail-open by design
        return None, f"{type(exc).__name__}: {exc}"
    return catalog_mod, None


def catalog_2026_advice(*, ram_total_gb: float | None = None,
                        candidate: str | None = None) -> dict[str, Any]:
    """Advisory-only consult of the 2026 small-model catalog.

    ``ram_total_gb`` — the phone/machine RAM the recommendation is
    for (``recommend()`` gives the largest fitting 2026 model);
    ``candidate`` — a model name to fit-check against the catalog
    (matched by normalised name, so a ``.gguf`` filename works).
    Returns ``{"available", "error", "recommended",
    "recommended_for_ram_gb", "candidate", "candidate_fits",
    "candidate_size_reported", "disagreements", "advisory"}``.

    ``recommended`` is a copy of the catalog row plus
    ``size_reported`` (True when the source stated a size, False
    when the size is the 0.6 GB/B parameter-count estimate) and
    ``estimated_size_gb``. ``candidate_fits`` is the catalog's
    ``fits_phone`` verdict for the candidate (None when the catalog
    does not know it, or no RAM was given). ``disagreements`` lists
    every model where the catalog's 6 GB fit rule and the
    catalogue's ``phone_usable`` flag differ — the catalogue entry
    always wins; this only records the difference. When the catalog
    cannot be loaded or consulted, ``available`` is False, ``error``
    says why, and every other field degrades to its empty value —
    the caller keeps its existing behaviour.
    """
    result: dict[str, Any] = {
        "available": False, "error": None,
        "recommended": None, "recommended_for_ram_gb": ram_total_gb,
        "candidate": candidate, "candidate_fits": None,
        "candidate_size_reported": None,
        "disagreements": [], "advisory": CATALOG_2026_ADVISORY,
    }
    catalog_mod, error = _load_catalog_2026()
    if catalog_mod is None:
        result["error"] = error or "2026 catalog unavailable"
        return result
    try:
        rows = catalog_mod.catalog()
        if ram_total_gb is not None:
            rec = catalog_mod.recommend(ram_total_gb)
            if rec is not None:
                row = dict(rec)
                row["size_reported"] = row.get("size_gb") is not None
                row["estimated_size_gb"] = catalog_mod.estimated_size_gb(row)
                result["recommended"] = row
        if candidate is not None:
            wanted = _catalog_2026_key(candidate)
            for row in rows:
                if _catalog_2026_key(row["name"]) == wanted:
                    result["candidate_size_reported"] = (
                        row.get("size_gb") is not None)
                    if ram_total_gb is not None:
                        result["candidate_fits"] = catalog_mod.fits_phone(
                            row, ram_total_gb)
                    break
        for row in rows:
            key = _catalog_2026_key(row["name"])
            for fname, entry in MODEL_CATALOGUE.items():
                if _catalog_2026_key(fname) != key:
                    continue
                catalog_fits = catalog_mod.fits_phone(
                    row, CATALOG_2026_REFERENCE_RAM_GB)
                if catalog_fits == bool(entry["phone_usable"]):
                    continue
                if row.get("size_gb") is not None:
                    size_txt = f"reported size {row['size_gb']} GB"
                else:
                    size_txt = ("estimated size "
                                f"{catalog_mod.estimated_size_gb(row)} GB")
                result["disagreements"].append(
                    f"{row['name']}: the 2026 catalog's fit rule "
                    f"{'admits' if catalog_fits else 'rejects'} it on a "
                    f"{CATALOG_2026_REFERENCE_RAM_GB:.0f} GB phone "
                    f"({size_txt} + 1 GB allowance), but MODEL_CATALOGUE "
                    f"marks it phone_usable={bool(entry['phone_usable'])} "
                    "— the catalogue entry wins; the catalog is advisory "
                    "only.")
        result["available"] = True
    except Exception as exc:  # noqa: BLE001 — fail-open by design
        result["available"] = False
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["recommended"] = None
        result["candidate_fits"] = None
        result["disagreements"] = []
    return result


# ---------------------------------------------------------------------------
# Hardware detection
# ---------------------------------------------------------------------------

def _cpu_features() -> dict[str, Any]:
    """CPU model / architecture / SIMD flags, best effort, stdlib only.

    On Linux, ``/proc/cpuinfo`` carries the flags (x86 ``avx2``,
    ARM ``asimd``/``neon``); elsewhere the architecture comes from
    :mod:`platform` and the feature list is empty rather than
    invented. ``has_simd`` is True when AVX2 (x86) or NEON/ASIMD
    (ARM) is present — the SIMD llama.cpp uses to go fast.
    """
    arch = platform.machine() or "unknown"
    model = platform.processor() or "unknown"
    flags: set[str] = set()
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("model name"):
                    model = line.split(":", 1)[1].strip()
                elif line.startswith("Hardware"):
                    model = line.split(":", 1)[1].strip()
                elif line.startswith("flags") or line.startswith("Features"):
                    flags.update(line.split(":", 1)[1].split())
    except OSError:
        pass
    has_avx2 = "avx2" in flags
    has_neon = bool({"neon", "asimd", "asimdhp"} & flags) \
        or arch.lower() in ("arm64", "aarch64")
    return {"arch": arch, "model": model,
            "features": sorted(flags),
            "has_avx2": has_avx2, "has_neon": has_neon,
            "has_simd": has_avx2 or has_neon}


def _detect_gpu() -> dict[str, Any]:
    """Detect a GPU honestly: never claim one that is not there.

    Probes, in order: ``nvidia-smi`` (NVIDIA, gives name + VRAM),
    then ``/dev/dri`` (a DRM device exists, but VRAM is unknown and
    offload is NOT assumed). ``offload_usable`` is True only for a
    CUDA GPU with known VRAM — a DRI device alone does not prove
    llama.cpp can offload to it. No GPU API in stdlib/psutil, and
    torch is deliberately not imported (heavy); the absence of a
    probe result is reported as "no GPU detected", not as proof
    there is none — the ``reason`` field says which probes ran.
    """
    probes: list[str] = []
    nvidia = shutil.which("nvidia-smi")
    probes.append("nvidia-smi" if nvidia else "no nvidia-smi")
    if nvidia:
        try:
            out = subprocess.run(
                [nvidia, "--query-gpu=name,memory.total",
                 "--format=csv,noheader"],
                capture_output=True, text=True, timeout=10)
            if out.returncode == 0 and out.stdout.strip():
                name, mem = out.stdout.strip().split("\n")[0].split(",", 1)
                mib = int("".join(c for c in mem if c.isdigit()))
                return {"available": True, "offload_usable": True,
                        "backend": "cuda", "name": name.strip(),
                        "vram_bytes": mib * 1024 ** 2,
                        "reason": "nvidia-smi reported a CUDA GPU"}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        return {"available": False, "offload_usable": False,
                "backend": None, "name": None, "vram_bytes": None,
                "reason": "nvidia-smi present but reported no usable GPU"}
    probes.append("/dev/dri" if os.path.exists("/dev/dri") else "no /dev/dri")
    if os.path.exists("/dev/dri"):
        return {"available": True, "offload_usable": False,
                "backend": "dri", "name": None, "vram_bytes": None,
                "reason": "DRM device present (/dev/dri); VRAM unknown, "
                          "GPU offload not assumed"}
    return {"available": False, "offload_usable": False,
            "backend": None, "name": None, "vram_bytes": None,
            "reason": "no GPU detected (" + ", ".join(probes) + ")"}


def _read_thermal() -> dict[str, Any]:
    """Hottest thermal zone in Celsius, best effort (Linux sysfs).

    Returns ``{"thermal_c": float | None, "throttled": bool}``.
    ``throttled`` is a heuristic (hottest zone >=
    :data:`THROTTLE_TEMP_C`), not a kernel throttle flag. No sensors
    means ``thermal_c`` is None and ``throttled`` is False — never a
    made-up temperature.
    """
    temps: list[float] = []
    try:
        import glob

        for path in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
            try:
                temps.append(int(Path(path).read_text().strip()) / 1000.0)
            except (OSError, ValueError):
                continue
    except OSError:
        pass
    hottest = max(temps) if temps else None
    return {"thermal_c": hottest,
            "throttled": hottest is not None and hottest >= THROTTLE_TEMP_C}


def _normalize_hardware(raw: dict[str, Any]) -> dict[str, Any]:
    """Fill a hardware dict with defaults so every key always exists."""
    gpu = raw.get("gpu") or {}
    battery = raw.get("battery") or {}
    cpu = raw.get("cpu") or {}
    thermal = raw.get("thermal") or {}
    return {
        "ram_total_bytes": raw.get("ram_total_bytes"),
        "ram_free_bytes": raw.get("ram_free_bytes"),
        "cpu_count": raw.get("cpu_count") or cpu.get("count") or 0,
        "cpu_model": cpu.get("model") or raw.get("cpu_model") or "unknown",
        "cpu_arch": cpu.get("arch") or raw.get("cpu_arch") or "unknown",
        "cpu_features": cpu.get("features") or raw.get("cpu_features") or [],
        "has_avx2": bool(cpu.get("has_avx2", raw.get("has_avx2", False))),
        "has_neon": bool(cpu.get("has_neon", raw.get("has_neon", False))),
        "has_simd": bool(cpu.get("has_simd", raw.get("has_simd", False))),
        "cpu_percent": raw.get("cpu_percent"),
        "gpu": {"available": bool(gpu.get("available", False)),
                "offload_usable": bool(gpu.get("offload_usable", False)),
                "backend": gpu.get("backend"),
                "name": gpu.get("name"),
                "vram_bytes": gpu.get("vram_bytes"),
                "reason": gpu.get("reason", "")},
        "battery": {"percent": battery.get("percent"),
                    "charging": battery.get("charging"),
                    "available": bool(battery.get("available", False)),
                    "reason": battery.get("reason", "")},
        "disk_free_bytes": raw.get("disk_free_bytes"),
        "thermal_c": thermal.get("thermal_c", raw.get("thermal_c")),
        "throttled": bool(thermal.get("throttled", raw.get("throttled", False))),
    }


def detect_hardware(reader=None, directory: str | Path | None = None
                    ) -> dict[str, Any]:
    """Real hardware readings for this machine, in one dict.

    RAM/CPU/battery come from :func:`read_resources` (psutil, else
    the stdlib readers); CPU model/SIMD from ``/proc/cpuinfo``;
    GPU from :func:`_detect_gpu`; disk free space where models live
    (the models directory, or its nearest existing ancestor when
    it does not exist yet — a fresh checkout has no models dir, and
    the value must still answer "how much room is there for
    models"); thermal state from sysfs. ``reader`` (tests only) is
    a ``() -> dict`` returning the same shape — it replaces the
    live readings, and the result is still normalised, so tests
    can fake a phone or a laptop and get a complete dict back.
    """
    if reader is not None:
        return _normalize_hardware(dict(reader()))
    base = read_resources()
    cpu = _cpu_features()
    gpu = _detect_gpu()
    thermal = _read_thermal()
    try:
        # The models directory may not exist yet (fresh checkout,
        # first run on a new machine): use the nearest existing
        # ancestor, so the value is the free space of the filesystem
        # the models would be downloaded to — never None just
        # because the directory has not been created yet.
        target = models_dir(directory)
        while not target.exists():
            parent = target.parent
            if parent == target:  # filesystem root
                break
            target = parent
        disk_free = shutil.disk_usage(target).free
    except OSError:
        disk_free = None
    merged = dict(base)
    merged.update({
        "cpu_count": base.get("cpu_count") or os.cpu_count() or 0,
        "cpu_model": cpu["model"], "cpu_arch": cpu["arch"],
        "cpu_features": cpu["features"],
        "has_avx2": cpu["has_avx2"], "has_neon": cpu["has_neon"],
        "has_simd": cpu["has_simd"],
        "gpu": gpu, "disk_free_bytes": disk_free,
        "thermal_c": thermal["thermal_c"], "throttled": thermal["throttled"],
    })
    return _normalize_hardware(merged)


def hardware_summary(hardware: dict[str, Any]) -> dict[str, Any]:
    """One-line-able summary of a hardware dict (for decision records)."""
    free = hardware.get("ram_free_bytes")
    total = hardware.get("ram_total_bytes")
    gpu = hardware.get("gpu") or {}
    return {
        "ram_free_gb": round(free / _GB, 2) if free is not None else None,
        "ram_total_gb": round(total / _GB, 2) if total is not None else None,
        "cpu_count": hardware.get("cpu_count"),
        "cpu_model": hardware.get("cpu_model"),
        "has_simd": hardware.get("has_simd"),
        "gpu_available": gpu.get("available"),
        "gpu_offload_usable": gpu.get("offload_usable"),
        "disk_free_gb": (round(hardware["disk_free_bytes"] / _GB, 2)
                         if hardware.get("disk_free_bytes") is not None else None),
        "battery_percent": (hardware.get("battery") or {}).get("percent"),
        "thermal_c": hardware.get("thermal_c"),
        "throttled": hardware.get("throttled"),
    }


def phone_fits(model: str, total_ram_bytes: int) -> dict[str, Any]:
    """Would ``model`` fit on a phone with ``total_ram_bytes`` RAM?

    Uses the documented assumption that about half the RAM is free
    at answer time (:data:`PHONE_FREE_RAM_FRACTION`). Returns
    ``{"fits": "yes" | "marginal" | "no", "reason": ...}``:
    "marginal" means the model needs (nearly) all the estimated
    free RAM — it may run, but slowly and with other apps killed.
    Ruled-out models are always "no". Unknown models are "no"
    with an honest reason, never a guessed yes.

    The returned dict also carries a ``catalog_2026`` key with the
    advisory 2026-catalog consult for this phone's RAM (see
    :func:`catalog_2026_advice`). The catalog never changes the
    ``fits`` verdict above — for a model the catalogue does not
    know, the catalog's fit-check is reported there as advice
    only, and the verdict stays "no".
    """
    advice = catalog_2026_advice(
        ram_total_gb=total_ram_bytes / _GB, candidate=model)
    entry = MODEL_CATALOGUE.get(model)
    if entry is None:
        return {"fits": "no",
                "reason": f"{model!r} is not in the model catalogue",
                "catalog_2026": advice}
    if entry["ruled_out"]:
        return {"fits": "no", "reason": entry["ruled_out_reason"],
                "catalog_2026": advice}
    free_est = int(total_ram_bytes * PHONE_FREE_RAM_FRACTION)
    need = entry["min_ram_free_bytes"]
    if need <= int(free_est * 0.8):
        return {"fits": "yes",
                "reason": (f"needs ~{need / _GB:.1f} GB free RAM; "
                           f"~{free_est / _GB:.1f} GB estimated free on a "
                           f"{total_ram_bytes / _GB:.0f} GB phone"),
                "catalog_2026": advice}
    if need <= free_est:
        return {"fits": "marginal",
                "reason": (f"needs ~{need / _GB:.1f} GB free RAM, nearly all "
                           f"of the ~{free_est / _GB:.1f} GB estimated free "
                           f"on a {total_ram_bytes / _GB:.0f} GB phone — "
                           "expect slow answers and background apps killed"),
                "catalog_2026": advice}
    return {"fits": "no",
            "reason": (f"needs ~{need / _GB:.1f} GB free RAM, more than the "
                       f"~{free_est / _GB:.1f} GB estimated free on a "
                       f"{total_ram_bytes / _GB:.0f} GB phone"),
            "catalog_2026": advice}


# ---------------------------------------------------------------------------
# Hardware-aware selection
# ---------------------------------------------------------------------------

def _task_complexity(task: Any) -> str:
    """Normalise a task argument to "low" / "medium" / "high"."""
    if isinstance(task, dict):
        value = str(task.get("complexity", "medium")).lower()
    elif isinstance(task, str) and task.strip().lower() in ("low", "medium", "high"):
        value = task.strip().lower()
    else:
        value = "medium"
    return value if value in ("low", "medium", "high") else "medium"


def _candidate_entries(downloaded: list[str],
                       directory: str | Path | None = None
                       ) -> list[dict[str, Any]]:
    """Catalogue entries (or conservative stand-ins) for downloaded files.

    Unknown ``.gguf`` files get a conservative stand-in entry: the
    minimum free RAM is estimated from the file size (2x file size
    + 512 MB), quality/speed tiers are the middle (2), and the entry
    is marked ``unknown: True`` so the decision record shows the
    estimate was guessed, not measured. Ruled-out catalogue models
    are kept in the list with their flag — the selector excludes
    them, but the decision record shows they were considered.
    A catalogue model whose on-disk file is far smaller than its
    catalogue size is flagged ``incomplete: True`` (a download
    still in progress, or a truncated file): it is excluded the
    same way, because it cannot load. The check needs the
    directory (``directory`` is None means sizes are unknown and
    nothing is flagged); the threshold is 90% of the catalogue
    size for measured sizes, 50% for estimated ones.
    """
    entries: list[dict[str, Any]] = []
    sizes: dict[str, int] = {}
    if directory is not None:
        for item in list_local_models(directory):
            sizes[item["name"]] = int(item["size_mb"] * 1_000_000)
    for name in downloaded:
        entry = MODEL_CATALOGUE.get(name)
        if entry is not None:
            row = dict(entry)
            row["unknown"] = False
            on_disk = sizes.get(name)
            expected = int(entry["file_size_bytes"])
            threshold = 0.5 if entry["size_estimated"] else 0.9
            row["on_disk_bytes"] = on_disk
            row["incomplete"] = bool(
                on_disk is not None and on_disk < threshold * expected)
            entries.append(row)
            continue
        size = sizes.get(name)
        need = (int(size * 2 + 512 * 1024 ** 2) if size
                else 2 * _GB)
        entries.append({
            "file": name, "family": "unknown", "params_b": None,
            "quant": "unknown", "repo": None, "url": None,
            "file_size_bytes": size or 0, "size_estimated": True,
            "size_human": "unknown",
            "min_ram_free_bytes": need, "min_cpu_count": 1,
            "simd_preferred": False, "context_tokens": 2048,
            "quality_tier": 2, "speed_tier": 2,
            "phone_usable": False,
            "phone_note": "Unknown model file — no catalogue entry.",
            "ruled_out": False, "ruled_out_reason": None,
            "measured": None, "unknown": True,
        })
    return entries


def select_hardware_aware(*, hardware: dict[str, Any] | None = None,
                          downloaded: list[str] | None = None,
                          directory: str | Path | None = None,
                          task: Any = None,
                          latency_budget_ms: int | None = None,
                          battery_saver: bool = False,
                          reader=None,
                          context_chars: int = 0) -> dict[str, Any]:
    """Pick the best DOWNLOADED local model for this hardware + task.

    Selection rules, in order (each step can only narrow the set,
    and a step that would empty the set is relaxed and the
    relaxation is recorded — the selector degrades, it never
    refuses to answer):

    1. **Downloaded + not ruled out + complete.** Only models
       actually present are candidates; ruled-out models (7B/8B)
       are never picked, and a file far smaller than its catalogue
       size (a download still in progress) is excluded the same
       way — it cannot load.
    2. **RAM.** Free RAM must cover the model's minimum (plus the
       long-context extra when ``context_chars`` is large). If
       nothing fits, the smallest downloaded model is still picked,
       with ``fits: False`` and the shortfall in the reason.
    3. **CPU.** One core, or x86 without SIMD, allows only the
       fastest (speed tier 1) models — a big model on one slow core
       would miss every latency budget.
    4. **Power / thermal.** Battery saver, a low battery that is not
       charging, or a throttled thermal state prefers the smallest
       fitting model.
    5. **Latency budget.** An explicitly passed
       ``latency_budget_ms`` is a HARD budget: models with a
       measured median above it are excluded while any candidate
       remains, and when a measured in-budget model exists,
       unmeasured models are excluded too — under a hard budget
       only proven-in-budget models may answer. The DEFAULT budget
       (from task complexity) is SOFT: it never excludes a model,
       it only orders candidates (a measured model sorts ahead of
       an unmeasured one in its group), and the decision records
       when the chosen model's measured median exceeds it.
       Rationale: default budgets are planning defaults, and the
       only measurement on file was taken on a shared VM under
       heavy parallel load — it must not veto the known-good
       default model on other hardware.
    6. **Complexity.** High complexity picks the highest quality
       tier left; medium picks quality tier 2 or the best left;
       low picks the fastest (lowest speed tier) left.

    Returns a decision dict with ``model`` (filename or None),
    ``fits``, ``reason``, ``provider`` (always ``"local"``),
    ``cloud_used`` (always False), ``fallback`` (the next-smaller
    downloaded model, or None), ``alternatives_considered`` (every
    candidate with why it was or was not picked), the latency
    budget and complexity used, a hardware summary, and a
    ``catalog_2026`` key with the advisory 2026-catalog consult
    for this machine's total RAM (see :func:`catalog_2026_advice`
    — advice only; it never changes the chosen model). It never
    raises for a hardware or model reason — with no downloaded
    model at all it returns ``model: None`` with the reason.
    """
    try:
        hw = _normalize_hardware(dict(hardware)) if hardware is not None \
            else detect_hardware(reader=reader, directory=directory)
    except (OSError, ValueError, TypeError, AttributeError):
        hw = _normalize_hardware({})
    complexity = _task_complexity(task)
    budget = (latency_budget_ms if latency_budget_ms is not None
              else DEFAULT_LATENCY_BUDGET_MS[complexity])
    names = (list(downloaded) if downloaded is not None
             else [m["name"] for m in list_local_models(directory)])
    # Resolve the effective models directory so the completeness
    # check in _candidate_entries always sees on-disk sizes (the
    # default directory when the caller passed none).
    candidates = _candidate_entries(names, directory=models_dir(directory))

    battery = hw.get("battery") or {}
    low_battery = bool(
        battery.get("available") and battery.get("percent") is not None
        and battery["percent"] <= 20 and not battery.get("charging"))
    prefer_small = bool(battery_saver or low_battery or hw.get("throttled"))
    free = hw.get("ram_free_bytes")
    extra_ram = (LONG_CONTEXT_EXTRA_RAM_BYTES
                 if context_chars > LONG_CONTEXT_CHARS else 0)
    cpu_count = hw.get("cpu_count") or 0

    considered: list[dict[str, Any]] = []
    for entry in candidates:
        if entry["ruled_out"]:
            considered.append({"name": entry["file"], "chosen": False,
                               "excluded": True,
                               "reason": "ruled out: "
                               + str(entry["ruled_out_reason"])})
            continue
        if entry.get("incomplete"):
            on_disk = entry.get("on_disk_bytes") or 0
            expected = int(entry["file_size_bytes"])
            considered.append({"name": entry["file"], "chosen": False,
                               "excluded": True,
                               "reason": (
                                   f"incomplete download: {on_disk} of "
                                   f"{expected} bytes present — cannot load "
                                   "yet")})
            continue
        need = entry["min_ram_free_bytes"] + extra_ram
        fits_ram = free is None or free >= need
        note = ("unknown model — RAM need estimated from file size"
                if entry.get("unknown") else "")
        considered.append({"name": entry["file"], "chosen": False,
                           "excluded": False,
                           "reason": note,
                           "fits_ram": fits_ram,
                           "need_ram_bytes": need,
                           "quality_tier": entry["quality_tier"],
                           "speed_tier": entry["speed_tier"],
                           "measured_median_ms": (
                               (entry.get("measured") or {}).get(
                                   "latency_median_ms"))})

    usable = [c for c in considered if not c.get("excluded")]
    relaxations: list[str] = []

    def _narrow(pool: list[dict[str, Any]], keep, why: str):
        kept = [c for c in pool if keep(c)]
        if kept:
            return kept
        relaxations.append(f"relaxed {why}: no candidate passed")
        return pool

    # 2. RAM. When nothing fits, degrade to the smallest downloaded
    # model (by RAM need) and say so — the selector never refuses
    # to answer.
    fitting = [c for c in usable if c["fits_ram"]]
    if fitting:
        pool = fitting
    elif usable:
        relaxations.append("no downloaded model fits free RAM")
        pool = [min(usable, key=lambda c: (c["need_ram_bytes"], c["name"]))]
    else:
        pool = []
    # 3. CPU: one core or no SIMD on x86 -> fastest tier only.
    if cpu_count == 1 or (not hw.get("has_simd")
                          and str(hw.get("cpu_arch", "")).lower() in
                          ("x86_64", "amd64", "i386", "i686")):
        pool = _narrow(pool, lambda c: c["speed_tier"] == 1,
                       "CPU gate (slow CPU -> fastest model only)")
    # 4. Power / thermal -> smallest fitting model.
    if prefer_small:
        pool = sorted(pool, key=lambda c: (c["speed_tier"], c["name"]))
        pool = pool[:1] if pool else pool
    # 5. Latency budget: hard when explicitly passed, soft (no
    # exclusion) when it is the complexity default — see docstring.
    if latency_budget_ms is not None:
        measured_in_budget = [
            c for c in pool
            if c["measured_median_ms"] is not None
            and c["measured_median_ms"] <= budget]
        if measured_in_budget:
            pool = measured_in_budget
        else:
            over = [c for c in pool
                    if c["measured_median_ms"] is not None
                    and c["measured_median_ms"] > budget]
            if over and len(pool) > len(over):
                pool = [c for c in pool if c not in over]
                relaxations.append(
                    f"excluded {len(over)} measured model(s) above the "
                    f"explicit latency budget {budget} ms")
            if any(c["measured_median_ms"] is not None for c in pool):
                relaxations.append(
                    f"no measured model is within the explicit latency "
                    f"budget {budget} ms; unmeasured models kept")
    # 6. Complexity. Within a group, a measured model (lower median)
    # sorts ahead of an unmeasured one (median treated as infinite).
    def _median(row: dict[str, Any]) -> float:
        value = row["measured_median_ms"]
        return float(value) if value is not None else float("inf")

    if pool:
        if complexity == "high":
            pool = sorted(pool, key=lambda c: (-c["quality_tier"],
                                               _median(c),
                                               c["speed_tier"], c["name"]))
        elif complexity == "low":
            pool = sorted(pool, key=lambda c: (c["speed_tier"],
                                               _median(c),
                                               -c["quality_tier"], c["name"]))
        else:
            pool = sorted(pool, key=lambda c: (
                0 if c["quality_tier"] == 2 else 1,
                _median(c), -c["quality_tier"],
                c["speed_tier"], c["name"]))

    chosen_name = pool[0]["name"] if pool else None
    fits = False
    chosen_row: dict[str, Any] | None = None
    if chosen_name is not None:
        chosen_row = next(c for c in considered if c["name"] == chosen_name)
        fits = bool(chosen_row["fits_ram"])
        chosen_row["chosen"] = True
        if not fits:
            chosen_row["reason"] = (
                (chosen_row["reason"] + "; " if chosen_row["reason"] else "")
                + (f"free RAM {free} is below the "
                   f"{chosen_row['need_ram_bytes']} bytes this model needs"))
    # Fallback: the next-smaller downloaded model (by file size /
    # catalogue order) that is not the choice and not ruled out.
    smaller = [c["name"] for c in considered
               if c["name"] != chosen_name and not c.get("excluded")]
    by_size = {e["file"]: e.get("file_size_bytes") or 0
               for e in candidates}
    smaller.sort(key=lambda n: (by_size.get(n, 0), n))
    fallback = smaller[0] if smaller else None

    if chosen_name is None:
        reason = "no local model downloaded — download one first; Peter " \
            "never pretends a missing model exists"
    else:
        bits = []
        if prefer_small:
            bits.append("smallest model: battery saver / low battery / "
                        "thermal throttle" if (battery_saver or low_battery
                                              or hw.get("throttled"))
                        else "smallest model")
        bits.append(f"complexity {complexity}, latency budget {budget} ms")
        if not fits:
            bits.append("does NOT fit free RAM — degraded to smallest "
                        "downloaded model")
        bits.extend(relaxations)
        if free is None:
            bits.append("no RAM reading available; biggest fitting model "
                        "by catalogue order")
        median_ms = (chosen_row or {}).get("measured_median_ms")
        if median_ms is not None and median_ms > budget:
            bits.append(f"chosen model's measured median {median_ms:.0f} ms "
                        f"exceeds the {budget} ms budget (measurement was "
                        "taken on a loaded VM — see docs/model-selection.md)")
        reason = "; ".join(bits)
    total_bytes = hw.get("ram_total_bytes")
    total_gb = total_bytes / _GB if total_bytes is not None else None
    return {"model": chosen_name, "fits": fits, "reason": reason,
            "provider": "local", "cloud_used": False,
            "fallback": fallback,
            "alternatives_considered": considered,
            "latency_budget_ms": budget, "complexity": complexity,
            "battery_saver": bool(battery_saver),
            "low_battery": bool(low_battery),
            "throttled": bool(hw.get("throttled")),
            "hardware": hardware_summary(hw),
            "catalog_2026": catalog_2026_advice(ram_total_gb=total_gb)}


def selection_decisions_path(path: str | Path | None = None) -> Path:
    """Path of the JSONL diagnostics log for selection decisions."""
    if path is not None:
        return Path(path)
    return Path(os.environ.get("PETER_MODEL_SELECTION_LOG", "") or os.path.join(
        os.path.expanduser("~"), ".peter", "model-selection-decisions.jsonl"))


def record_selection_decision(decision: dict[str, Any],
                              path: str | Path | None = None) -> Path | None:
    """Append one selection decision to the diagnostics log (JSONL).

    Best effort: a logging failure never breaks answering, so an
    ``OSError`` returns None instead of raising. Each line carries
    the timestamp, model, fit, reason, complexity, latency budget
    and hardware summary — enough to audit why a model was picked
    without re-running the decision.
    """
    target = selection_decisions_path(path)
    line = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "model": decision.get("model"),
            "fits": decision.get("fits"),
            "reason": decision.get("reason"),
            "provider": decision.get("provider", "local"),
            "cloud_used": decision.get("cloud_used", False),
            "complexity": decision.get("complexity"),
            "latency_budget_ms": decision.get("latency_budget_ms"),
            "fallback": decision.get("fallback"),
            "hardware": decision.get("hardware")}
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        return None
    return target
