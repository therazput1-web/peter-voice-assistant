"""PETER 6.0 Phase 6: advisory-only 2026 catalog consult in the
model selector.

The selection path consults ``peter/model_catalog_2026.py`` and
surfaces its advice alongside the existing selection — without
changing any default, without triggering a download, and without
changing behaviour when the catalog has nothing to add. Where the
catalog disagrees with ``MODEL_CATALOGUE``, the catalogue entry
wins. A broken catalog degrades to the pre-Phase-6 behaviour.
Nothing here downloads a model or touches the network.
"""

from __future__ import annotations

import sys
import types
import urllib.request

from peter import model_selector as ms

GB = 1024 ** 3

ALL_DOWNLOADED = [
    "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf",
    "qwen2.5-1.5b-instruct-q4_k_m.gguf",
    "qwen2.5-3b-instruct-q4_k_m.gguf",
    "gemma-2-2b-it-Q4_K_M.gguf",
    "Qwen3-4B-Q4_K_M.gguf",
]


def _hw(*, total_gb=6, free_gb=3, cpu=8, arch="arm64", simd=True):
    """A fake phone hardware dict in detect_hardware() shape."""
    return {
        "ram_total_bytes": int(total_gb * GB),
        "ram_free_bytes": int(free_gb * GB),
        "cpu_count": cpu,
        "cpu_model": "Fake phone SoC",
        "cpu_arch": arch,
        "cpu_features": ["asimd"],
        "has_avx2": False, "has_neon": True, "has_simd": simd,
        "cpu_percent": 10.0,
        "gpu": {"available": False, "offload_usable": False,
                "backend": None, "name": None, "vram_bytes": None,
                "reason": "no GPU"},
        "battery": {"percent": 80, "charging": False,
                    "available": True, "reason": ""},
        "disk_free_bytes": 50 * GB,
        "thermal_c": 40.0, "throttled": False,
    }


# --- the consult is wired into the selection path ------------------------

def test_select_hardware_aware_carries_catalog_advice() -> None:
    decision = ms.select_hardware_aware(
        hardware=_hw(), downloaded=ALL_DOWNLOADED, task="medium")
    advice = decision["catalog_2026"]
    assert advice["available"] is True
    assert advice["error"] is None
    assert advice["recommended"] is not None
    assert advice["recommended"]["name"] == "Qwen3.5-4B"
    assert advice["recommended_for_ram_gb"] == 6.0
    # Reported sizes are labelled as reported, never as measured.
    assert advice["recommended"]["size_reported"] is True
    assert advice["recommended"]["estimated_size_gb"] == 3.4
    assert "reported, not measured" in advice["advisory"]
    assert "never auto-downloads" in advice["advisory"]


def test_phone_fits_carries_catalog_advice() -> None:
    result = ms.phone_fits("qwen2.5-1.5b-instruct-q4_k_m.gguf", 6 * GB)
    assert result["fits"] == "yes"
    advice = result["catalog_2026"]
    assert advice["available"] is True
    assert advice["recommended"]["name"] == "Qwen3.5-4B"


def test_catalog_advice_without_ram_has_no_recommendation() -> None:
    advice = ms.catalog_2026_advice()
    assert advice["available"] is True
    assert advice["recommended"] is None
    assert advice["recommended_for_ram_gb"] is None


# --- recommendation surfaced for a phone RAM value -----------------------

def test_recommendation_scales_with_phone_ram() -> None:
    assert ms.catalog_2026_advice(
        ram_total_gb=6.0)["recommended"]["name"] == "Qwen3.5-4B"
    assert ms.catalog_2026_advice(
        ram_total_gb=4.0)["recommended"]["name"] == "Gemma 3n E2B"
    assert ms.catalog_2026_advice(
        ram_total_gb=2.0)["recommended"]["name"] == "Qwen3.5-0.8B"
    assert ms.catalog_2026_advice(ram_total_gb=1.0)["recommended"] is None


def test_estimated_size_flagged_when_source_states_no_size() -> None:
    advice = ms.catalog_2026_advice(
        ram_total_gb=6.0, candidate="Gemma 4 E4B")
    assert advice["candidate_fits"] is True
    assert advice["candidate_size_reported"] is False


# --- fits_phone admits / rejects a candidate -----------------------------

def test_catalog_fit_check_admits_fitting_candidate() -> None:
    advice = ms.catalog_2026_advice(ram_total_gb=6.0, candidate="Qwen3.5-2B")
    assert advice["candidate_fits"] is True
    assert advice["candidate_size_reported"] is True


def test_catalog_fit_check_rejects_oversized_candidate() -> None:
    # Qwen3.5-4B is 3.4 GB reported + 1 GB allowance = 4.4 GB > 4 GB.
    advice = ms.catalog_2026_advice(ram_total_gb=4.0, candidate="Qwen3.5-4B")
    assert advice["candidate_fits"] is False


def test_catalog_fit_check_unknown_candidate_is_none() -> None:
    advice = ms.catalog_2026_advice(ram_total_gb=6.0, candidate="No Such Model")
    assert advice["candidate_fits"] is None
    assert advice["candidate_size_reported"] is None


