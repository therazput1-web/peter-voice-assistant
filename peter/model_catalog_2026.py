"""2026 small on-device model catalog (PETER 6.0 Phase 5, landscape).

Peter's model selector (``peter/model_selector.py``) knows the Qwen2.5
line, Qwen3-4B/8B and Gemma 2B. The 2026 landscape moved on: Qwen3.5
(Feb 2026), Gemma 4 (Mar 2026), SmolLM3, Phi-4-mini and Ministral 3
are all newer, smaller, or better-fitting options for a 6 GB phone
than the 2025 line. This module is the researched catalog for those
models — data plus fit logic, no downloads, no inference.

Every size below is a **reported** figure from the cited source, not
a measurement by Peter: Peter has not downloaded or run any of these
models, and no number here is a Peter benchmark. ``source`` names the
page each row came from; ``verified`` is the date this file's author
read it (8 Dec 2026). Sizes are 4-bit (Q4_K_M / equivalent)
downloads where the source states them; where a source only gives
parameters, ``size_gb`` is ``None`` and the fit check uses the
parameter-count rule of thumb instead.

Fit rule (``fits_phone``): a model fits when its download size plus a
1 GB runtime allowance (context + OS headroom on a 6 GB phone) is
within the phone's RAM. That is a conservative admission rule, not
a performance claim — fitting does not mean fast.
"""

from __future__ import annotations

#: RAM allowance (GB) reserved for context, the OS and the rest of
#: Peter on top of the model weights. Conservative on purpose: a
#: model that only just fits on paper will thrash in practice.
_RUNTIME_ALLOWANCE_GB = 1.0

#: Fallback size estimate (GB per billion parameters at 4-bit) when a
#: source gives parameters but no download size. ~0.6 GB/B is the
#: Q4_K_M rule of thumb; it is an estimate and is flagged as such.
_GB_PER_BILLION_PARAMS = 0.6

