"""Tests for v3.8.0 Worker H: five NEW quiz banks x 50 questions each.

Subjects (fixed): C Programming, Environmental Science (EVS),
Communication Skills, Business Mathematics & Statistics, Digital
Electronics. 250 new questions in total.

Run:  python -m pytest tests/test_v38f.py -q
No microphone, speaker, model, or internet needed: the banks are
local JSON files loaded through ``peter.quiz.load_bank``.

The banks are validated the same way the loader consumes them:
valid JSON, 50 questions each, every question has a non-empty
question, exactly 4 distinct options, an answer index in range,
a non-empty explanation, no duplicate question in a bank, and
every question is answerable by its own correct option.
"""

import json
import os
import re

from peter.quiz import check_answer, list_subjects, load_bank

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
QUIZ_DIR = os.path.join(REPO_ROOT, "quiz")

# (subject as a user would say it, bank file stem after load_bank
# normalisation, expected question count)
NEW_BANKS = [
    ("C Programming", "cprogramming", 50),
    ("Environmental Science", "environmentalscience", 50),
    ("Communication Skills", "communicationskills", 50),
    ("Business Mathematics & Statistics", "businessmathematicsstatistics", 50),
    ("Digital Electronics", "digitalelectronics", 50),
]


def _raw_bank(stem):
    path = os.path.join(QUIZ_DIR, f"{stem}.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _normalise(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def test_new_bank_files_exist_and_are_listed() -> None:
    subjects = list_subjects(QUIZ_DIR)
    for _subject, stem, _count in NEW_BANKS:
        assert stem in subjects, stem
        assert os.path.isfile(os.path.join(QUIZ_DIR, f"{stem}.json"))


def test_new_banks_have_fifty_questions_each() -> None:
    total = 0
    for subject, stem, expected in NEW_BANKS:
        bank = load_bank(subject, QUIZ_DIR)
        assert len(bank) == expected, (subject, len(bank))
        total += len(bank)
    assert total == 250


def test_new_banks_validate_format() -> None:
    for subject, stem, _count in NEW_BANKS:
        raw = _raw_bank(stem)
        assert isinstance(raw, list), stem
        assert len(raw) == 50, stem
        seen_questions = set()
        for entry in raw:
            assert set(entry) == {"q", "options", "answer", "explain"}, entry
            assert isinstance(entry["q"], str) and entry["q"].strip(), entry
            assert isinstance(entry["explain"], str) and entry["explain"].strip(), entry
            assert isinstance(entry["options"], list) and len(entry["options"]) == 4, entry
            assert all(isinstance(o, str) and o.strip() for o in entry["options"]), entry
            # No duplicate options within a question (case-insensitive).
            normalised = [_normalise(o) for o in entry["options"]]
            assert len(set(normalised)) == 4, entry
            assert isinstance(entry["answer"], int), entry
            assert 0 <= entry["answer"] < 4, entry
            # No duplicate question within a bank.
            question = _normalise(entry["q"])
            assert question not in seen_questions, entry
            seen_questions.add(question)


def test_new_banks_answerable_by_correct_option() -> None:
    for subject, stem, _count in NEW_BANKS:
        bank = load_bank(subject, QUIZ_DIR)
        for entry in bank:
            correct = entry["options"][entry["answer"]]
            assert check_answer(entry, correct) is True, (stem, entry["q"])


def test_new_banks_have_no_text_collision_between_options() -> None:
    """A wrong option must not be indistinguishable from the correct
    one to the loose matcher: its normalised text must neither
    contain nor be contained in the correct option's normalised
    text. (Bare letter/number option selection is the matcher's
    documented behaviour and is excluded here.)
    """
    for _subject, stem, _count in NEW_BANKS:
        for entry in _raw_bank(stem):
            correct = _normalise(entry["options"][entry["answer"]])
            for i, option in enumerate(entry["options"]):
                if i == entry["answer"]:
                    continue
                text = _normalise(option)
                if len(text) <= 1 or text.isdigit() or correct.isdigit():
                    continue
                assert text not in correct and correct not in text, (
                    stem, entry["q"], option,
                    entry["options"][entry["answer"]],
                )
