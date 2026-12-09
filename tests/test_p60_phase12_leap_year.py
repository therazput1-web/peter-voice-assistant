"""PETER 6.0 Phase 12, workstream 2 — leap-year-aware days-in-year.

Unit tests for the new deterministic handler
``peter.deterministic._days_in_year`` (named years, the bare
"how many days in a year", "how many days are there in a leap
year") plus the prompt-set checks for the 10 new tuning
prompts (dy01-dy10), 1362 -> 1372 total, math 103 -> 113.
No microphone, model or network needed here: the handler is a
pure function of the normalised query, and the prompt tests
load the prompt file and check structure only. Live behaviour
of every new prompt was probe-verified through the real
text-mode Assistant before it was added (see
~/workspace/peter-phase60-12/leap-year/probe_phase12.log —
10/10 passed).
"""

from __future__ import annotations

import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from peter.deterministic import answer_deterministic  # noqa: E402
from tests.test_benchmark_prompts import NEW_PHASE12_IDS  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")


def test_days_in_named_year() -> None:
    assert answer_deterministic("how many days in 2024") == (
        "There are 366 days in 2024. 2024 is a leap year.")
    assert answer_deterministic("how many days in 2025") == (
        "There are 365 days in 2025.")
    # "are there" and bare "days in" shapes answer the same.
    assert answer_deterministic("how many days are there in 2028") == (
        "There are 366 days in 2028. 2028 is a leap year.")
    assert answer_deterministic("days in 2024") == (
        "There are 366 days in 2024. 2024 is a leap year.")
    # "the year" / "year" and "does ... have" phrasings.
    assert answer_deterministic("how many days in the year 2024") == (
        "There are 366 days in 2024. 2024 is a leap year.")
    assert answer_deterministic("how many days in year 2024") == (
        "There are 366 days in 2024. 2024 is a leap year.")
    assert answer_deterministic("how many days does 2028 have") == (
        "There are 366 days in 2028. 2028 is a leap year.")
    assert answer_deterministic("how many days does the year 2025 have") == (
        "There are 365 days in 2025.")


def test_days_in_year_century_rule() -> None:
    # 2000 is a leap year (divisible by 400); 1900 and 2100 are
    # not (divisible by 100 but not by 400) — the rule the
    # extras leap-year check shares.
    assert answer_deterministic("how many days are there in 2000") == (
        "There are 366 days in 2000. 2000 is a leap year.")
    assert answer_deterministic("how many days are there in 1900") == (
        "There are 365 days in 1900.")
    assert answer_deterministic("how many days are there in 2100") == (
        "There are 365 days in 2100.")
    # Far-future named years still answer: 9999 is not a leap year.
    assert answer_deterministic("how many days in 9999") == (
        "There are 365 days in 9999.")


def test_days_in_a_year_names_current_year() -> None:
    # The bare form never leaves the year unnamed: it answers
    # for the current year and adds the leap-year note.
    year = datetime.date.today().year
    days = 366 if year % 400 == 0 or (
        year % 4 == 0 and year % 100 != 0) else 365
    assert answer_deterministic("how many days in a year") == (
        f"There are {days} days in {year}. "
        f"Leap years have 366 days.")
    assert answer_deterministic("how many days are there in a year") == (
        f"There are {days} days in {year}. "
        f"Leap years have 366 days.")


def test_days_in_a_leap_year() -> None:
    assert answer_deterministic(
        "how many days are there in a leap year") == (
        "There are 366 days in a leap year.")
    assert answer_deterministic("days in a leap year") == (
        "There are 366 days in a leap year.")


def test_days_in_year_invalid_and_spans_fall_through() -> None:
    # A span of years is still not deterministic (Phase 10 note):
    # "in 2 years" has no four-digit year, so it falls through.
    assert answer_deterministic("how many days are there in 2 years") is None
    assert answer_deterministic("how many days are there in 3 years") is None
    # Two-digit and five-digit "years" are not years here.
    assert answer_deterministic("how many days in 24") is None
    assert answer_deterministic("how many days in 10000") is None
    # Year 0 is not a Gregorian year.
    assert answer_deterministic("how many days in 0000") is None
    # "is 2024 a leap year" is not a days question: it falls
    # through to the extras skill's leap-year check.
    assert answer_deterministic("is 2024 a leap year") is None


def test_days_in_month_unchanged() -> None:
    # The month handler still owns "days in <month> <year>", and
    # February of a leap year is still 29 days.
    assert answer_deterministic("how many days in february 2024") == (
        "There are 29 days in February 2024.")
    assert answer_deterministic(
        "how many days are there in february 2028") == (
        "There are 29 days in February 2028.")
    assert answer_deterministic("how many days in february 2025") == (
        "There are 28 days in February 2025.")


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1362 at Phase 11; Phase 12 added 10 more.
    assert len(prompts) == 1435
    by_id = {p["id"]: p for p in prompts}
    assert NEW_PHASE12_IDS <= set(by_id), NEW_PHASE12_IDS - set(by_id)
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE12_IDS:
        text = " ".join(by_id[pid]["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    for pid in NEW_PHASE12_IDS:
        assert not by_id[pid].get("llm_fallback"), pid
        assert by_id[pid]["mode"] == "contains", pid
        assert by_id[pid]["category"] == "math", pid


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 12 expansion."""
    prompts = _load_prompts()
    counts: dict[str, int] = {}
    # Phase 12 added 10 more (dy01-dy10).
    # Phase 12 workstream 1 added 43 more (mc01-mc08, dz01-dz02,
    # sc01-sc02, nt01-nt02, sf01-sf02, fd01-fd03, fo01-fo02,
    # pg01-pg03, se01-se02, ct01-ct02, lk01-lk03, pm01-pm02,
    # sl01-sl02, cp01-cp02, so01-so02, ml01-ml02, cd01-cd02).
    assert len(prompts) == 1435
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["math"] == 176, f"math {counts['math']} != 156"
