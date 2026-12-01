"""Tests for v3.8.0 Worker I: three new quiz banks x 50 questions each.

- ``quiz/cybersecurityfundamentals.json`` (Cyber Security Fundamentals)
- ``quiz/cloudcomputing.json`` (Cloud Computing basics)
- ``quiz/artificialintelligence.json`` (Artificial Intelligence basics)

Every question is a standard textbook-level fact with a verifiably
correct answer; any question whose answer was uncertain was dropped
rather than guessed.

Run:  python -m pytest tests/test_v38g.py -q
No microphone, speaker, model, or internet needed: the banks are
local JSON files loaded through ``peter.quiz.load_bank``.
"""

import json
import os

from peter.quiz import check_answer, list_subjects, load_bank

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
QUIZ_DIR = os.path.join(REPO_ROOT, "quiz")

# (bank file stem, expected question count)
NEW_BANKS = [
    ("cybersecurityfundamentals", 50),
    ("cloudcomputing", 50),
    ("artificialintelligence", 50),
]


def _raw_bank(subject):
    path = os.path.join(QUIZ_DIR, f"{subject}.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def test_new_banks_exist_and_load() -> None:
    subjects = list_subjects(QUIZ_DIR)
    for subject, count in NEW_BANKS:
        assert subject in subjects
        bank = load_bank(subject, QUIZ_DIR)
        assert len(bank) == count


def test_new_banks_raw_shape() -> None:
    """Raw JSON: 50 entries, 4 distinct options, answer in range,
    every question has an explanation, no duplicate questions."""
    for subject, count in NEW_BANKS:
        raw = _raw_bank(subject)
        assert isinstance(raw, list)
        assert len(raw) == count
        questions = [entry["q"] for entry in raw]
        assert len(set(questions)) == count  # no duplicate questions
        for entry in raw:
            options = entry["options"]
            assert isinstance(entry["q"], str) and entry["q"].strip()
            assert len(options) == 4
            assert len(set(options)) == 4  # no duplicate options
            assert all(isinstance(o, str) and o.strip() for o in options)
            assert 0 <= entry["answer"] < 4
            assert isinstance(entry.get("explain"), str)
            assert entry["explain"].strip()


def test_new_banks_answers_matchable() -> None:
    """Every correct answer is reachable by its letter and by its
    full option text through the quiz answer checker."""
    for subject, _ in NEW_BANKS:
        bank = load_bank(subject, QUIZ_DIR)
        for question in bank:
            letter = "abcd"[question["answer"]]
            assert check_answer(question, letter)
            assert check_answer(question, question["options"][question["answer"]])
            # A wrong letter must not match.
            wrong = "abcd"[(question["answer"] + 1) % 4]
            assert not check_answer(question, wrong)


def test_new_banks_cover_expected_topics() -> None:
    """Spot-checks that each bank covers its assigned syllabus area
    (CIA triad / service models / ML concepts)."""
    cyber = load_bank("cybersecurityfundamentals", QUIZ_DIR)
    assert any("CIA triad" in q["q"] for q in cyber)
    assert any("phishing" in q["q"].lower() for q in cyber)
    assert any("ransomware" in q["q"].lower() for q in cyber)

    cloud = load_bank("cloudcomputing", QUIZ_DIR)
    assert any("IaaS" in q["q"] for q in cloud)
    assert any("SaaS" in q["q"] for q in cloud)
    assert any("hybrid cloud" in q["q"].lower() for q in cloud)
    assert any("virtualization" in q["q"].lower() for q in cloud)

    ai = load_bank("artificialintelligence", QUIZ_DIR)
    assert any("supervised learning" in q["q"].lower() for q in ai)
    assert any("neural network" in q["q"].lower() for q in ai)
    assert any("Turing test" in q["q"] for q in ai)
