"""PETER 6.0 Phase 13, workstream 3 — benchmark + deterministic expansion.

Unit tests for the new deterministic handlers in
``peter/deterministic.py`` (days between two year-named dates,
imperial units in the metric converter, parallelogram/trapezium
area, fraction as a percentage, nth multiple, phrased
product/sum, plural word fractions) plus the prompt-set checks
for the 20 new tuning prompts (dd01-dd03, im01-im04, pa01-pa02,
fp01-fp03, nm01-nm03, ap01-ap02, wf03, wf05-wf06),
1415 -> 1435 total, math 156 -> 176. No microphone, model or
network needed here: the handlers are pure functions of the
normalised query, and the prompt tests load the prompt file
and check structure only. Live behaviour of every new prompt
was probe-verified through the real text-mode Assistant before
it was added (see ~/workspace/peter-phase60-13/benchmark/
probe_discovery.log, probe_discovery2.log and
probe_discovery3.log — the 6 genuinely failing candidates
dd03, im01-im04, pa02, plus the 14 LLM-routed candidates whose
new handlers make them deterministic; the temperature group
was dropped because the extras skill already owns it, and the
fraction-arithmetic group was dropped because the assistant's
arithmetic branch answers the correct decimal first — see
progress.md).
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from peter.deterministic import answer_deterministic  # noqa: E402
from tests.test_benchmark_prompts import NEW_PHASE13_IDS  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")


def test_days_between() -> None:
    assert answer_deterministic(
        "how many days are there between 1 January 2026 "
        "and 15 January 2026"
    ) == ("There are 14 days between 1 January 2026 and "
          "15 January 2026.")
    assert answer_deterministic(
        "how many days are there between 10 March 2026 "
        "and 10 April 2026"
    ) == ("There are 31 days between 10 March 2026 and "
          "10 April 2026.")
    assert answer_deterministic(
        "how many days are there between 1 February 2026 "
        "and 1 March 2026"
    ) == ("There are 28 days between 1 February 2026 and "
          "1 March 2026.")
    # Order does not matter; abbreviated months match too.
    assert answer_deterministic(
        "how many days are there between 15 January 2026 "
        "and 1 January 2026"
    ) == ("There are 14 days between 15 January 2026 and "
          "1 January 2026.")
    assert answer_deterministic(
        "how many days between 1 Jan 2026 and 15 Jan 2026"
    ) == ("There are 14 days between 1 January 2026 and "
          "15 January 2026.")
    # Year-less pairs belong to the extras skill (dates roll
    # forward), and an impossible date falls through.
    assert answer_deterministic(
        "how many days are there between 1 jan and 1 feb"
    ) is None
    assert answer_deterministic(
        "how many days are there between 30 February 2026 "
        "and 1 March 2026"
    ) is None


def test_imperial_metric_convert() -> None:
    assert answer_deterministic(
        "how many kilometres are there in 5 miles"
    ) == "The answer is 8.05."
    assert answer_deterministic(
        "how many centimetres are there in 5 inches"
    ) == "The answer is 12.7."
    assert answer_deterministic(
        "how many metres are there in 10 feet"
    ) == "The answer is 3.05."
    assert answer_deterministic(
        "how many kilograms are there in 2 pounds"
    ) == "The answer is 0.91."
    assert answer_deterministic(
        "how many ounces are there in 2 pounds"
    ) == "The answer is 32."
    assert answer_deterministic(
        "how many grams are there in 2 pounds"
    ) == "The answer is 907.18."
    assert answer_deterministic(
        "how many pounds are there in 1 kilogram"
    ) == "The answer is 2.2."
    assert answer_deterministic(
        "how many yards are there in 2 miles"
    ) == "The answer is 3520."
    # Cross-dimension is not a conversion.
    assert answer_deterministic(
        "how many pounds are there in 5 dollars"
    ) is None
    # The metric forms still work.
    assert answer_deterministic(
        "how many grams are there in 2 kilograms"
    ) == "The answer is 2000."


def test_parallelogram_trapezium_area() -> None:
    assert answer_deterministic(
        "what is the area of a parallelogram with base 6 and height 4"
    ) == "The area is 24 square units."
    assert answer_deterministic(
        "what is the area of a trapezium with bases 5 and 7 and height 4"
    ) == "The area is 24 square units."
    # "trapezoid" is the American name for the same shape.
    assert answer_deterministic(
        "what is the area of a trapezoid with bases 5 and 7 and height 4"
    ) == "The area is 24 square units."
    # The radius forms still belong to _geometry.
    assert answer_deterministic(
        "area of a circle with radius 7"
    ) == "The area is 153.94 square units."


def test_fraction_percent() -> None:
    assert answer_deterministic(
        "what is 3/4 as a percentage"
    ) == "The answer is 75%."
    assert answer_deterministic(
        "what is 1/2 as a percentage"
    ) == "The answer is 50%."
    assert answer_deterministic(
        "what is 1/5 as a percentage"
    ) == "The answer is 20%."
    assert answer_deterministic(
        "what is 1/3 as a percentage"
    ) == "The answer is 33.33%."
    assert answer_deterministic(
        "what is 2/5 as a percent"
    ) == "The answer is 40%."
    # Zero denominator is not deterministic.
    assert answer_deterministic(
        "what is 1/0 as a percentage"
    ) is None


def test_nth_multiple() -> None:
    assert answer_deterministic(
        "what is the 7th multiple of 6"
    ) == "The 7th multiple of 6 is 42."
    assert answer_deterministic(
        "what is the 5th multiple of 9"
    ) == "The 5th multiple of 9 is 45."
    assert answer_deterministic(
        "what is the 10th multiple of 3"
    ) == "The 10th multiple of 3 is 30."
    assert answer_deterministic(
        "what is the seventh multiple of 6"
    ) == "The 7th multiple of 6 is 42."
    assert answer_deterministic(
        "what is the first multiple of 8"
    ) == "The 1st multiple of 8 is 8."
    # The yes/no shape still belongs to _multiple_check.
    assert answer_deterministic(
        "is 100 a multiple of 25"
    ) == "Yes, 100 is a multiple of 25."
    # Beyond the 100th multiple is a table lookup, not a
    # spoken question.
    assert answer_deterministic(
        "what is the 101st multiple of 6"
    ) is None


def test_phrase_arithmetic() -> None:
    assert answer_deterministic(
        "what is the product of 12 and 8"
    ) == "The answer is 96."
    assert answer_deterministic(
        "what is the sum of 25 and 17"
    ) == "The answer is 42."
    assert answer_deterministic(
        "the product of 7 and 9"
    ) == "The answer is 63."
    # The "sum of the first N ..." shapes still belong to
    # _sum_natural / _sum_odd_even.
    assert answer_deterministic(
        "what is the sum of the first 10 odd numbers"
    ) == "The answer is 100."


def test_word_fraction() -> None:
    assert answer_deterministic(
        "what is three quarters of 120"
    ) == "The answer is 90."
    assert answer_deterministic(
        "what is two thirds of 90"
    ) == "The answer is 60."
    assert answer_deterministic(
        "what is three fourths of 80"
    ) == "The answer is 60."
    assert answer_deterministic(
        "what is 3 quarters of 120"
    ) == "The answer is 90."
    assert answer_deterministic(
        "what is one third of 90"
    ) == "The answer is 30."
    # The singular forms still belong to _fraction_multiple.
    assert answer_deterministic(
        "what is half of 200"
    ) == "The answer is 100."
    assert answer_deterministic(
        "what is a quarter of 80"
    ) == "The answer is 20."


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1415 after the Phase 12 workstream-1 expansion; this
    # workstream added 20 more.
    assert len(prompts) == 1576
    by_id = {p["id"]: p for p in prompts}
    assert NEW_PHASE13_IDS <= set(by_id), (
        NEW_PHASE13_IDS - set(by_id))
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE13_IDS:
        text = " ".join(by_id[pid]["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    for pid in NEW_PHASE13_IDS:
        assert not by_id[pid].get("llm_fallback"), pid
        assert by_id[pid]["mode"] == "contains", pid
        assert by_id[pid]["category"] == "math", pid


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 13 workstream-3 expansion."""
    prompts = _load_prompts()
    counts: dict[str, int] = {}
    # Phase 13 workstream 3 added 20 more (dd01-dd03, im01-im04,
    # pa01-pa02, fp01-fp03, nm01-nm03, ap01-ap02, wf03, wf05-wf06).
    assert len(prompts) == 1576
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["math"] == 178, f"math {counts['math']} != 178"
