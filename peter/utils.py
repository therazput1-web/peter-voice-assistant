"""Small pure helpers — kept dependency-free so they are easy to test."""

from __future__ import annotations

import re

_ARITHMETIC = re.compile(r"^[\d\s\+\-\*\/\(\)\.\%]+$")


def safe_calculate(expression: str) -> float | int:
    """Evaluate a simple arithmetic expression. Raises ValueError otherwise.

    Only digits, spaces and ``+ - * / ( ) . %`` are allowed, so no code
    can sneak in through the expression.
    """
    expr = expression.strip()
    if not expr or not _ARITHMETIC.fullmatch(expr):
        raise ValueError("Only simple arithmetic is supported.")
    return eval(expr, {"__builtins__": {}}, {})  # noqa: S307 - input is digits/operators only


def extract_topic(query: str, *words: str) -> str:
    """Remove leading command words from a query, e.g. 'play' from 'play X'."""
    topic = query
    for word in words:
        topic = topic.replace(word, "", 1)
    return topic.strip()
