"""Tests for the fall-detection validation (P5, item 126).

Run:  python -m pytest tests/test_p5_fall_validation.py -q -p no:cacheprovider

These tests pin the MEASURED result of running the unmodified
``peter.fall_detect.detect_fall`` prototype over the real UniMiB SHAR
accelerometer traces (4,192 falls + 7,579 ADLs, 50 Hz, 151-sample
windows, m/s^2 converted to g). The dataset itself lives in /tmp, not
in the repo, so these tests check the recorded result file
(``evals/fall_validation.json``) for internal consistency and for the
headline numbers — they do not re-download or re-run the dataset.

Headline, measured 2026-12-01: sensitivity 0.0000 (0/4,192 falls
detected), specificity 1.0000 (0/7,579 ADLs flagged). The prototype
does not detect real falls; its thresholds were NOT retuned to the
data, and the prototype was NOT removed (removal is a coordinator
decision). If a future change to the detector alters these numbers,
these tests fail loudly — that is the point.
"""

import json
import os

import pytest

from peter import fall_detect

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS_PATH = os.path.join(REPO_ROOT, "evals", "fall_validation.json")


@pytest.fixture(scope="module")
def results():
    with open(RESULTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def test_results_file_exists_and_is_valid_json() -> None:
    assert os.path.isfile(RESULTS_PATH)
    with open(RESULTS_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    assert isinstance(data, dict)


def test_required_fields_present(results) -> None:
    for key in (
        "dataset", "source", "method", "falls_total", "adls_total",
        "true_positives", "false_negatives", "false_positives",
        "true_negatives", "sensitivity", "specificity",
        "fall_per_class", "adl_per_class",
        "fall_phase_diagnostics", "adl_phase_diagnostics",
        "stillness_diagnostic", "verdict",
    ):
        assert key in results, f"missing key: {key}"


def test_counts_are_internally_consistent(results) -> None:
    assert results["true_positives"] + results["false_negatives"] == results["falls_total"]
    assert results["false_positives"] + results["true_negatives"] == results["adls_total"]
    assert abs(results["sensitivity"]
               - results["true_positives"] / results["falls_total"]) < 1e-3
    assert abs(results["specificity"]
               - results["true_negatives"] / results["adls_total"]) < 1e-3
    assert 0.0 <= results["sensitivity"] <= 1.0
    assert 0.0 <= results["specificity"] <= 1.0


def test_measured_headline_numbers(results) -> None:
    # The measured UniMiB SHAR run: the whole dataset, every window.
    assert results["falls_total"] == 4192
    assert results["adls_total"] == 7579
    assert results["true_positives"] == 0
    assert results["false_negatives"] == 4192
    assert results["false_positives"] == 0
    assert results["true_negatives"] == 7579
    assert results["sensitivity"] == 0.0
    assert results["specificity"] == 1.0


def test_per_class_counts_sum_to_totals(results) -> None:
    fall_n = sum(c["n"] for c in results["fall_per_class"].values())
    fall_det = sum(c["detected"] for c in results["fall_per_class"].values())
    assert fall_n == 4192
    assert fall_det == 0
    assert set(results["fall_per_class"]) == {
        "falling_forward", "falling_right", "falling_back",
        "falling_obstacle", "falling_protection", "falling_chair",
        "falling_syncope", "falling_left",
    }
    adl_n = sum(c["n"] for c in results["adl_per_class"].values())
    adl_det = sum(c["detected"] for c in results["adl_per_class"].values())
    assert adl_n == 7579
    assert adl_det == 0
    assert set(results["adl_per_class"]) == {
        "standing_up", "getting_up", "walking", "running", "going_up",
        "jumping", "going_down", "lying_down", "sitting_down",
    }


def test_failure_decomposition_is_consistent(results) -> None:
    diag = results["fall_phase_diagnostics"]
    # Free-fall is a precondition for free-fall+impact.
    assert diag["freefall"] >= diag["freefall_impact"]
    assert diag["freefall"] == 911
    assert diag["freefall_impact"] == 202
    # 3,151 of 4,192 falls never exceed the 3.0 g impact threshold.
    assert diag["max_mag_lt_3g"] == 3151
    # Only 31 of the 202 free-fall+impact falls even have >= 2 s of
    # trace left after the impact (3.02 s windows centred on the peak).
    assert diag["time_after_impact_ge_2s"] == 31
    assert diag["time_after_impact_lt_2s"] == 171
    assert diag["time_after_impact_ge_2s"] + diag["time_after_impact_lt_2s"] == 202


def test_stillness_is_the_binding_failure(results) -> None:
    still = results["stillness_diagnostic"]
    assert still["falls_with_freefall_and_impact"] == 202
    assert still["of_those_with_at_least_2s_after_impact"] == 31
    assert still["of_those_with_a_2s_in_band_low_spread_stillness_run"] == 0


def test_no_threshold_tuning_claim(results) -> None:
    method = results["method"]
    assert "UNMODIFIED" in method
    assert "No threshold tuning" in method
    assert "UniMiB SHAR" in results["dataset"]
    assert "sal.disco.unimib.it" in results["source"]


def test_verdict_is_partial_not_verified(results) -> None:
    assert results["verdict"].startswith("PARTIAL")
    assert "NOT a safety feature" in results["verdict"]
    assert "NOT retuned" in results["verdict"]


def test_prototype_warning_still_present_in_module() -> None:
    # The detector is still a prototype: its header must keep saying
    # so until real validation passes (it has not).
    doc = fall_detect.__doc__ or ""
    assert "PROTOTYPE" in doc
    assert "NOT been verified on a real fall" in doc


def test_detector_still_returns_none_on_empty_input() -> None:
    assert fall_detect.detect_fall([]) is None
    assert fall_detect.detect_fall([(0.0, 0.0, 0.0, 1.0)]) is None
