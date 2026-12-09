"""PETER 6.0 Phase 8, workstream D — deterministic expansion.

Unit tests for the five new deterministic handlers in
``peter/deterministic.py`` (fractions/multiples, integer remainder,
months <-> years, parity in the "is N odd or even" / "is N even"
shapes, square root). No microphone, model or network needed: the
handlers are pure functions of the normalised query.
"""

from __future__ import annotations

from peter.deterministic import answer_deterministic


def test_fraction_multiple() -> None:
    assert answer_deterministic("what is half of 50") == (
        "The answer is 25.")
    assert answer_deterministic("what is a quarter of 80") == (
        "The answer is 20.")
    assert answer_deterministic("what is a third of 90") == (
        "The answer is 30.")
    assert answer_deterministic("what is double of 12") == (
        "The answer is 24.")
    assert answer_deterministic("what is triple of 5") == (
        "The answer is 15.")
    # Non-whole results round to 2 decimals, like the other
    # converters ("half of 7" -> 3.5, "a third of 10" -> 3.33).
    assert answer_deterministic("what is half of 7") == (
        "The answer is 3.5.")
    assert answer_deterministic("what is a third of 10") == (
        "The answer is 3.33.")
    # The bare "of" without a fraction word is not a sum.
    assert answer_deterministic("what is of 50") is None


def test_remainder() -> None:
    assert answer_deterministic(
        "what is the remainder when 17 is divided by 5") == (
        "The answer is 2.")
    assert answer_deterministic(
        "what is the remainder when 20 is divided by 6") == (
        "The answer is 2.")
    assert answer_deterministic(
        "what is the remainder when 10 is divided by 2") == (
        "The answer is 0.")
    # Division by zero is not deterministic here; a decimal
    # remainder is not a spoken question.
    assert answer_deterministic(
        "what is the remainder when 10 is divided by 0") is None
    assert answer_deterministic(
        "what is the remainder when 10.5 is divided by 2") is None
    # Bare "17 divided by 5" is the plain-arithmetic backstop's
    # (3.4), not a remainder question — the remainder needs the
    # "remainder when" lead to route here at all.
    assert answer_deterministic("17 divided by 5") == (
        "The answer is 3.4.")


def test_year_month_convert() -> None:
    assert answer_deterministic(
        "how many months are there in 3 years") == "The answer is 36."
    assert answer_deterministic(
        "how many years are there in 24 months") == "The answer is 2."
    assert answer_deterministic("how many months in 2 years") == (
        "The answer is 24.")
    assert answer_deterministic(
        "how many years are there in 18 months") == (
        "The answer is 1.5.")
    # Same unit both sides is still exact (3 months in 3 months).
    assert answer_deterministic(
        "how many months are there in 3 months") == "The answer is 3."


def test_even_odd() -> None:
    assert answer_deterministic("is 17 odd or even") == "17 is odd."
    assert answer_deterministic("is 24 odd or even") == "24 is even."
    assert answer_deterministic("is 24 even") == "Yes, 24 is even."
    assert answer_deterministic("is 17 odd") == "Yes, 17 is odd."
    assert answer_deterministic("is 24 odd") == "No, 24 is even."
    assert answer_deterministic("is 17 even") == "No, 17 is odd."
    # Negatives keep their parity; decimals have none.
    assert answer_deterministic("is -3 odd or even") == "-3 is odd."
    assert answer_deterministic("is 2.5 odd or even") is None
    # The extras skill owns the "N even or odd" shape — this
    # module must not answer it (it would change the wording
    # from "14 is even." to "The answer is ...", which it is not).
    assert answer_deterministic("even or odd 14") is None


def test_square_root() -> None:
    # The "what is" phrasing fell through to the web / LLM
    # (rs134 answered with a Wikipedia excerpt); the bare shape
    # already reached the extras skill, and now both answer here
    # first with the same number.
    assert answer_deterministic("what is the square root of 81") == (
        "The answer is 9.")
    assert answer_deterministic("square root of 144") == (
        "The answer is 12.")
    # Non-perfect squares round to 2 decimals, like the other
    # converters.
    assert answer_deterministic("what is the square root of 2") == (
        "The answer is 1.41.")
    # A negative base has no real root and still falls through
    # to the extras skill (its sqrt_negative reply).
    assert answer_deterministic("square root of -4") is None
