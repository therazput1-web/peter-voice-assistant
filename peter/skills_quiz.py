"""Quiz mode handler.

Moved verbatim from ``peter/skills.py`` (P6 item 130). Importing this
module registers the handler into the shared ``COMMANDS`` list
(``peter/skill_registry.py``) in its original position.
"""

from __future__ import annotations

import os

from .quiz import QUIZ_DIR, QuizSession, list_subjects, load_bank
from .skill_registry import command


# ------------------------------------------------------------- quiz


@command(["quiz", "sawal poocho", "mujhse sawal"], "Quiz mode / exam prep from local question banks")
def quiz_mode(ctx, query):
    quiz_dir = os.path.join(ctx.project_root, QUIZ_DIR)
    subjects = list_subjects(quiz_dir)
    if "banao" in query or "make" in query or "create" in query:
        words = (
            query.replace("quiz banao", " ")
            .replace("banao", " ")
            .replace("quiz", " ")
            .replace("make", " ")
            .replace("create", " ")
            .split()
        )
        subject = words[0] if words else "new"
        ctx.say(ctx.t("quiz_make_how", subject=subject))
        return
    if "kaun se" in query or "which" in query or "subjects" in query:
        ctx.say(ctx.t("quiz_how", subjects=", ".join(subjects)))
        return
    subject = None
    for name in subjects:
        if name in query:
            subject = name
            break
    if subject is None:
        reply = ctx.ask("Which subject should I quiz you on?").strip().lower()
        if not reply:
            return
        subject = reply
    bank = load_bank(subject, quiz_dir)
    if not bank:
        ctx.say(
            ctx.t(
                "quiz_no_bank",
                subject=subject,
                subjects=", ".join(subjects),
            )
        )
        return
    session = QuizSession(subject, bank)
    ctx._quiz = session
    letters = "abcd"
    empty_replies = 0
    while not session.finished:
        question = session.current()
        options = " ".join(
            f"{letters[i]}: {opt}" for i, opt in enumerate(question["options"])
        )
        reply = ctx.ask(
            ctx.t(
                "quiz_question",
                number=session.index + 1,
                total=session.total,
                question=question["q"],
                options=options,
            )
        )
        reply = (reply or "").strip().lower()
        if not reply:
            # No answer heard (e.g. Telegram mode, where ask() cannot
            # listen): ask once more, then stop instead of looping.
            empty_replies += 1
            if empty_replies >= 2:
                ctx.say(ctx.t("quiz_stopped", score=session.score_line()))
                return
            ctx.say(ctx.t("quiz_no_answer"))
            continue
        empty_replies = 0
        if reply in ("stop", "quit", "ruk", "band", "exit", "bas"):
            ctx.say(ctx.t("quiz_stopped", score=session.score_line()))
            return
        correct, answer_text = session.answer(reply)
        if correct:
            ctx.say(ctx.t("quiz_correct"))
        else:
            ctx.say(ctx.t("quiz_wrong", answer=answer_text))
    ctx.say(ctx.t("quiz_done", score=session.score_line()))
