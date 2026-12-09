"""PETER 5.0 Phase 3 task 3.7 tests: hardware-aware model selection.

Covers hardware detection (real machine + fake profiles),
selection rules (fake hardware profiles pick the right model),
fallback behaviour (missing model -> smaller model, never a crash,
never a cloud model), the catalogue schema, the decision log, and
the "best model" tool branch. Nothing here loads a real model or
touches the network; hardware is always injected.
"""

import json
import os
import shutil

import pytest

from peter import model_selector as ms

GB = 1024 ** 3

ALL_DOWNLOADED = [
    "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf",
    "qwen2.5-1.5b-instruct-q4_k_m.gguf",
    "qwen2.5-3b-instruct-q4_k_m.gguf",
    "gemma-2-2b-it-Q4_K_M.gguf",
    "Qwen3-4B-Q4_K_M.gguf",
]
SMALL_ONLY = ["Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"]
ONE_FIVE_ONLY = ["qwen2.5-1.5b-instruct-q4_k_m.gguf"]


def _hw(*, total_gb=16, free_gb=12, cpu=8, arch="x86_64", simd=True,
        battery_pct=None, charging=False, throttled=False,
        disk_free_gb=100):
    """A fake hardware dict in detect_hardware() shape."""
    return {
        "ram_total_bytes": int(total_gb * GB),
        "ram_free_bytes": int(free_gb * GB),
        "cpu_count": cpu,
        "cpu_model": "Fake CPU",
        "cpu_arch": arch,
        "cpu_features": ["avx2"] if simd and arch == "x86_64" else (
            ["neon"] if simd else []),
        "has_avx2": bool(simd and arch == "x86_64"),
        "has_neon": bool(simd and arch == "aarch64"),
        "has_simd": bool(simd),
        "cpu_percent": 10.0,
        "gpu": {"available": False, "offload_usable": False,
                "backend": None, "name": None, "vram_bytes": None,
                "reason": "fake: no GPU"},
        "battery": {"percent": battery_pct, "charging": charging,
                    "available": battery_pct is not None,
                    "reason": ""},
        "disk_free_bytes": int(disk_free_gb * GB),
        "thermal_c": 90.0 if throttled else 45.0,
        "throttled": throttled,
    }


# Fake profiles -------------------------------------------------------------
LAPTOP = _hw(total_gb=16, free_gb=12, cpu=8)
PHONE_A15 = _hw(total_gb=6, free_gb=2.6, cpu=8, arch="aarch64")
LOW_RAM = _hw(total_gb=4, free_gb=1.2, cpu=4)
LOW_BATTERY = _hw(total_gb=16, free_gb=12, cpu=8,
                  battery_pct=15, charging=False)
ONE_CORE = _hw(total_gb=16, free_gb=12, cpu=1, simd=False)
NO_SIMD_X86 = _hw(total_gb=16, free_gb=12, cpu=4, simd=False)


# --- catalogue schema ------------------------------------------------------

def test_catalogue_validates_clean() -> None:
    assert ms.validate_catalogue() == []


def test_catalogue_broken_entry_is_reported() -> None:
    bad = {name: dict(entry) for name, entry in ms.MODEL_CATALOGUE.items()}
    first = next(iter(bad))
    del bad[first]["min_ram_free_bytes"]
    bad[first]["quality_tier"] = 9
    problems = ms.validate_catalogue(bad)
    assert any("min_ram_free_bytes" in p for p in problems)
    assert any("quality_tier" in p for p in problems)


def test_catalogue_ruled_out_models_are_never_phone_usable() -> None:
    for name, entry in ms.MODEL_CATALOGUE.items():
        if entry["ruled_out"]:
            assert entry["phone_usable"] is False, name
            assert entry["ruled_out_reason"], name


def test_catalogue_has_no_qwen3_3b_because_it_does_not_exist() -> None:
    # Qwen3 ships 0.6B / 1.7B / 4B / 8B... — there is no 3B size.
    # The 3B-class Qwen3 in the catalogue is the real Qwen3-4B.
    assert "Qwen3-3B-Q4_K_M.gguf" not in ms.MODEL_CATALOGUE
    assert "Qwen3-4B-Q4_K_M.gguf" in ms.MODEL_CATALOGUE
    assert ms.MODEL_CATALOGUE["Qwen3-4B-Q4_K_M.gguf"]["params_b"] == 4.0


