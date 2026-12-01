"""Tests for v3.8.0 Worker G: the 5 existing quiz banks expanded 10 -> 50.

Run:  python -m pytest tests/test_v38e.py -q
No microphone, speaker, model, or internet needed: the banks are local
JSON files loaded through ``peter.quiz.load_bank``.

NOTE for the integrator: the older tests in test_v34.py
(``test_quiz_banks_ship``, ``test_quiz_handler_full_run``,
``test_quiz_handler_wrong_answer``) and test_v36a.py
(``test_new_quiz_banks_load_and_validate``) hard-code 10 questions per
bank and a 5-subject list. They will need updating to 50 now that the
banks have grown — this file is the new source of truth for the counts.
"""

import json
import os

import pytest

from peter.quiz import QuizSession, check_answer, list_subjects, load_bank

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
QUIZ_DIR = os.path.join(REPO_ROOT, "quiz")

#: The five banks Worker G expanded (v3.8.0): 10 -> 50 questions each.
EXPANDED_BANKS = ("datastructures", "dbms", "networks", "os", "python")
EXPECTED_COUNT = 50


def _raw_bank(subject):
    path = os.path.join(QUIZ_DIR, f"{subject}.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("subject", EXPANDED_BANKS)
def test_expanded_bank_has_50_questions(subject) -> None:
    assert len(load_bank(subject, QUIZ_DIR)) == EXPECTED_COUNT, subject
    assert len(_raw_bank(subject)) == EXPECTED_COUNT, subject


@pytest.mark.parametrize("subject", EXPANDED_BANKS)
def test_expanded_bank_format(subject) -> None:
    """Every question: non-empty q, exactly 4 distinct non-empty
    options, answer in range, non-empty explanation."""
    for entry in _raw_bank(subject):
        assert isinstance(entry, dict)
        assert isinstance(entry["q"], str) and entry["q"].strip()
        options = entry["options"]
        assert isinstance(options, list) and len(options) == 4
        assert all(isinstance(o, str) and o.strip() for o in options)
        assert len({o.strip().lower() for o in options}) == 4, entry
        assert isinstance(entry["answer"], int)
        assert 0 <= entry["answer"] < 4
        assert isinstance(entry.get("explain"), str) and entry["explain"].strip()


@pytest.mark.parametrize("subject", EXPANDED_BANKS)
def test_expanded_bank_no_duplicate_questions(subject) -> None:
    questions = [q["q"].strip().lower() for q in _raw_bank(subject)]
    assert len(set(questions)) == len(questions), subject


@pytest.mark.parametrize("subject", EXPANDED_BANKS)
def test_expanded_bank_every_question_answerable(subject) -> None:
    """Each question is answered correctly by its own correct option
    text and by its option letter."""
    letters = "abcd"
    for entry in load_bank(subject, QUIZ_DIR):
        correct_text = entry["options"][entry["answer"]]
        assert check_answer(entry, correct_text) is True
        assert check_answer(entry, letters[entry["answer"]]) is True
        # A wrong letter must not count.
        wrong = letters[(entry["answer"] + 1) % 4]
        assert check_answer(entry, wrong) is False


def test_expanded_banks_listed() -> None:
    subjects = list_subjects(QUIZ_DIR)
    for subject in EXPANDED_BANKS:
        assert subject in subjects


def test_quiz_session_over_expanded_bank() -> None:
    bank = load_bank("dbms", QUIZ_DIR)
    session = QuizSession("dbms", bank)
    assert session.total == EXPECTED_COUNT
    assert not session.finished
    letters = "abcd"
    for question in bank:
        correct, text = session.answer(letters[question["answer"]])
        assert correct is True
        assert text == question["options"][question["answer"]]
    assert session.finished
    assert session.score_line() == "50 out of 50"
