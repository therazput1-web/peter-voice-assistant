"""Small pure helpers — kept dependency-free so they are easy to test."""

from __future__ import annotations

import re

_ARITHMETIC = re.compile(r"^[\d\s\+\-\*\/\(\)\.\%]+$")

#: Longest expression accepted: voice arithmetic is short, and a cap
#: bounds the work ``eval`` can do on one command.
_MAX_EXPR_LEN = 100


def safe_calculate(expression: str) -> float | int:
    """Evaluate a simple arithmetic expression. Raises ValueError otherwise.

    Only digits, spaces and ``+ - * / ( ) . %`` are allowed, so no code
    can sneak in through the expression. ``**`` is rejected: the
    character class would otherwise allow it, and ``9**9**9`` would
    try to build a ~370M-digit number and hang the assistant.
    Division/modulo by zero and float overflow are normalised to
    ValueError too, so callers only ever have to handle one error.
    """
    expr = expression.strip()
    if not expr or len(expr) > _MAX_EXPR_LEN or "**" in expr:
        raise ValueError("Only simple arithmetic is supported.")
    if not _ARITHMETIC.fullmatch(expr):
        raise ValueError("Only simple arithmetic is supported.")
    try:
        return eval(expr, {"__builtins__": {}}, {})  # noqa: S307 - input is digits/operators only
    except (ZeroDivisionError, OverflowError) as exc:
        raise ValueError(str(exc)) from exc


def extract_topic(query: str, *words: str) -> str:
    """Remove leading command words from a query, e.g. 'play' from 'play X'."""
    topic = query
    for word in words:
        topic = topic.replace(word, "", 1)
    return topic.strip()