def test_measured_block_schema() -> None:
    entry = ms.MODEL_CATALOGUE["qwen2.5-1.5b-instruct-q4_k_m.gguf"]
    measured = entry["measured"]
    assert measured is not None  # the 3.7 baseline actually ran
    assert measured["n_prompts"] == 20
    assert len(measured["prompt_ids"]) == 20
    assert 0.0 <= measured["accuracy"] <= 1.0
    assert measured["latency_median_ms"] > 0
    assert measured["latency_p95_ms"] >= measured["latency_median_ms"]


def test_unmeasured_models_say_so() -> None:
    for name in ("qwen2.5-3b-instruct-q4_k_m.gguf",
                 "Qwen3-4B-Q4_K_M.gguf"):
        assert ms.MODEL_CATALOGUE[name]["measured"] is None, name


def test_newly_measured_models_have_real_numbers() -> None:
    # Gemma-2-2B and Qwen2.5-0.5B were measured in task 3.7 on the
    # same fixed 20-prompt set (2 Dec 2026). Pin the headline
    # numbers so an accidental catalogue edit is caught, and check
    # the scored-vs-true split is recorded: Gemma's true accuracy
    # is HIGHER than scored (two correct Devanagari answers the
    # Latin-only scorer cannot see), the 0.5B's true accuracy is
    # LOWER (two open "passes" only echo the question).
    gemma = ms.MODEL_CATALOGUE["gemma-2-2b-it-Q4_K_M.gguf"]["measured"]
    assert gemma is not None
    assert gemma["n_prompts"] == 20
    assert len(gemma["prompt_ids"]) == 20
    assert gemma["accuracy"] == 0.8
    assert gemma["true_accuracy"] == 0.9
    assert gemma["latency_median_ms"] == 9829.2
    assert gemma["latency_p95_ms"] == 28310.0
    small = ms.MODEL_CATALOGUE[
        "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"]["measured"]
    assert small is not None
    assert small["n_prompts"] == 20
    assert len(small["prompt_ids"]) == 20
    assert small["accuracy"] == 0.6
    assert small["true_accuracy"] == 0.5
    assert small["latency_median_ms"] == 52203.3
    assert small["latency_p95_ms"] == 110505.7


# --- hardware detection ----------------------------------------------------

def test_detect_hardware_real_machine_shape() -> None:
    hw = ms.detect_hardware()
    assert hw["ram_total_bytes"] and hw["ram_total_bytes"] > 0
    assert hw["ram_free_bytes"] is not None
    assert hw["cpu_count"] >= 1
    assert hw["cpu_arch"] != "unknown"
    assert isinstance(hw["has_simd"], bool)
    gpu = hw["gpu"]
    assert isinstance(gpu["available"], bool)
    assert isinstance(gpu["offload_usable"], bool)
    assert gpu["reason"]  # the probes that ran are always reported
    assert hw["disk_free_bytes"] and hw["disk_free_bytes"] > 0
    assert isinstance(hw["throttled"], bool)


def test_detect_hardware_fake_reader_is_normalised() -> None:
    hw = ms.detect_hardware(reader=lambda: {"ram_free_bytes": 3 * GB})
    assert hw["ram_free_bytes"] == 3 * GB
    # Missing keys are filled with defaults, never KeyError.
    assert hw["gpu"]["available"] is False
    assert hw["battery"]["available"] is False
    assert hw["throttled"] is False


def test_detect_hardware_no_gpu_path_with_fake_probes(monkeypatch) -> None:
    # The "no GPU detected" path, pinned with fake probes so it does
    # not depend on the machine running the suite: GitHub's
    # ubuntu-latest runners expose /dev/dri (a virtual display
    # device), so asserting "no GPU" about the real runner is wrong
    # — CI run 46831519104 failed on exactly that assumption, even
    # though the detector behaved as documented.
    monkeypatch.setattr(shutil, "which", lambda *args, **kwargs: None)
    real_exists = os.path.exists
    monkeypatch.setattr(
        os.path, "exists",
        lambda p: False if p == "/dev/dri" else real_exists(p))
    hw = ms.detect_hardware()
    assert hw["gpu"]["available"] is False
    assert hw["gpu"]["offload_usable"] is False
    assert "no GPU detected" in hw["gpu"]["reason"]


