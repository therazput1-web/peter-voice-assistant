"""PETER 6.0 Phase 10, workstream 4 — benchmark + deterministic expansion.

Unit tests for the new deterministic handlers in
``peter/deterministic.py`` (cube root, square/cube "of",
"percentage" change, median, factors, prime factors, digit
product, sum of the first N naturals, previous prime, digit
reversal, difference, largest/smallest) plus the three-operand
GCD/LCM extension and the digit-product extension, and the
prompt-set checks for the 28 new tuning prompts (cr01-cr02,
sq01-sq02, cb01-cb02, pc01-pc02, md01-md02, ft01-ft02,
pf01-pf02, pd01-pd02, sn01-sn02, pp01-pp02, rv01-rv02,
gc05-gc06, df01-df02, mm01-mm02), 1292 -> 1320 total, math
33 -> 61 (Phase 11: 1362 total, math 61 -> 103; Phase 12:
1372 total, math 103 -> 113; Phase 12 workstream 1: 1415
total, math 113 -> 156). No microphone, model or network needed here: the
handlers are pure functions of the normalised query, and the
prompt tests load the prompt file and check structure only.
Live behaviour of every new prompt was probe-verified through
the real text-mode Assistant before it was added (see
~/workspace/peter-phase60-10/benchmark/probe_phase10.log —
28/28 passed).
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from peter.deterministic import answer_deterministic  # noqa: E402
from tests.test_benchmark_prompts import NEW_PHASE10_IDS  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")


def test_cube_root() -> None:
    assert answer_deterministic("what is the cube root of 27") == (
        "The answer is 3.")
    assert answer_deterministic("what is the cube root of 125") == (
        "The answer is 5.")
    # The extras skill owns the bare shape ("cube root of 64"),
    # and this backstop answers it identically; a non-perfect
    # cube is rounded to 2 decimals, like the square root.
    assert answer_deterministic("cube root of 64") == (
        "The answer is 4.")
    assert answer_deterministic("what is the cube root of 10") == (
        "The answer is 2.15.")
    # Negatives still fall through to the extras skill (its
    # cbrt handles "cube root of -8" -> -2).
    assert answer_deterministic("what is the cube root of -8") is None


def test_square_cube_of() -> None:
    assert answer_deterministic("what is the square of 12") == (
        "The answer is 144.")
    assert answer_deterministic("what is the square of 15") == (
        "The answer is 225.")
    assert answer_deterministic("what is the cube of 5") == (
        "The answer is 125.")
    assert answer_deterministic("what is the cube of 4") == (
        "The answer is 64.")
    # The bare shapes still answer identically through here;
    # "12 squared" still belongs to _power and is untouched.
    assert answer_deterministic("square of 12") == (
        "The answer is 144.")
    assert answer_deterministic("what is 7 squared") == (
        "The answer is 49.")
    # "cube root of 27" must not be read as "cube of 27".
    assert answer_deterministic("what is the cube root of 27") == (
        "The answer is 3.")


def test_percent_change_word() -> None:
    assert answer_deterministic(
        "percentage increase from 50 to 75") == (
        "From 50 to 75 is a 50 percent increase.")
    assert answer_deterministic(
        "percentage decrease from 100 to 80") == (
        "From 100 to 80 is a 20 percent decrease.")
    assert answer_deterministic(
        "percentage increase from 80 to 100") == (
        "From 80 to 100 is a 25 percent increase.")
    # The extras skill owns the "percent increase" spelling;
    # this handler only fires on "percentage".
    assert answer_deterministic("percent increase from 50 to 75") is None
    # Zero base is not a percent change.
    assert answer_deterministic(
        "percentage increase from 0 to 50") is None


def test_median() -> None:
    assert answer_deterministic("median of 3, 7 and 9") == (
        "The answer is 7.")
    assert answer_deterministic(
        "what is the median of 10, 20, 30 and 40") == (
        "The answer is 25.")
    assert answer_deterministic("median of 5, 1") == (
        "The answer is 3.")
    # Same caps as _average: 2-6 numbers only.
    assert answer_deterministic("median of 7") is None
    assert answer_deterministic(
        "median of 1, 2, 3, 4, 5, 6, 7") is None


def test_factors() -> None:
    assert answer_deterministic("what are the factors of 12") == (
        "The factors of 12 are 1, 2, 3, 4, 6, 12.")
    assert answer_deterministic("factors of 15") == (
        "The factors of 15 are 1, 3, 5, 15.")
    assert answer_deterministic("factors of 7") == (
        "The factors of 7 are 1, 7.")
    # "prime factors of 12" must not be read as plain factors.
    assert answer_deterministic("prime factors of 12") == (
        "The prime factors of 12 are 2, 2, 3.")
    assert answer_deterministic("factors of 0") is None


def test_prime_factors() -> None:
    assert answer_deterministic("prime factors of 12") == (
        "The prime factors of 12 are 2, 2, 3.")
    assert answer_deterministic("prime factors of 30") == (
        "The prime factors of 30 are 2, 3, 5.")
    assert answer_deterministic("prime factors of 17") == (
        "The prime factors of 17 are 17.")
    assert answer_deterministic("prime factors of 100") == (
        "The prime factors of 100 are 2, 2, 5, 5.")
    assert answer_deterministic("prime factors of 1") is None


def test_digit_product() -> None:
    assert answer_deterministic("product of the digits of 123") == (
        "The answer is 6.")
    assert answer_deterministic("product of the digits of 25") == (
        "The answer is 10.")
    # The Hinglish normaliser singularises "digits" to "digit"
    # (Phase 9 finding); both spellings match, as for the sum.
    assert answer_deterministic("product of the digit of 123") == (
        "The answer is 6.")
    # A zero digit zeroes the product; a >12-char string is an
    # ID / phone fragment, not a digit question.
    assert answer_deterministic("product of the digits of 105") == (
        "The answer is 0.")
    assert answer_deterministic(
        "product of the digits of 1234567890123") is None


def test_sum_natural() -> None:
    assert answer_deterministic("sum of numbers from 1 to 100") == (
        "The answer is 5050.")
    assert answer_deterministic(
        "sum of the first 10 natural numbers") == (
        "The answer is 55.")
    assert answer_deterministic("sum of numbers from 1 to 50") == (
        "The answer is 1275.")
    assert answer_deterministic(
        "sum of the first 100 natural numbers") == (
        "The answer is 5050.")


def test_previous_prime() -> None:
    assert answer_deterministic("what is the prime before 17") == (
        "The prime before 17 is 13.")
    assert answer_deterministic("prime number before 29") == (
        "The prime before 29 is 23.")
    assert answer_deterministic("what is the prime before 3") == (
        "The prime before 3 is 2.")
    # No prime below 2; and "is 17 a prime number" has no
    # "before", so it still reaches the extras skill's prime
    # check untouched.
    assert answer_deterministic("what is the prime before 2") is None
    assert answer_deterministic("is 17 a prime number") is None


def test_reverse_number() -> None:
    assert answer_deterministic("reverse of 123") == (
        "The reverse of 123 is 321.")
    assert answer_deterministic("what is the reverse of 456") == (
        "The reverse of 456 is 654.")
    assert answer_deterministic("reverse of 100") == (
        "The reverse of 100 is 001.")
    # A >12-char string is an ID / phone fragment, not a
    # digit question.
    assert answer_deterministic("reverse of 1234567890123") is None


def test_gcd_lcm_three_operands() -> None:
    assert answer_deterministic("lcm of 4, 6 and 8") == (
        "The answer is 24.")
    assert answer_deterministic("gcd of 24, 36 and 48") == (
        "The answer is 12.")
    assert answer_deterministic("lcm of 4, 6, 8") == (
        "The answer is 24.")
    assert answer_deterministic("gcd of 12, 18 and 24") == (
        "The answer is 6.")
    # The two-operand shapes still work exactly as before.
    assert answer_deterministic("gcd of 12 and 18") == (
        "The answer is 6.")
    assert answer_deterministic("what is the lcm of 4 and 6") == (
        "The answer is 12.")
    assert answer_deterministic("gcd of 0, 12 and 18") is None


def test_difference() -> None:
    assert answer_deterministic(
        "what is the difference between 17 and 9") == (
        "The answer is 8.")
    assert answer_deterministic("difference between 100 and 37") == (
        "The answer is 63.")
    # Absolute value: order does not matter.
    assert answer_deterministic(
        "difference between 9 and 17") == (
        "The answer is 8.")
    # No numbers, no match: a definition question falls through.
    assert answer_deterministic(
        "difference between a virus and bacteria") is None


def test_min_max() -> None:
    assert answer_deterministic(
        "what is the largest of 4, 9 and 2") == (
        "The answer is 9.")
    assert answer_deterministic(
        "what is the smallest of 4, 9 and 2") == (
        "The answer is 2.")
    assert answer_deterministic("biggest of 3, 8, 5") == (
        "The answer is 8.")
    assert answer_deterministic("least of 3, 8, 5") == (
        "The answer is 3.")
    # "greatest common divisor" belongs to _gcd_lcm, never here.
    assert answer_deterministic(
        "greatest common divisor of 24 and 36") == (
        "The answer is 12.")


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1292 at Phase 9; Phase 10 added 28 more; Phase 11 added
    # 42 more; Phase 12 added 10 more.
    assert len(prompts) == 1576
    by_id = {p["id"]: p for p in prompts}
    assert NEW_PHASE10_IDS <= set(by_id), NEW_PHASE10_IDS - set(by_id)
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE10_IDS:
        text = " ".join(by_id[pid]["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    for pid in NEW_PHASE10_IDS:
        assert not by_id[pid].get("llm_fallback"), pid
        assert by_id[pid]["mode"] == "contains", pid
        assert by_id[pid]["category"] == "math", pid


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 10 expansion."""
    prompts = _load_prompts()
    counts = {}
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["math"] == 178
    assert counts["convert"] == 32