#: Verified 8 Dec 2026. Each row: name, params (billions), 4-bit
#: download size in GB (None when the source states no size),
#: licence, short note, source URL.
_MODELS: tuple[dict, ...] = (
    {
        "name": "Qwen3-0.6B",
        "params_b": 0.6,
        "size_gb": 0.4,
        "license": "Apache-2.0",
        "note": "Ultra-lightweight; the floor for on-device use.",
        "source": "https://dev.to/jaipalsingh/15-best-lightweight-language-models-worth-running-in-2026-297g",
    },
    {
        "name": "Qwen3-1.7B",
        "params_b": 1.7,
        "size_gb": 1.2,
        "license": "Apache-2.0",
        "note": "Best small all-rounder of the Qwen3 line; optional thinking mode.",
        "source": "https://dev.to/jaipalsingh/15-best-lightweight-language-models-worth-running-in-2026-297g",
    },
    {
        "name": "Qwen3-4B",
        "params_b": 4.0,
        "size_gb": 2.6,
        "license": "Apache-2.0",
        "note": "Peter already knows this one (model_selector.py); the 4B ceiling for a 6 GB phone.",
        "source": "https://dev.to/jaipalsingh/15-best-lightweight-language-models-worth-running-in-2026-297g",
    },
    {
        "name": "Qwen3.5-0.8B",
        "params_b": 0.8,
        "size_gb": 1.0,
        "license": "Apache-2.0",
        "note": "Qwen3.5 small, released Feb 2026; 262K context; image input.",
        "source": "https://www.thetoollib.com/rankings/best-small-language-models/",
    },
    {
        "name": "Qwen3.5-2B",
        "params_b": 2.0,
        "size_gb": 2.7,
        "license": "Apache-2.0",
        "note": "Qwen3.5 small, released Feb 2026; 30-50 tok/s reported on iPhone (community testing).",
        "source": "https://www.thetoollib.com/rankings/best-small-language-models/",
    },
    {
        "name": "Qwen3.5-4B",
        "params_b": 4.0,
        "size_gb": 3.4,
        "license": "Apache-2.0",
        "note": "Qwen3.5 small, released Feb 2026; 262K context; too big for a 6 GB phone with headroom.",
        "source": "https://www.thetoollib.com/rankings/best-small-language-models/",
    },
    {
        "name": "Gemma 3n E2B",
        "params_b": 2.0,
        "size_gb": 3.0,
        "license": "Google open (Gemma)",
        "note": "~5B total, ~2B active via per-layer embeddings; text+image+audio; released May 2025.",
        "source": "https://dev.to/jaipalsingh/15-best-lightweight-language-models-worth-running-in-2026-297g",
    },
    {
        "name": "Gemma 4 E2B",
        "params_b": 2.0,
        "size_gb": None,
        "license": "Google open (Gemma)",
        "note": "Google's current phone-first model (Mar 2026); text, image and audio input; runs offline in the free AI Edge Gallery app. Size not stated by the source.",
        "source": "https://www.thetoollib.com/rankings/best-small-language-models/",
    },
    {
        "name": "Gemma 4 E4B",
        "params_b": 4.0,
        "size_gb": None,
        "license": "Google open (Gemma)",
        "note": "Google's current phone-first model (Mar 2026); MMLU-Pro 69.4 per Google's model card (vendor-reported). Size not stated by the source.",
        "source": "https://www.thetoollib.com/rankings/best-small-language-models/",
    },
    {
        "name": "SmolLM3-3B",
        "params_b": 3.0,
        "size_gb": 2.0,
        "license": "Apache-2.0",
        "note": "Fully transparent training (11T tokens, pipeline open-sourced); best openness in the catalog.",
        "source": "https://dev.to/jaipalsingh/15-best-lightweight-language-models-worth-running-in-2026-297g",
    },
    {
        "name": "Phi-4-mini",
        "params_b": 3.8,
        "size_gb": 2.5,
        "license": "MIT",
        "note": "Strongest reasoning per size in the catalog; 128K context.",
        "source": "https://dev.to/jaipalsingh/15-best-lightweight-language-models-worth-running-in-2026-297g",
    },
    {
        "name": "Ministral 3-3B",
        "params_b": 3.0,
        "size_gb": None,
        "license": "Apache-2.0",
        "note": "Mistral 3 family (Dec 2025); 3B runs on 4 GB VRAM per vendor. Size not stated by the source.",
        "source": "https://www.quidproquo.cc/posts/ai/2026-03-31-mobile-small-models-en/",
    },
    {
        "name": "LFM2-1.2B",
        "params_b": 1.2,
        "size_gb": None,
        "license": "Apache-2.0",
        "note": "Liquid AI, built for phone CPUs; fast for its size. Size not stated by the source.",
        "source": "https://freakyjolly.com/run-llm-on-phone/",
    },
)

#: Date this catalog's rows were read from their sources.
VERIFIED_DATE = "2026-12-08"


def catalog() -> list[dict]:
    """All catalogued models, as copies (callers must not mutate the table)."""
    return [dict(row) for row in _MODELS]


def estimated_size_gb(model: dict) -> float:
    """Best size estimate in GB: reported size, else the 0.6 GB/B rule."""
    size = model.get("size_gb")
    if size is not None:
        return float(size)
    return round(float(model["params_b"]) * _GB_PER_BILLION_PARAMS, 2)


def fits_phone(model: dict, ram_gb: float) -> bool:
    """Whether ``model`` fits a phone with ``ram_gb`` of RAM.

    Fit means reported/estimated size plus a 1 GB runtime allowance
    is within RAM. This is an admission rule, not a speed claim.
    """
    return estimated_size_gb(model) + _RUNTIME_ALLOWANCE_GB <= ram_gb


def recommend(ram_gb: float, *, prefer: str = "balanced") -> dict | None:
    """Best-fitting model for a phone with ``ram_gb`` of RAM.

    ``prefer="balanced"`` picks the largest fitting model (most
    capable within the budget); ``prefer="smallest"`` picks the
    smallest fitting model (fastest start, least memory). Returns
    ``None`` when nothing in the catalog fits. Ties break by catalog
    order, which is smallest-first.
    """
    fitting = [m for m in catalog() if fits_phone(m, ram_gb)]
    if not fitting:
        return None
    if prefer == "smallest":
        return min(fitting, key=lambda m: estimated_size_gb(m))
    return max(fitting, key=lambda m: estimated_size_gb(m))