# --- defaults unchanged; catalog never overrides the catalogue -----------

def test_default_selection_unchanged_by_catalog() -> None:
    decision = ms.select_hardware_aware(
        hardware=_hw(), downloaded=ALL_DOWNLOADED, task="medium")
    # The catalog's recommendation is a 2026 model Peter has never
    # run; the chosen model is still the known-good 1.5B default.
    assert decision["model"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    assert decision["catalog_2026"]["recommended"]["name"] != decision["model"]
    assert decision["fits"] is True


def test_catalog_disagreement_loses_to_catalogue() -> None:
    # The catalog's fit rule admits Qwen3-4B on a 6 GB phone, but
    # MODEL_CATALOGUE marks it phone_usable=False — the catalogue
    # verdict wins, and the disagreement is surfaced as info only.
    result = ms.phone_fits("Qwen3-4B-Q4_K_M.gguf", 6 * GB)
    assert result["fits"] == "no"
    disagreements = result["catalog_2026"]["disagreements"]
    assert len(disagreements) == 1
    assert "Qwen3-4B" in disagreements[0]
    assert "catalogue entry wins" in disagreements[0]


def test_catalog_only_model_keeps_no_verdict() -> None:
    # A 2026 model the catalogue does not know stays "no" — the
    # catalog's fit-check is advice only, never a yes.
    result = ms.phone_fits("Qwen3.5-2B", 6 * GB)
    assert result["fits"] == "no"
    assert "not in the model catalogue" in result["reason"]
    assert result["catalog_2026"]["candidate_fits"] is True


def test_no_disagreement_about_the_queried_model() -> None:
    # The disagreements list is catalog-wide (today: the single
    # Qwen3-4B mismatch); it never blames the model being asked
    # about when that model agrees with the catalog.
    result = ms.phone_fits("qwen2.5-1.5b-instruct-q4_k_m.gguf", 6 * GB)
    assert result["fits"] == "yes"
    assert all("1.5B" not in item and "1.5b" not in item
               for item in result["catalog_2026"]["disagreements"])


# --- no download is ever triggered ----------------------------------------

def test_selection_triggers_no_download(tmp_path, monkeypatch) -> None:
    def _no_download(*args, **kwargs):
        raise AssertionError("a download was attempted")

    monkeypatch.setattr(urllib.request, "urlopen", _no_download)
    monkeypatch.setattr(urllib.request, "urlretrieve", _no_download)
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    decision = ms.select_hardware_aware(
        hardware=_hw(), downloaded=ALL_DOWNLOADED, task="medium",
        directory=models_dir)
    assert decision["model"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    # The models directory is untouched: nothing was downloaded.
    assert list(models_dir.iterdir()) == []
    assert "never auto-downloads" in decision["catalog_2026"]["advisory"]


# --- catalog import failure degrades gracefully ---------------------------

def test_broken_catalog_import_degrades_to_existing_behaviour(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "peter.model_catalog_2026", None)
    # phone_fits keeps its catalogue verdicts.
    assert ms.phone_fits(
        "qwen2.5-1.5b-instruct-q4_k_m.gguf", 6 * GB)["fits"] == "yes"
    assert ms.phone_fits("Qwen3-4B-Q4_K_M.gguf", 6 * GB)["fits"] == "no"
    advice = ms.phone_fits(
        "qwen2.5-1.5b-instruct-q4_k_m.gguf", 6 * GB)["catalog_2026"]
    assert advice["available"] is False
    assert advice["error"] is not None
    # ModuleNotFoundError is an ImportError subclass; the import was
    # halted by the None sentinel in sys.modules.
    assert "ModuleNotFoundError" in advice["error"]
    assert advice["recommended"] is None
    # Selection still picks the same model.
    decision = ms.select_hardware_aware(
        hardware=_hw(), downloaded=ALL_DOWNLOADED, task="medium")
    assert decision["model"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    assert decision["catalog_2026"]["available"] is False


def test_broken_catalog_api_degrades_to_existing_behaviour(monkeypatch) -> None:
    broken = types.ModuleType("peter.model_catalog_2026")

    def _boom(*args, **kwargs):
        raise RuntimeError("catalog table corrupt")

    # setattr (not attribute assignment): mypy has no stub for the
    # dynamically-built fake module.
    setattr(broken, "catalog", _boom)
    setattr(broken, "recommend", _boom)
    setattr(broken, "fits_phone", _boom)
    setattr(broken, "estimated_size_gb", _boom)
    monkeypatch.setitem(sys.modules, "peter.model_catalog_2026", broken)
    advice = ms.catalog_2026_advice(ram_total_gb=6.0, candidate="Qwen3.5-2B")
    assert advice["available"] is False
    assert "RuntimeError" in (advice["error"] or "")
    assert advice["recommended"] is None
    result = ms.phone_fits("qwen2.5-1.5b-instruct-q4_k_m.gguf", 6 * GB)
    assert result["fits"] == "yes"
    assert result["catalog_2026"]["available"] is False