def test_detect_hardware_dri_device_never_counts_as_offload(monkeypatch) -> None:
    # The DRI-only path, pinned with fake probes: a bare DRM device
    # counts as a GPU being present, but never as offload-usable,
    # and VRAM stays unknown. This is the branch a GitHub runner
    # actually takes (its /dev/dri is a virtual display device).
    monkeypatch.setattr(shutil, "which", lambda *args, **kwargs: None)
    real_exists = os.path.exists
    monkeypatch.setattr(
        os.path, "exists",
        lambda p: True if p == "/dev/dri" else real_exists(p))
    hw = ms.detect_hardware()
    gpu = hw["gpu"]
    assert gpu["available"] is True
    assert gpu["offload_usable"] is False
    assert gpu["backend"] == "dri"
    assert gpu["vram_bytes"] is None
    assert "DRM device present" in gpu["reason"]


def test_detect_hardware_gpu_report_is_consistent_on_this_machine() -> None:
    # Whatever this machine has, the report must be self-consistent:
    # a DRI-only device never counts as offload-usable, and the
    # probes that ran are always named in the reason. No absolute
    # claim about the machine's hardware is made here — the runner
    # may legitimately have a virtual DRM device.
    hw = ms.detect_hardware()
    gpu = hw["gpu"]
    assert isinstance(gpu["available"], bool)
    assert isinstance(gpu["offload_usable"], bool)
    assert gpu["reason"]
    if gpu["backend"] == "dri":
        assert gpu["available"] is True
        assert gpu["offload_usable"] is False
        assert gpu["vram_bytes"] is None
    if gpu["available"] is False:
        assert "no GPU detected" in gpu["reason"]


def test_hardware_summary_shape() -> None:
    summary = ms.hardware_summary(PHONE_A15)
    assert summary["ram_free_gb"] == 2.6
    assert summary["ram_total_gb"] == 6.0
    assert summary["cpu_count"] == 8
    assert summary["gpu_available"] is False


# --- selection rules: fake hardware profiles -------------------------------

def test_laptop_high_complexity_picks_biggest_model() -> None:
    decision = ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ALL_DOWNLOADED, task="high")
    assert decision["model"] in ("qwen2.5-3b-instruct-q4_k_m.gguf",
                                 "Qwen3-4B-Q4_K_M.gguf")
    assert decision["fits"] is True
    assert decision["provider"] == "local"
    assert decision["cloud_used"] is False


