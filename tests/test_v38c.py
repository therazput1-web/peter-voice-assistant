"""Tests for v3.8.0 Worker D: extra quiz banks for the remaining BCA
subjects (50 questions each).

Banks covered here (and only here — the older banks are covered by
``test_v34.py::test_quiz_banks_ship`` and any banks added by other
v3.8.0 workers are covered by their own test files):

- java.json — Java Programming
- webtechnologies.json — Web Technologies (HTML/CSS/JS)
- computerarchitecture.json — Computer Architecture & Organisation
- discretemathematics.json — Discrete Mathematics
- softwareengineering.json — Software Engineering

Run:  python -m pytest tests/test_v38c.py -q
No microphone, speaker, model, or internet needed: the banks are
static JSON validated through ``peter.quiz.load_bank``.

Every question is a standard textbook-level syllabus question with a
verifiably correct answer; any question whose answer was uncertain
was dropped rather than guessed (see the v3.8.0 Worker D report).
"""

import os

import pytest

from peter.quiz import QuizSession, check_answer, list_subjects, load_bank

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
QUIZ_DIR = os.path.join(REPO_ROOT, "quiz")

#: The five banks added by Worker D: file stem -> human subject name.
NEW_BANKS = {
    "java": "Java Programming",
    "webtechnologies": "Web Technologies",
    "computerarchitecture": "Computer Architecture & Organisation",
    "discretemathematics": "Discrete Mathematics",
    "softwareengineering": "Software Engineering",
}

EXPECTED_COUNT = 50


# ------------------------------------------------------------- banks ship


def test_v38c_new_banks_present() -> None:
    subjects = list_subjects(QUIZ_DIR)
    for stem in NEW_BANKS:
        assert stem in subjects, f"missing bank: {stem}.json"


@pytest.mark.parametrize("stem", sorted(NEW_BANKS))
def test_v38c_bank_has_50_questions(stem) -> None:
    bank = load_bank(stem, QUIZ_DIR)
    assert len(bank) == EXPECTED_COUNT, (
        f"{stem}: expected {EXPECTED_COUNT} questions, got {len(bank)}"
    )


@pytest.mark.parametrize("stem", sorted(NEW_BANKS))
def test_v38c_bank_question_format(stem) -> None:
    """Every question: non-empty text, 4 distinct non-empty options,
    answer an in-range index, and a non-empty explanation."""
    bank = load_bank(stem, QUIZ_DIR)
    seen = set()
    for question in bank:
        assert question["q"] and question["q"].strip()
        assert question["q"] not in seen, f"{stem}: duplicate question"
        seen.add(question["q"])
        options = question["options"]
        assert len(options) == 4, f"{stem}: {question['q']!r}"
        assert all(isinstance(o, str) and o.strip() for o in options)
        assert len(set(options)) == 4, (
            f"{stem}: duplicate options in {question['q']!r}"
        )
        assert isinstance(question["answer"], int)
        assert 0 <= question["answer"] < 4
        assert options[question["answer"]].strip()
        assert question["explain"] and question["explain"].strip()


def test_v38c_no_question_repeated_across_new_banks() -> None:
    seen = {}
    for stem in sorted(NEW_BANKS):
        for question in load_bank(stem, QUIZ_DIR):
            assert question["q"] not in seen, (
                f"question repeated in {stem} and {seen[question['q']]}: "
                f"{question['q']!r}"
            )
            seen[question["q"]] = stem


def test_v38c_new_banks_total_count() -> None:
    total = sum(len(load_bank(stem, QUIZ_DIR)) for stem in NEW_BANKS)
    assert total == len(NEW_BANKS) * EXPECTED_COUNT == 250


# ------------------------------------------------------------- loading


@pytest.mark.parametrize(
    "spoken,stem",
    [
        ("java", "java"),
        ("web technologies", "webtechnologies"),
        ("computer architecture", "computerarchitecture"),
        ("discrete mathematics", "discretemathematics"),
        ("software engineering", "softwareengineering"),
    ],
)
def test_v38c_bank_loads_by_spoken_subject(spoken, stem) -> None:
    """load_bank normalises the spoken subject name to the file stem."""
    bank = load_bank(spoken, QUIZ_DIR)
    assert len(bank) == EXPECTED_COUNT


def test_v38c_unknown_subject_still_empty() -> None:
    assert load_bank("no such subject", QUIZ_DIR) == []


# ------------------------------------------------------------- answering


@pytest.mark.parametrize("stem", sorted(NEW_BANKS))
def test_v38c_correct_letter_accepted(stem) -> None:
    """The correct option letter is accepted for every question, and
    a wrong letter is rejected — i.e. the recorded answers are
    self-consistent with the quiz matcher."""
    letters = "abcd"
    bank = load_bank(stem, QUIZ_DIR)
    for question in bank:
        correct = letters[question["answer"]]
        assert check_answer(question, correct) is True
        wrong = letters[(question["answer"] + 1) % 4]
        assert check_answer(question, wrong) is False


def test_v38c_full_java_session_scores_50() -> None:
    """A perfect run over one new 50-question bank finishes 50/50."""
    bank = load_bank("java", QUIZ_DIR)
    session = QuizSession("java", bank)
    letters = "abcd"
    for question in bank:
        correct, _ = session.answer(letters[question["answer"]])
        assert correct is True
    assert session.finished
    assert session.score == 50
    assert session.score_line() == "50 out of 50"
