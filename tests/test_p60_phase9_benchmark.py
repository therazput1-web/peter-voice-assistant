"""PETER 6.0 Phase 9, workstream 4 — benchmark + deterministic expansion.

Unit tests for the five new deterministic handlers in
``peter/deterministic.py`` (factorial, GCD/LCM, next prime, digit
sum/count, Roman numerals) and the data-unit table in
``peter/features.py``, plus prompt-set checks for the 26 new
tuning prompts (fa01-fa04, gc01-gc04, np01-np02, dg01-dg04,
rm01-rm02, cv21-cv30), 1266 -> 1292 total. No microphone, model
or network needed here: the handlers are pure functions of the
normalised query, and the prompt tests load the prompt file and
check structure only. Live behaviour of every new prompt was
probe-verified through the real text-mode Assistant before it
was added (see ~/workspace/peter-phase60-9/benchmark/
probe_phase9.log — 26/26 passed).
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from peter.deterministic import answer_deterministic  # noqa: E402
from peter.features import convert_units  # noqa: E402
from tests.test_benchmark_prompts import NEW_PHASE9_IDS  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")


def test_factorial() -> None:
    assert answer_deterministic("what is 5 factorial") == (
        "The answer is 120.")
    assert answer_deterministic("factorial of 6") == (
        "The answer is 720.")
    assert answer_deterministic("what is 3 factorial") == (
        "The answer is 6.")
    assert answer_deterministic("what is 10 factorial") == (
        "The answer is 3628800.")
    # 0! is 1; 21! is a 20-digit number nobody wants read aloud,
    # so the cap returns None and the query falls through.
    assert answer_deterministic("what is 0 factorial") == (
        "The answer is 1.")
    assert answer_deterministic("what is 21 factorial") is None


def test_gcd_lcm() -> None:
    assert answer_deterministic("gcd of 12 and 18") == (
        "The answer is 6.")
    assert answer_deterministic("what is the lcm of 4 and 6") == (
        "The answer is 12.")
    assert answer_deterministic(
        "greatest common divisor of 24 and 36") == (
        "The answer is 12.")
    assert answer_deterministic(
        "lowest common multiple of 8 and 12") == (
        "The answer is 24.")
    # The Hinglish normaliser rewrites "gcd" to "good" before the
    # deterministic call, so the handler accepts that form too
    # ("good of 12 and 18" is not a phrase anywhere else).
    assert answer_deterministic("good of 12 and 18") == (
        "The answer is 6.")
    # Zero is not a GCD/LCM question; a bare "12 and 18" is not
    # one either.
    assert answer_deterministic("gcd of 0 and 18") is None
    assert answer_deterministic("12 and 18") is None


def test_next_prime() -> None:
    assert answer_deterministic("what is the next prime after 17") == (
        "The next prime after 17 is 19.")
    assert answer_deterministic("prime after 29") == (
        "The next prime after 29 is 31.")
    assert answer_deterministic("what is the next prime after 2") == (
        "The next prime after 2 is 3.")
    # The "after" is what routes here: "is 17 a prime number"
    # has none, so it still reaches the extras skill's prime
    # check (ma01-ma05) untouched.
    assert answer_deterministic("is 17 a prime number") is None


def test_digit_ops() -> None:
    assert answer_deterministic("sum of the digits of 123") == (
        "The answer is 6.")
    assert answer_deterministic("sum of the digits of 999") == (
        "The answer is 27.")
    assert answer_deterministic("how many digits are in 12345") == (
        "The answer is 5.")
    assert answer_deterministic("how many digits are in 1000") == (
        "The answer is 4.")
    # The Hinglish normaliser singularises "digits" to "digit"
    # before the deterministic call, so both spellings match.
    assert answer_deterministic("sum of the digit of 123") == (
        "The answer is 6.")
    assert answer_deterministic("how many digit are in 12345") == (
        "The answer is 5.")
    # A digit string longer than 12 chars is an ID / phone
    # fragment, not a digit question.
    assert answer_deterministic(
        "sum of the digits of 1234567890123") is None


def test_roman_numeral() -> None:
    assert answer_deterministic("what is 14 in roman numerals") == (
        "14 in Roman numerals is XIV.")
    assert answer_deterministic("roman numeral for 29") == (
        "29 in Roman numerals is XXIX.")
    assert answer_deterministic("what is 4 in roman numerals") == (
        "4 in Roman numerals is IV.")
    assert answer_deterministic("what is 1999 in roman numerals") == (
        "1999 in Roman numerals is MCMXCIX.")
    # Roman numerals stop at 3999; 0 has no Roman numeral.
    assert answer_deterministic("what is 4000 in roman numerals") is None
    assert answer_deterministic("what is 0 in roman numerals") is None


def test_data_units() -> None:
    # Binary (1 KB = 1024 B), the OS convention.
    assert convert_units(2, "gigabytes", "megabytes") == 2048.0
    assert convert_units(1024, "megabytes", "gigabytes") == 1.0
    assert convert_units(1, "terabyte", "gigabytes") == 1024.0
    assert convert_units(512, "kilobytes", "megabytes") == 0.5
    assert convert_units(2048, "kilobytes", "megabytes") == 2.0
    assert convert_units(1, "gigabyte", "bytes") == 1024.0 ** 3
    # Short forms and plurals share the table; a data unit and a
    # length unit are still not convertible.
    assert convert_units(1, "gb", "mb") == 1024.0
    assert convert_units(1, "gigabytes", "miles") is None


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1266 at Phase 8; Phase 9 added 26 more; Phase 10 added
    # 28 more (cr01-cr02, sq01-sq02, cb01-cb02, pc01-pc02,
    # md01-md02, ft01-ft02, pf01-pf02, pd01-pd02, sn01-sn02,
    # pp01-pp02, rv01-rv02, gc05-gc06, df01-df02, mm01-mm02).
    # Phase 11 added 42 more (sp01-sp02, tt01-tt02, ds01-ds02,
    # ra01-ra02, rp01-rp02, sa01-sa02, qp01-qp02, ta01-ta02,
    # ca01-ca02, cf01-cf02, vc01-vc02, vb01-vb02, mo01-mo02,
    # rg01-rg02, db01-db02, ps01-ps02, cu01-cu02, pb01-pb02,
    # ci01-ci02, em01-em02, pw01-pw02); Phase 12 added 10 more
    # (dy01-dy10).
    assert len(prompts) == 1435
    by_id = {p["id"]: p for p in prompts}
    assert NEW_PHASE9_IDS <= set(by_id), NEW_PHASE9_IDS - set(by_id)
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE9_IDS:
        text = " ".join(by_id[pid]["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    for pid in NEW_PHASE9_IDS:
        assert not by_id[pid].get("llm_fallback"), pid
        assert by_id[pid]["mode"] == "contains", pid


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 9 expansion.

    Phase 10 added 28 more math prompts (math 33 -> 61);
    Phase 11 added 42 more math prompts (math 61 -> 103);
    Phase 12 added 10 more math prompts (math 103 -> 113);
    Phase 12 workstream 1 added 43 more math prompts
    (math 113 -> 156); convert is unchanged at 32.
    """
    prompts = _load_prompts()
    counts = {}
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["math"] == 176
    assert counts["convert"] == 32