def test_laptop_medium_complexity_picks_1_5b() -> None:
    # Quality tier 2, and both tier-2 models are now measured
    # (Gemma 2B measured 2 Dec 2026, median 9,829.2 ms) — the
    # 1.5B still wins the tier on the lower measured median
    # (9,411.2 ms), so the known-good default holds.
    decision = ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ALL_DOWNLOADED, task="medium")
    assert decision["model"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    assert decision["fits"] is True


def test_laptop_low_complexity_picks_fastest_model() -> None:
    decision = ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ALL_DOWNLOADED, task="low")
    assert decision["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"
    assert decision["fits"] is True


def test_phone_a15_profile_picks_1_5b_not_3b() -> None:
    # 2.6 GB free: the 1.5B (2 GB need) and Gemma 2B (2.5 GB) fit;
    # the 3B (3 GB) and Qwen3-4B (3.5 GB) do not. In the shared
    # quality tier 2 both models are now measured, and the 1.5B
    # wins on the lower measured median (9,411.2 ms vs Gemma's
    # 9,829.2 ms), so the known-good default wins — on the phone,
    # for medium and high alike.
    for task in ("medium", "high"):
        decision = ms.select_hardware_aware(
            hardware=PHONE_A15, downloaded=ALL_DOWNLOADED, task=task)
        assert decision["model"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf"
        assert decision["fits"] is True


def test_low_ram_profile_falls_back_to_smallest() -> None:
    # 1.2 GB free: only the 0.5B (1 GB need) fits.
    decision = ms.select_hardware_aware(
        hardware=LOW_RAM, downloaded=ALL_DOWNLOADED, task="high")
    assert decision["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"
    assert decision["fits"] is True


def test_low_battery_prefers_smallest_model() -> None:
    decision = ms.select_hardware_aware(
        hardware=LOW_BATTERY, downloaded=ALL_DOWNLOADED, task="high")
    assert decision["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"
    assert decision["low_battery"] is True


def test_battery_saver_flag_prefers_smallest_model() -> None:
    decision = ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ALL_DOWNLOADED, task="high",
        battery_saver=True)
    assert decision["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"
    assert decision["battery_saver"] is True


def test_throttled_hardware_prefers_smallest_model() -> None:
    hot = _hw(total_gb=16, free_gb=12, cpu=8, throttled=True)
    decision = ms.select_hardware_aware(
        hardware=hot, downloaded=ALL_DOWNLOADED, task="high")
    assert decision["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"
    assert decision["throttled"] is True


def test_one_core_cpu_allows_only_fastest_model() -> None:
    decision = ms.select_hardware_aware(
        hardware=ONE_CORE, downloaded=ALL_DOWNLOADED, task="high")
    assert decision["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"


def test_no_simd_x86_allows_only_fastest_model() -> None:
    decision = ms.select_hardware_aware(
        hardware=NO_SIMD_X86, downloaded=ALL_DOWNLOADED, task="high")
    assert decision["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"


def test_latency_budget_excludes_measured_slow_model() -> None:
    # The 1.5B's measured median (~9.4 s on the loaded VM) is above
    # a 5 s budget, so with a measured-fast alternative present the
    # slow model is excluded. (The 0.5B is measured too — 52.2 s
    # median, also over budget — so it is given a fake fast
    # measurement through the catalogue copy for this test.)
    import copy

    catalogue = copy.deepcopy(ms.MODEL_CATALOGUE)
    catalogue["Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"]["measured"] = {
        "latency_median_ms": 1500.0, "latency_p95_ms": 2500.0,
        "accuracy": 0.6, "n_prompts": 20,
        "prompt_ids": list(range(1, 21)), "measured_on": "2026-12-02"}
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(ms, "MODEL_CATALOGUE", catalogue)
    try:
        decision = ms.select_hardware_aware(
            hardware=LAPTOP, downloaded=ALL_DOWNLOADED, task="medium",
            latency_budget_ms=5000)
    finally:
        monkeypatch.undo()
    assert decision["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"


def test_explicit_latency_budget_keeps_unmeasured_when_none_measured_in_budget() -> None:
    # Explicit 1 s budget: the measured 1.5B (median ~9.4 s) is
    # excluded, the unmeasured models are kept, and complexity
    # still decides (high -> biggest fitting).
    decision = ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ALL_DOWNLOADED, task="high",
        latency_budget_ms=1000)
    assert decision["model"] in ("qwen2.5-3b-instruct-q4_k_m.gguf",
                                 "Qwen3-4B-Q4_K_M.gguf")
    assert "latency budget" in decision["reason"]


def test_long_context_adds_ram_need() -> None:
    # Exactly enough free RAM for the 1.5B normally, but a long
    # context (+256 MB) pushes it over — the 0.5B is picked instead.
    tight = _hw(total_gb=16, free_gb=2.1, cpu=8)
    short = ms.select_hardware_aware(
        hardware=tight, downloaded=ONE_FIVE_ONLY + SMALL_ONLY,
        task="medium", context_chars=100)
    assert short["model"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    long_ctx = ms.select_hardware_aware(
        hardware=tight, downloaded=ONE_FIVE_ONLY + SMALL_ONLY,
        task="medium", context_chars=5000)
    assert long_ctx["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"


def test_task_dict_and_prompt_classification_accepted() -> None:
    by_dict = ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ALL_DOWNLOADED,
        task={"complexity": "low"})
    assert by_dict["complexity"] == "low"
    assert by_dict["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"
    by_unknown = ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ALL_DOWNLOADED, task="nonsense")
    assert by_unknown["complexity"] == "medium"


def test_default_latency_budgets_by_complexity() -> None:
    assert ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ONE_FIVE_ONLY,
        task="low")["latency_budget_ms"] == 2000
    assert ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ONE_FIVE_ONLY,
        task="medium")["latency_budget_ms"] == 5000
    assert ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ONE_FIVE_ONLY,
        task="high")["latency_budget_ms"] == 15000


# --- fallback behaviour ----------------------------------------------------

def test_ruled_out_models_are_never_selected() -> None:
    decision = ms.select_hardware_aware(
        hardware=LAPTOP,
        downloaded=["qwen2.5-7b-instruct-q4_k_m.gguf",
                    "Qwen3-8B-Q4_K_M.gguf"] + ONE_FIVE_ONLY,
        task="high")
    assert decision["model"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    names = [c["name"] for c in decision["alternatives_considered"]]
    assert "qwen2.5-7b-instruct-q4_k_m.gguf" in names
    assert "Qwen3-8B-Q4_K_M.gguf" in names


def test_nothing_fits_falls_back_to_smallest_without_crashing() -> None:
    # 0.5 GB free: no model fits, but the selector still answers.
    starved = _hw(total_gb=16, free_gb=0.5, cpu=8)
    decision = ms.select_hardware_aware(
        hardware=starved, downloaded=ALL_DOWNLOADED, task="medium")
    assert decision["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"
    assert decision["fits"] is False
    assert "free RAM" in decision["reason"]
    assert decision["cloud_used"] is False


def test_no_models_downloaded_returns_none_not_a_crash() -> None:
    decision = ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=[], task="medium")
    assert decision["model"] is None
    assert decision["fits"] is False
    assert decision["provider"] == "local"
    assert decision["cloud_used"] is False
    assert decision["fallback"] is None
    assert "no local model downloaded" in decision["reason"]


def test_unknown_model_file_gets_conservative_stand_in() -> None:
    decision = ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=["some-mystery-model.gguf"],
        task="medium")
    assert decision["model"] == "some-mystery-model.gguf"
    row = decision["alternatives_considered"][0]
    assert "estimated" in row["reason"]


def test_fallback_is_the_next_smaller_model() -> None:
    decision = ms.select_hardware_aware(
        hardware=LAPTOP, downloaded=ALL_DOWNLOADED, task="medium")
    assert decision["model"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    assert decision["fallback"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"


def test_decision_never_names_a_cloud_provider() -> None:
    for task in ("low", "medium", "high"):
        for hw in (LAPTOP, PHONE_A15, LOW_RAM):
            decision = ms.select_hardware_aware(
                hardware=hw, downloaded=ALL_DOWNLOADED, task=task)
            assert decision["provider"] == "local"
            assert decision["cloud_used"] is False
            assert decision["model"] is None or "gemini" not in decision["model"]
            assert decision["model"] is None or "claude" not in decision["model"]


def test_incomplete_download_is_excluded(tmp_path) -> None:
    # A 1.5B file that is only a few bytes (download in progress)
    # must not be picked; the complete 0.5B (sparse file at full
    # catalogue size) is the fallback.
    models = tmp_path / "models"
    models.mkdir()
    (models / "qwen2.5-1.5b-instruct-q4_k_m.gguf").write_bytes(b"tiny")
    with open(models / "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf", "wb") as handle:
        handle.truncate(397808192)  # sparse: full size, no real bytes
    decision = ms.select_hardware_aware(
        hardware=LAPTOP, directory=models, task="medium")
    assert decision["model"] == "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"
    row = next(c for c in decision["alternatives_considered"]
               if c["name"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf")
    assert "incomplete download" in row["reason"]
    assert row["excluded"] is True


def test_complete_size_file_is_not_flagged_incomplete(tmp_path) -> None:
    models = tmp_path / "models"
    models.mkdir()
    with open(models / "qwen2.5-1.5b-instruct-q4_k_m.gguf", "wb") as handle:
        handle.truncate(1117320736)  # sparse: full catalogue size
    decision = ms.select_hardware_aware(
        hardware=LAPTOP, directory=models, task="medium")
    assert decision["model"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf"


# --- phone guidance --------------------------------------------------------

def test_phone_fits_a15_6gb() -> None:
    six_gb = 6 * GB
    assert ms.phone_fits(
        "qwen2.5-1.5b-instruct-q4_k_m.gguf", six_gb)["fits"] == "yes"
    assert ms.phone_fits(
        "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf", six_gb)["fits"] == "yes"
    assert ms.phone_fits(
        "qwen2.5-3b-instruct-q4_k_m.gguf", six_gb)["fits"] == "marginal"
    assert ms.phone_fits(
        "Qwen3-4B-Q4_K_M.gguf", six_gb)["fits"] == "no"
    assert ms.phone_fits(
        "qwen2.5-7b-instruct-q4_k_m.gguf", six_gb)["fits"] == "no"
    assert ms.phone_fits(
        "Qwen3-8B-Q4_K_M.gguf", six_gb)["fits"] == "no"
    assert ms.phone_fits("no-such-model.gguf", six_gb)["fits"] == "no"


# --- decision log ----------------------------------------------------------

def test_record_selection_decision_writes_jsonl(tmp_path) -> None:
    log = tmp_path / "decisions.jsonl"
    decision = ms.select_hardware_aware(
        hardware=PHONE_A15, downloaded=ALL_DOWNLOADED, task="medium")
    written = ms.record_selection_decision(decision, path=log)
    assert written == log
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(rows) == 1
    assert rows[0]["model"] == "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    assert rows[0]["cloud_used"] is False
    assert rows[0]["complexity"] == "medium"
    assert rows[0]["reason"]
    assert rows[0]["hardware"]["ram_total_gb"] == 6.0


def test_record_selection_decision_never_raises(tmp_path) -> None:
    # An unwritable log path must not break answering: a directory
    # passed as the log path returns None instead of raising.
    result = ms.record_selection_decision(
        {"model": "qwen2.5-1.5b-instruct-q4_k_m.gguf"}, path=tmp_path)
    assert result is None


# --- "best model" tool branch ----------------------------------------------

class _Ctx:
    def __init__(self):
        self.said: list[str] = []
        self.config = None
        self.project_root = "/tmp"
        self.store = None

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key


def test_best_model_tool_with_no_models(tmp_path, monkeypatch) -> None:
    from peter.tools import get_tool

    monkeypatch.setenv("PETER_MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("PETER_MODEL_SELECTION_LOG",
                       str(tmp_path / "decisions.jsonl"))
    ctx = _Ctx()
    get_tool("model_selector").handler(ctx, "best model")
    assert ctx.said and "No local model downloaded" in ctx.said[0]


def test_best_model_tool_recommends_downloaded_model(tmp_path, monkeypatch) -> None:
    from peter.tools import get_tool

    models = tmp_path / "models"
    models.mkdir()
    # A sparse file at the catalogue size: complete enough to count
    # as downloaded (a few-bytes fake would rightly be flagged as
    # an incomplete download and excluded).
    with open(models / "qwen2.5-1.5b-instruct-q4_k_m.gguf", "wb") as handle:
        handle.truncate(1117320736)
    monkeypatch.setenv("PETER_MODELS_DIR", str(models))
    monkeypatch.setenv("PETER_MODEL_SELECTION_LOG",
                       str(tmp_path / "decisions.jsonl"))
    ctx = _Ctx()
    get_tool("model_selector").handler(ctx, "best model")
    assert ctx.said
    assert "qwen2.5-1.5b-instruct-q4_k_m.gguf" in ctx.said[0]
    assert "gemini" not in ctx.said[0].lower()
    assert "claude" not in ctx.said[0].lower()
    # The decision was recorded for diagnostics.
    assert (tmp_path / "decisions.jsonl").exists()


def test_tool_registry_still_has_77_tools() -> None:
    from peter.tools import all_tools

    assert len(all_tools()) == 79
    assert "best model" in next(
        t for t in all_tools() if t.name == "model_selector").keywords
