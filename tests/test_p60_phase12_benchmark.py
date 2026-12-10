"""PETER 6.0 Phase 12, workstream 1 — benchmark + deterministic expansion.

Unit tests for the new deterministic handlers in
``peter/deterministic.py`` (metric conversion, dozens,
successor/predecessor, nth prime, fraction simplification,
fraction<->decimal, fraction of a number, polygon sides, next
term of an arithmetic sequence, even/odd counts in a range,
Indian number system, smallest (odd) prime, cube/cuboid
faces/edges/vertices, compound time, sums of the first N odd/
even numbers, multiple checks, circle area/circumference from
a diameter) plus the prompt-set checks for the 43 new tuning
prompts (mc01-mc08, dz01-dz02, sc01-sc02, nt01-nt02, sf01-sf02,
fd01-fd03, fo01-fo02, pg01-pg03, se01-se02, ct01-ct02, lk01-lk03,
pm01-pm02, sl01-sl02, cp01-cp02, so01-so02, ml01-ml02, cd01-cd02),
1372 -> 1415 total, math 113 -> 156. No microphone, model or
network needed here: the handlers are pure functions of the
normalised query, and the prompt tests load the prompt file
and check structure only. Live behaviour of every new prompt
was probe-verified through the real text-mode Assistant before
it was added (see
~/workspace/peter-phase60-12/benchmark/probe_phase12_ws1.log —
43/43 passed).
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from peter.deterministic import answer_deterministic  # noqa: E402
from tests.test_benchmark_prompts import NEW_PHASE12_WS1_IDS  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")


def test_metric_convert() -> None:
    assert answer_deterministic(
        "how many grams are there in 2 kilograms"
    ) == "The answer is 2000."
    assert answer_deterministic(
        "how many metres are there in 5 kilometres"
    ) == "The answer is 5000."
    assert answer_deterministic(
        "how many millilitres are there in 3 litres"
    ) == "The answer is 3000."
    assert answer_deterministic(
        "how many paise are there in 5 rupees"
    ) == "The answer is 500."
    assert answer_deterministic(
        "how many centimetres are there in 2 metres"
    ) == "The answer is 200."
    assert answer_deterministic(
        "how many kilograms are there in 500 grams"
    ) == "The answer is 0.5."
    # The "is" shape, and the American spellings.
    assert answer_deterministic(
        "how many metres is 250 centimetres"
    ) == "The answer is 2.5."
    assert answer_deterministic(
        "how many liters are there in 2000 milliliters"
    ) == "The answer is 2."
    assert answer_deterministic(
        "how many rupees are there in 500 paise"
    ) == "The answer is 5."
    # The Hinglish normaliser rewrites "paise" to "money"
    # before this module sees the query.
    assert answer_deterministic(
        "how many money are there in 5 rupees"
    ) == "The answer is 500."
    # Cross-dimension is not a conversion.
    assert answer_deterministic(
        "how many grams are there in 2 metres"
    ) is None


def test_dozen() -> None:
    assert answer_deterministic("what is 3 dozen") == (
        "The answer is 36.")
    assert answer_deterministic(
        "how many are there in 2 dozen"
    ) == "The answer is 24."


def test_successor_predecessor() -> None:
    assert answer_deterministic(
        "what number comes after 99"
    ) == "The answer is 100."
    assert answer_deterministic(
        "what comes after 99"
    ) == "The answer is 100."
    assert answer_deterministic(
        "what number comes before 50"
    ) == "The answer is 49."


def test_nth_prime() -> None:
    assert answer_deterministic(
        "what is the 5th prime number"
    ) == "The 5th prime number is 11."
    assert answer_deterministic(
        "what is the 10th prime number"
    ) == "The 10th prime number is 29."
    assert answer_deterministic(
        "what is the first prime number"
    ) == "The 1st prime number is 2."
    assert answer_deterministic(
        "what is the 2nd prime number"
    ) == "The 2nd prime number is 3."
    assert answer_deterministic(
        "what is the 3rd prime number"
    ) == "The 3rd prime number is 5."
    # "is 17 a prime number" has no ordinal, so it still reaches
    # the extras skill's prime check untouched.
    assert answer_deterministic("is 17 a prime number") is None


def test_simplify_fraction() -> None:
    assert answer_deterministic("simplify 12/16") == (
        "12/16 simplifies to 3/4.")
    assert answer_deterministic(
        "simplify the fraction 18/24"
    ) == "18/24 simplifies to 3/4."
    assert answer_deterministic("simplify 3/4") == (
        "3/4 is already in simplest form.")


def test_fraction_decimal() -> None:
    assert answer_deterministic(
        "what is 1/2 as a decimal"
    ) == "1/2 as a decimal is 0.5."
    assert answer_deterministic(
        "what is 3/4 as a decimal"
    ) == "3/4 as a decimal is 0.75."
    assert answer_deterministic(
        "what is 0.25 as a fraction"
    ) == "0.25 as a fraction is 1/4."
    assert answer_deterministic(
        "what is 0.5 as a fraction"
    ) == "0.5 as a fraction is 1/2."


def test_fraction_of() -> None:
    assert answer_deterministic("what is 2/3 of 90") == (
        "The answer is 60.")
    assert answer_deterministic("what is 3/5 of 100") == (
        "The answer is 60.")
    assert answer_deterministic("what is 1/4 of 80") == (
        "The answer is 20.")


def test_polygon_sides() -> None:
    assert answer_deterministic(
        "how many sides does a hexagon have"
    ) == "A hexagon has 6 sides."
    assert answer_deterministic(
        "how many sides does a pentagon have"
    ) == "A pentagon has 5 sides."
    assert answer_deterministic(
        "how many sides does an octagon have"
    ) == "A octagon has 8 sides."
    assert answer_deterministic(
        "how many sides does a triangle have"
    ) == "A triangle has 3 sides."


def test_sequence_next() -> None:
    assert answer_deterministic(
        "what is the next number in the series 2, 4, 6, 8"
    ) == "The next number is 10."
    assert answer_deterministic(
        "what comes next in the series 5, 10, 15, 20"
    ) == "The next number is 25."
    # No constant difference: no guess.
    assert answer_deterministic(
        "what is the next number in the series 2, 4, 7, 8"
    ) is None


def test_count_parity() -> None:
    assert answer_deterministic(
        "how many even numbers are there from 1 to 20"
    ) == "There are 10 even numbers from 1 to 20."
    assert answer_deterministic(
        "how many odd numbers are there from 1 to 20"
    ) == "There are 10 odd numbers from 1 to 20."
    # The parity handler must not answer about 1 alone.
    assert answer_deterministic(
        "how many even numbers are there from 2 to 10"
    ) == "There are 5 even numbers from 2 to 10."
    # The Hinglish normaliser singularises "numbers" to
    # "number" before this module sees the query.
    assert answer_deterministic(
        "how many even number are there from 1 to 20"
    ) == "There are 10 even numbers from 1 to 20."


def test_indian_number() -> None:
    assert answer_deterministic(
        "how many zeros are there in 1 lakh"
    ) == "There are 5 zeros in 1 lakh."
    assert answer_deterministic(
        "how many zeros are there in 1 crore"
    ) == "There are 7 zeros in 1 crore."
    assert answer_deterministic(
        "what is 1 lakh in numbers"
    ) == "1 lakh is 100000."
    assert answer_deterministic(
        "what is 2 crore in numbers"
    ) == "2 crore is 20000000."
    # The Hinglish normaliser fuzzy-corrects "lakh" to "likh"
    # and word-swaps it to "note" before this module sees it.
    assert answer_deterministic(
        "how many zeros are there in 1 note"
    ) == "There are 5 zeros in 1 lakh."
    assert answer_deterministic(
        "what is 1 note in numbers"
    ) == "1 lakh is 100000."


def test_smallest_prime() -> None:
    assert answer_deterministic(
        "what is the smallest prime number"
    ) == "The smallest prime number is 2."
    assert answer_deterministic(
        "what is the smallest odd prime number"
    ) == "The smallest odd prime number is 3."


def test_solid_faces() -> None:
    assert answer_deterministic(
        "how many faces does a cube have"
    ) == "A cube has 6 faces."
    assert answer_deterministic(
        "how many edges does a cube have"
    ) == "A cube has 12 edges."
    assert answer_deterministic(
        "how many vertices does a cuboid have"
    ) == "A cuboid has 8 vertices."


def test_compound_time() -> None:
    assert answer_deterministic(
        "how many minutes are there in half an hour"
    ) == "There are 30 minutes in half an hour."
    assert answer_deterministic(
        "how many seconds are there in half an hour"
    ) == "There are 1800 seconds in half an hour."
    assert answer_deterministic(
        "how many minutes are there in quarter of an hour"
    ) == "There are 15 minutes in quarter of an hour."
    assert answer_deterministic(
        "what is 2 hours 30 minutes in minutes"
    ) == "The answer is 150."


def test_sum_odd_even() -> None:
    assert answer_deterministic(
        "what is the sum of the first 10 odd numbers"
    ) == "The answer is 100."
    assert answer_deterministic(
        "what is the sum of the first 10 even numbers"
    ) == "The answer is 110."
    assert answer_deterministic(
        "what is the sum of the first 5 odd numbers"
    ) == "The answer is 25."


def test_multiple_check() -> None:
    assert answer_deterministic(
        "is 100 a multiple of 25"
    ) == "Yes, 100 is a multiple of 25."
    assert answer_deterministic(
        "is 100 a multiple of 30"
    ) == "No, 100 is not a multiple of 30."


def test_circle_diameter() -> None:
    assert answer_deterministic(
        "what is the area of a circle with diameter 14"
    ) == "The area is 153.94 square units."
    assert answer_deterministic(
        "what is the circumference of a circle with diameter 14"
    ) == "The circumference is 43.98 units."
    # The radius forms still belong to _geometry.
    assert answer_deterministic(
        "area of a circle with radius 7"
    ) == "The area is 153.94 square units."


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1372 after the Phase 12 leap-year workstream; this
    # workstream added 43 more.
    assert len(prompts) == 1576
    by_id = {p["id"]: p for p in prompts}
    assert NEW_PHASE12_WS1_IDS <= set(by_id), (
        NEW_PHASE12_WS1_IDS - set(by_id))
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE12_WS1_IDS:
        text = " ".join(by_id[pid]["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    for pid in NEW_PHASE12_WS1_IDS:
        assert not by_id[pid].get("llm_fallback"), pid
        assert by_id[pid]["mode"] == "contains", pid
        assert by_id[pid]["category"] == "math", pid


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 12 workstream-1 expansion."""
    prompts = _load_prompts()
    counts: dict[str, int] = {}
    # Phase 12 workstream 1 added 43 more (mc01-mc08, dz01-dz02,
    # sc01-sc02, nt01-nt02, sf01-sf02, fd01-fd03, fo01-fo02,
    # pg01-pg03, se01-se02, ct01-ct02, lk01-lk03, pm01-pm02,
    # sl01-sl02, cp01-cp02, so01-so02, ml01-ml02, cd01-cd02).
    assert len(prompts) == 1576
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["math"] == 178, f"math {counts['math']} != 156"
