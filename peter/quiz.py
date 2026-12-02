"""Quiz mode / exam prep (v3.4.0).

"mujhse DBMS ke sawal poocho" — Peter asks questions one by one from
a local question bank (``quiz/*.json`` next to the project root),
checks the spoken/typed answer, says right or wrong with the correct
answer, and keeps a score. Banks ship for the user's BCA subjects (DBMS,
Computer Networks, Python) — standard syllabus questions written for
this project, with correct answers. "quiz banao <subject>" tells him
how to extend a bank himself (same JSON shape, one file per subject).

Answers are matched loosely: option letter (a/b/c/d), option number
(1-4), or the option text itself (case-insensitive, substring match).
"""

from __future__ import annotations

import json
import os
import random
import re

QUIZ_DIR = "quiz"


def load_bank(subject: str, quiz_dir: str) -> list[dict]:
    """Questions for a subject, or [] when the bank is missing/broken.

    Each question is {"q": ..., "options": [4 strings], "answer": int,
    "explain": ... (optional)}.
    """
    name = re.sub(r"[^a-z0-9]+", "", (subject or "").lower())
    if not name:
        return []
    path = os.path.join(quiz_dir, f"{name}.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    questions = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        options = entry.get("options") or []
        answer = entry.get("answer")
        if not entry.get("q") or len(options) < 2:
            continue
        if answer is None:
            continue
        try:
            answer = int(answer)
        except (TypeError, ValueError):
            continue
        if not 0 <= answer < len(options):
            continue
        questions.append(
            {
                "q": str(entry["q"]),
                "options": [str(o) for o in options],
                "answer": answer,
                "explain": str(entry.get("explain") or ""),
            }
        )
    return questions


def list_subjects(quiz_dir: str) -> list[str]:
    """Subjects with a bank file (sorted, without the .json suffix)."""
    try:
        names = os.listdir(quiz_dir)
    except OSError:
        return []
    return sorted(
        name[:-5] for name in names if name.endswith(".json")
    )


def _normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def check_answer(question: dict, given: str) -> bool:
    """True when ``given`` matches the correct option.

    Accepts the option letter (a/b/c/d), the option number (1-4), or
    the option text (case-insensitive, substring either way). A
    single letter only counts when it is the whole answer: "b" alone
    means option B, but "b" inside "database..." must not match
    (v3.6.0 A15 fix for the v3.4.0 quirk).
    """
    given_norm = _normalise(given)
    if not given_norm:
        return False
    options = question["options"]
    answer = question["answer"]
    correct = options[answer]
    correct_norm = _normalise(correct)
    # Letter: "a" / "option b" / "b" — only when the whole answer is
    # that letter (or "option <letter>").
    letter = given_norm.split()[-1] if given_norm.split() else ""
    if len(letter) == 1 and letter in "abcd"[: len(options)]:
        if given_norm in (letter, f"option {letter}"):
            if ord(letter) - ord("a") == answer:
                return True
            return False
    # Number: "2" / "option 2".
    if given_norm.isdigit() or (
        given_norm.split()[-1].isdigit()
        and given_norm.replace("option", "").strip().isdigit()
    ):
        num = int(given_norm.split()[-1])
        if num - 1 == answer:
            return True
    # Text: exact, or one contains the other — but a single letter
    # never matches by substring ("b" is not "database...").
    if given_norm == correct_norm:
        return True
    if len(given_norm) > 1 and (
        given_norm in correct_norm or correct_norm in given_norm
    ):
        return True
    return False


def format_question(question: dict, number: int, total: int) -> str:
    """One spoken question with its options."""
    letters = "abcd"
    options = " ".join(
        f"{letters[i]}: {opt}" for i, opt in enumerate(question["options"])
    )
    return f"Question {number} of {total}: {question['q']} {options}"


class QuizSession:
    """One quiz run: asks questions in order, tracks the score."""

    def __init__(self, subject: str, questions: list[dict],
                 shuffle: bool = False, seed: int | None = None):
        self.subject = subject
        self.questions = list(questions)
        if shuffle:
            random.Random(seed).shuffle(self.questions)
        self.index = 0
        self.score = 0
        self.answered = 0

    @property
    def total(self) -> int:
        return len(self.questions)

    @property
    def finished(self) -> bool:
        return self.index >= len(self.questions)

    def current(self) -> dict | None:
        """The question being asked, or None when finished."""
        if self.finished:
            return None
        return self.questions[self.index]

    def answer(self, given: str) -> tuple[bool, str]:
        """Check ``given`` for the current question.

        Returns (correct, correct_option_text) and advances.
        """
        question = self.current()
        if question is None:
            return False, ""
        correct = check_answer(question, given)
        self.answered += 1
        if correct:
            self.score += 1
        self.index += 1
        return correct, question["options"][question["answer"]]

    def score_line(self) -> str:
        """E.g. \"7 out of 10\"."""
        return f"{self.score} out of {self.answered}"
