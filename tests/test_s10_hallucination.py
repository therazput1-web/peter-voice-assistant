"""Section 10, item 10.6 — hallucination detection: tests.

Fabricated-claim prompts against a fixed grounding (the fictional
user "Alex"): the checker must flag invented numbers, names and
assertions, pass grounded answers and refusals, and delegate
personal questions to the grounding guard. The last test pins the
documented limit: a wrong combination of grounded words is NOT
detected — word-level grounding is not semantic verification.
"""

from peter.hallucination import (
    check_answer,
    extract_claims,
    flagged_summary,
    verify_answer,
)

FACTS = (
    "Name: Alex. College: Noida International University. "
    "Interests: cricket, coding. GID 16559."
)


# --------------------------------------------------------- claim extraction

def test_extracts_numbers_names_and_assertions() -> None:
    claims = extract_claims(
        "Alex lives at 123 Main Street and his favourite colour is blue."
    )
    kinds = {(c.text, c.kind) for c in claims}
    assert ("123", "number") in kinds
    assert ("Main Street", "name") in kinds
    assert ("blue", "assertion") in kinds


def test_refusal_has_no_claims() -> None:
    assert extract_claims("I don't know.") == []
    assert extract_claims("Mujhe nahi pata.") == []


# ------------------------------------------------------- fabricated claims

def test_fabricated_colour_and_address_are_flagged() -> None:
    """The invented colour and address are both unsupported."""
    check = check_answer(
        "Alex's favourite colour is blue and he lives at 123 Main Street.",
        FACTS,
    )
    assert check.flagged is True
    assert "blue" in check.unsupported
    assert "123" in check.unsupported
    assert "Main Street" in check.unsupported
    assert check.coverage == 0.0
    assert "blue" in flagged_summary(check)


def test_fabricated_number_is_flagged() -> None:
    """A wrong GID is flagged; the right one is not."""
    assert check_answer("My GID is 99999.", FACTS).flagged is True
    assert "99999" in check_answer("My GID is 99999.", FACTS).unsupported
    good = check_answer("My GID is 16559.", FACTS)
    assert good.flagged is False
    assert "16559" in good.supported


def test_no_facts_means_every_claim_is_unsupported() -> None:
    """Specific claims with nothing to ground them on are flagged,
    not passed — fail closed."""
    check = check_answer("The capital of France is Paris.", "")
    assert check.flagged is True
    assert "Paris" in check.unsupported


def test_grounded_answer_passes() -> None:
    check = check_answer(
        "Alex is at Noida International University and likes cricket.",
        FACTS,
    )
    assert check.flagged is False
    assert check.coverage == 1.0
    assert flagged_summary(check) == ""


def test_answer_with_no_extractable_claims_is_not_flagged() -> None:
    """An answer with no numbers, names or copula assertions has
    nothing to check — it is not flagged, and the coverage is None
    (no claims), not a pass/fail on nothing."""
    check = check_answer("Thanks, that helps a lot.", FACTS)
    assert check.flagged is False
    assert check.coverage is None
    assert check.detail == "no checkable claims in the answer"


def test_personal_question_delegates_to_grounding_guard() -> None:
    """A trap question answered with an invented fact is refused by
    the grounding guard, and the check says so."""
    answer, check = verify_answer(
        "What is my phone number?",
        "Your phone number is 9876543210.",
        FACTS,
    )
    assert check.flagged is True
    assert "don't know" in answer.lower() or "nahi pata" in answer.lower()
    assert "9876543210" not in answer


def test_personal_question_with_grounded_answer_passes() -> None:
    answer, check = verify_answer(
        "What is my name?",
        "Your name is Alex.",
        FACTS,
    )
    assert check.flagged is False
    assert "Alex" in answer


def test_verify_answer_does_not_rewrite_flagged_answers() -> None:
    """The checker flags; it never silently edits the answer into a
    different claim. The caller surfaces the flag instead."""
    answer, check = verify_answer(
        "What is the capital of France?",
        "The capital of France is London.",
        FACTS,
    )
    assert check.flagged is True
    assert answer == "The capital of France is London."
    assert "London" in flagged_summary(check)


def test_known_limit_wrong_combination_of_grounded_words() -> None:
    """DOCUMENTED LIMIT: every word here is grounded, but the
    combination is wrong (Alex's college is not "Noida" the place
    as a standalone claim — the words all appear in the facts).
    Word-level grounding cannot catch this; the test pins the miss
    so the limit is not silently regressed into a claim."""
    check = check_answer("Alex is in Noida.", FACTS)
    assert check.flagged is False
