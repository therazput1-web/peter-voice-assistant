"""PETER 6.0 Phase 11, workstream B — benchmark + deterministic expansion.

Unit tests for the new deterministic handlers in
``peter/deterministic.py`` (speed / distance / time, geometry
area-perimeter-volume, mode, range, divisibility, perfect
square/cube, primes between, compound-interest and EMI
backstops, "N to the power of M") plus the prompt-set checks
for the 42 new tuning prompts (sp01-sp02, tt01-tt02,
ds01-ds02, ra01-ra02, rp01-rp02, sa01-sa02, qp01-qp02,
ta01-ta02, ca01-ca02, cf01-cf02, vc01-vc02, vb01-vb02,
mo01-mo02, rg01-rg02, db01-db02, ps01-ps02, cu01-cu02,
pb01-pb02, ci01-ci02, em01-em02, pw01-pw02), 1320 -> 1362
total, math 61 -> 103. No microphone, model or network
needed here: the handlers are pure functions of the
normalised query, and the prompt tests load the prompt file
and check structure only. Live behaviour of every new prompt
was probe-verified through the real text-mode Assistant
before it was added (see
~/workspace/peter-phase60-11/benchmark/probe_phase11.log —
42/42 passed).
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from peter.deterministic import answer_deterministic  # noqa: E402
from tests.test_benchmark_prompts import NEW_PHASE11_IDS  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")


def test_speed() -> None:
    assert answer_deterministic(
        "what is the speed of a car that travels 120 km in 2 hours"
    ) == "The speed is 60 km per hour."
    assert answer_deterministic(
        "a train travels 180 km in 3 hours, what is its speed"
    ) == "The speed is 60 km per hour."
    # The "distance is ... and time is ..." shape, which the
    # clock previously answered ("It is 05:23 AM").
    assert answer_deterministic(
        "what is the speed if distance is 120 km and time is 2 hours"
    ) == "The speed is 60 km per hour."
    # Miles stay miles; a non-integer speed rounds to 2 decimals.
    assert answer_deterministic(
        "what is the speed of a car that travels 100 miles in 2 hours"
    ) == "The speed is 50 miles per hour."
    assert answer_deterministic(
        "what is the speed of a car that travels 100 km in 3 hours"
    ) == "The speed is 33.33 km per hour."
    # No time, no match: "speed test" and bare "speed" fall through.
    assert answer_deterministic("speed test") is None
    assert answer_deterministic("what is the speed") is None


def test_travel_time() -> None:
    assert answer_deterministic(
        "how long does it take to travel 120 km at 60 km per hour"
    ) == "It takes 2 hours."
    assert answer_deterministic(
        "how much time does it take to cover 150 km at 50 km per hour"
    ) == "It takes 3 hours."
    # Singular hour; fractional hours round to 2 decimals.
    assert answer_deterministic(
        "how long does it take to travel 60 km at 60 km per hour"
    ) == "It takes 1 hour."
    assert answer_deterministic(
        "how long does it take to travel 100 km at 60 km per hour"
    ) == "It takes 1.67 hours."
    # Zero speed is not a travel time.
    assert answer_deterministic(
        "how long does it take to travel 120 km at 0 km per hour"
    ) is None


def test_travel_distance() -> None:
    assert answer_deterministic(
        "how far does a car travel at 60 km per hour in 2 hours"
    ) == "The answer is 120 km."
    assert answer_deterministic(
        "how far does a train travel at 80 km per hour in 3 hours"
    ) == "The answer is 240 km."
    assert answer_deterministic(
        "how far does a car travel at 50 miles per hour in 2 hours"
    ) == "The answer is 100 miles."
    # The _WORD_RATE_RE shape ("travels 15 km in 1 hour ...
    # how far ... in 3 hours") is a different phrasing and is
    # untouched by this handler.
    assert answer_deterministic(
        "a cyclist rides 15 km in 1 hour, how far in 3 hours"
    ) == "The answer is 45."


def test_geometry_rectangle() -> None:
    assert answer_deterministic(
        "what is the area of a rectangle with length 5 and width 4"
    ) == "The area is 20 square units."
    assert answer_deterministic(
        "what is the area of a rectangle with length 10 and width 3"
    ) == "The area is 30 square units."
    assert answer_deterministic(
        "what is the perimeter of a rectangle with length 5 and width 4"
    ) == "The perimeter is 18 units."
    assert answer_deterministic(
        "what is the perimeter of a rectangle with length 7 and width 3"
    ) == "The perimeter is 20 units."
    # Comma-separated dimensions work too.
    assert answer_deterministic(
        "what is the area of a rectangle with length 5, width 4"
    ) == "The area is 20 square units."


def test_geometry_square_triangle() -> None:
    assert answer_deterministic(
        "what is the area of a square with side 6"
    ) == "The area is 36 square units."
    assert answer_deterministic(
        "what is the area of a square with side 9"
    ) == "The area is 81 square units."
    assert answer_deterministic(
        "what is the perimeter of a square with side 5"
    ) == "The perimeter is 20 units."
    assert answer_deterministic(
        "what is the perimeter of a square with side 8"
    ) == "The perimeter is 32 units."
    assert answer_deterministic(
        "what is the area of a triangle with base 10 and height 4"
    ) == "The area is 20 square units."
    assert answer_deterministic(
        "what is the area of a triangle with base 6 and height 7"
    ) == "The area is 21 square units."


def test_geometry_circle() -> None:
    assert answer_deterministic(
        "what is the area of a circle with radius 7"
    ) == "The area is 153.94 square units."
    assert answer_deterministic(
        "what is the area of a circle with radius 10"
    ) == "The area is 314.16 square units."
    assert answer_deterministic(
        "what is the circumference of a circle with radius 7"
    ) == "The circumference is 43.98 units."
    assert answer_deterministic(
        "what is the circumference of a circle with radius 10"
    ) == "The circumference is 62.83 units."


def test_geometry_volume() -> None:
    assert answer_deterministic(
        "what is the volume of a cube with side 4"
    ) == "The volume is 64 cubic units."
    assert answer_deterministic(
        "what is the volume of a cube with side 3"
    ) == "The volume is 27 cubic units."
    assert answer_deterministic(
        "what is the volume of a cuboid with length 3, width 4 "
        "and height 5"
    ) == "The volume is 60 cubic units."
    assert answer_deterministic(
        "what is the volume of a cuboid with length 2, width 3 "
        "and height 4"
    ) == "The volume is 24 cubic units."
    # The Hinglish normaliser rewrites "cuboid" as "cubed"
    # before this module sees the query (discovery-probe
    # finding); the handler accepts that spelling too.
    assert answer_deterministic(
        "what is the volume of a cubed with length 3, width 4 "
        "and height 5"
    ) == "The volume is 60 cubic units."
    # "3 cubed" is still _power's shape, never a volume.
    assert answer_deterministic("what is 3 cubed") == (
        "The answer is 27.")


def test_mode() -> None:
    assert answer_deterministic(
        "what is the mode of 2, 3, 3 and 5") == "The mode is 3."
    assert answer_deterministic(
        "what is the mode of 1, 4, 4, 6 and 4") == (
        "The mode is 4.")
    # A tied list and an all-unique list have no single mode,
    # so they fall through instead of guessing.
    assert answer_deterministic(
        "what is the mode of 1, 2, 2, 3, 3") is None
    assert answer_deterministic(
        "what is the mode of 1, 2, 3") is None
    # Same caps as _average / _median: 2-6 numbers only.
    assert answer_deterministic("what is the mode of 5") is None


def test_range_list() -> None:
    assert answer_deterministic(
        "what is the range of 4, 9 and 2") == "The range is 7."
    assert answer_deterministic(
        "what is the range of 10, 3, 8 and 15") == (
        "The range is 12.")
    # Same caps as _average / _median.
    assert answer_deterministic("what is the range of 5") is None
    assert answer_deterministic(
        "what is the range of 1, 2, 3, 4, 5, 6, 7") is None


def test_divisible() -> None:
    assert answer_deterministic("is 15 divisible by 3") == (
        "Yes, 15 is divisible by 3.")
    assert answer_deterministic("is 17 divisible by 5") == (
        "No, 17 is not divisible by 5.")
    assert answer_deterministic("is 100 divisible by 10") == (
        "Yes, 100 is divisible by 10.")
    # Division by zero is not a check.
    assert answer_deterministic("is 15 divisible by 0") is None


def test_perfect_square_cube() -> None:
    assert answer_deterministic("is 144 a perfect square") == (
        "Yes, 144 is a perfect square.")
    assert answer_deterministic("is 50 a perfect square") == (
        "No, 50 is not a perfect square.")
    assert answer_deterministic("is 1 a perfect square") == (
        "Yes, 1 is a perfect square.")
    assert answer_deterministic("is 27 a perfect cube") == (
        "Yes, 27 is a perfect cube.")
    assert answer_deterministic("is 20 a perfect cube") == (
        "No, 20 is not a perfect cube.")
    assert answer_deterministic("is 64 a perfect cube") == (
        "Yes, 64 is a perfect cube.")
    # "square root of 144" is the _square_root shape, untouched.
    assert answer_deterministic("what is the square root of 144") == (
        "The answer is 12.")


def test_primes_between() -> None:
    assert answer_deterministic(
        "how many prime numbers are there between 1 and 20") == (
        "There are 8 prime numbers between 1 and 20.")
    assert answer_deterministic(
        "how many prime numbers are there between 10 and 30") == (
        "There are 6 prime numbers between 10 and 30.")
    # Endpoints are exclusive: between 2 and 3 there is none.
    assert answer_deterministic(
        "how many prime numbers are there between 2 and 3") == (
        "There are 0 prime numbers between 2 and 3.")
    # Singular wording for exactly one prime.
    assert answer_deterministic(
        "how many prime numbers are there between 1 and 3") == (
        "There is 1 prime number between 1 and 3.")
    # The Hinglish normaliser singularises "numbers" to "number"
    # (see _PRIMES_BETWEEN_RE); both spellings match.
    assert answer_deterministic(
        "how many prime number are there between 1 and 20") == (
        "There are 8 prime numbers between 1 and 20.")
    # Reversed or equal bounds are not a range.
    assert answer_deterministic(
        "how many prime numbers are there between 20 and 1") is None
    # "is 17 a prime number" has no "between", so it still
    # reaches the extras skill's prime check untouched.
    assert answer_deterministic("is 17 a prime number") is None


def test_compound_interest() -> None:
    assert answer_deterministic(
        "what is the compound interest on 1000 at 10 percent "
        "for 2 years") == (
        "Compound interest is 210. Total amount: 1210.")
    assert answer_deterministic(
        "what is the compound interest on 2000 at 5 percent "
        "for 3 years") == (
        "Compound interest is 315.25. Total amount: 2315.25.")
    # The bare shape answers identically through here (the
    # extras skill owns it, this is the backstop); the simple
    # shape is untouched.
    assert answer_deterministic(
        "compound interest 1000 at 10 percent for 2 years") == (
        "Compound interest is 210. Total amount: 1210.")
    assert answer_deterministic(
        "what is the simple interest on 1000 at 5 percent "
        "for 2 years") == "The answer is 100."


def test_emi() -> None:
    assert answer_deterministic(
        "what is the emi on 100000 at 10 percent for 2 years") == (
        "EMI is 4614.49 per month. Total interest: 10747.82, "
        "total payment: 110747.82.")
    assert answer_deterministic(
        "what is the emi on 50000 at 12 percent for 1 year") == (
        "EMI is 4442.44 per month. Total interest: 3309.27, "
        "total payment: 53309.27.")
    # Months tenure works too; the bare shape answers
    # identically through here (the extras skill owns it).
    assert answer_deterministic(
        "what is the emi on 100000 at 10 percent for 24 months"
    ) == (
        "EMI is 4614.49 per month. Total interest: 10747.82, "
        "total payment: 110747.82.")
    assert answer_deterministic(
        "emi 500000 at 10 percent for 5 years") == (
        "EMI is 10623.52 per month. Total interest: 137411.34, "
        "total payment: 637411.34.")
    # Zero rate is a plain split; zero tenure is refused.
    assert answer_deterministic(
        "what is the emi on 12000 at 0 percent for 1 year") == (
        "EMI is 1000 per month. Total interest: 0, "
        "total payment: 12000.")
    assert answer_deterministic(
        "what is the emi on 100000 at 10 percent for 0 years"
    ) is None


def test_power_of() -> None:
    assert answer_deterministic("what is 3 to the power of 4") == (
        "The answer is 81.")
    assert answer_deterministic("what is 2 to the power of 10") == (
        "The answer is 1024.")
    assert answer_deterministic("what is 5 to the power of 0") == (
        "The answer is 1.")
    assert answer_deterministic("what is 2 to the power of -2") == (
        "The answer is 0.25.")
    # "0 to the power of 0" and an exponent over 10 fall through.
    assert answer_deterministic("what is 0 to the power of 0") is None
    assert answer_deterministic(
        "what is 2 to the power of 11") is None
    # The "squared" / "cubed" shapes still belong to _power.
    assert answer_deterministic("what is 7 squared") == (
        "The answer is 49.")


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1320 at Phase 10; Phase 11 added 42 more; Phase 12 added
    # 10 more.
    assert len(prompts) == 1467
    by_id = {p["id"]: p for p in prompts}
    assert NEW_PHASE11_IDS <= set(by_id), NEW_PHASE11_IDS - set(by_id)
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE11_IDS:
        text = " ".join(by_id[pid]["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    for pid in NEW_PHASE11_IDS:
        assert not by_id[pid].get("llm_fallback"), pid
        assert by_id[pid]["mode"] == "contains", pid
        assert by_id[pid]["category"] == "math", pid


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 11 expansion."""
    prompts = _load_prompts()
    counts = {}
    # Phase 8 added 41 more (rs121-rs135, td01-td06, hi01-hi04,
    # gf01-gf02, hg01-hg06, ar21-ar24, cv17-cv20).
    # Phase 9 added 26 more (fa01-fa04, gc01-gc04, np01-np02,
    # dg01-dg04, rm01-rm02, cv21-cv30).
    # Phase 10 added 28 more (cr01-cr02, sq01-sq02, cb01-cb02,
    # pc01-pc02, md01-md02, ft01-ft02, pf01-pf02, pd01-pd02,
    # sn01-sn02, pp01-pp02, rv01-rv02, gc05-gc06, df01-df02,
    # mm01-mm02).
    # Phase 11 added 42 more (sp01-sp02, tt01-tt02, ds01-ds02,
    # ra01-ra02, rp01-rp02, sa01-sa02, qp01-qp02, ta01-ta02,
    # ca01-ca02, cf01-cf02, vc01-vc02, vb01-vb02, mo01-mo02,
    # rg01-rg02, db01-db02, ps01-ps02, cu01-cu02, pb01-pb02,
    # ci01-ci02, em01-em02, pw01-pw02).
    # Phase 12 added 10 more (dy01-dy10).
    # Phase 12 workstream 1 added 43 more (mc01-mc08, dz01-dz02,
    # sc01-sc02, nt01-nt02, sf01-sf02, fd01-fd03, fo01-fo02,
    # pg01-pg03, se01-se02, ct01-ct02, lk01-lk03, pm01-pm02,
    # sl01-sl02, cp01-cp02, so01-so02, ml01-ml02, cd01-cd02).
    assert len(prompts) == 1467
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["math"] == 176, f"math {counts['math']} != 156"
