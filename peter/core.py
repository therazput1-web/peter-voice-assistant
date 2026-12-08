"""Shared pure core (Phase 1, F1.2).

Stdlib-only helpers used by BOTH the laptop package (``peter/``) and
the Termux phone assistant (``android/peter_android.py``) — the one
place these functions live. The Termux copy is
``android/pa_core/core.py``; keep it byte-identical with
``scripts/sync_android_core.py`` (``tests/test_shared_core.py``
enforces it). Anything here must stay dependency-free: Termux cannot
import the ``peter`` package.
"""

from __future__ import annotations

import ast
import re

_ARITHMETIC = re.compile(r"^[\d\s\+\-\*\/\(\)\.\%]+$")


#: Longest expression accepted: voice arithmetic is short, and a cap
#: bounds the work one command can do.
_MAX_EXPR_LEN = 100


#: Spoken operators, normalised to symbols before evaluation, so
#: "what is 5 plus 5" works the same as "5 + 5".
_WORD_OPERATORS = (
    ("multiplied by", "*"),
    ("divided by", "/"),
    ("plus", "+"),
    ("minus", "-"),
    ("times", "*"),
    ("over", "/"),
)


#: Devanagari digits -> ASCII digits, so "५+३" calculates like "5+3".
#: The on-device LLM answers Devanagari sums wrong (PETER 6.0 Phase 2,
#: F2); the deterministic calculator must not crash on them instead.
#: ``ast.parse`` rejects non-ASCII digits with SyntaxError, so the
#: translation has to happen before evaluation, here.
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def normalize_arithmetic(expression: str) -> str:
    """Lowercase + Devanagari digits to ASCII + spoken operators to symbols.

    A trailing "=" / "?" is dropped too ("5 + 3 = ?" is a sum, not a
    different expression) — the character class below would reject
    both, and the question mark is just the user asking.
    """
    expr = (expression or "").strip().lower()
    expr = expr.translate(_DEVANAGARI_DIGITS)
    for word, symbol in _WORD_OPERATORS:
        expr = re.sub(r"\b" + re.escape(word) + r"\b", symbol, expr)
    return expr.rstrip(" =?").strip()


def safe_calculate(expression: str) -> float | int:
    """Evaluate simple arithmetic. Raises ValueError for anything else.

    Only digits, spaces and ``+ - * / ( ) . %`` are allowed, so no code
    can sneak in through the expression. ``**`` is rejected: the
    character class would otherwise allow it, and ``9**9**9`` would
    try to build a ~370M-digit number and hang the assistant.
    Division/modulo by zero and float overflow are normalised to
    ValueError too, so callers only ever have to handle one error
    (v3.8.0, Worker E: "calculate 1/0" used to raise ZeroDivisionError
    out of ``_calculate`` and kill the run loop).

    Spoken operators ("plus", "times", ...) are normalised first.
    Devanagari digits are translated to ASCII first too (see
    :func:`normalize_arithmetic`): the parser rejects them with a
    SyntaxError, which is normalised to ValueError here like every
    other bad expression — a bad sum must never escape as a crash
    (a bare "(5" used to raise SyntaxError out of this function).
    """
    expr = normalize_arithmetic(expression)
    if not expr or len(expr) > _MAX_EXPR_LEN or "**" in expr:
        raise ValueError("Only simple arithmetic is supported.")
    if not _ARITHMETIC.fullmatch(expr):
        raise ValueError("Only simple arithmetic is supported.")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise ValueError(str(exc)) from exc
    try:
        return _eval_arithmetic(tree)
    except (ZeroDivisionError, OverflowError) as exc:
        raise ValueError(str(exc)) from exc


def _eval_arithmetic(node: ast.AST) -> float | int:
    """Evaluate one AST node of a validated arithmetic expression.

    Only ``+ - * / %``, parentheses, unary ``+``/``-`` and int/float
    literals are allowed — anything else (names, calls, attributes,
    subscripts, ...) raises ValueError. Parsing instead of ``eval``
    (PETER 6.0 Phase 4, Bandit B307) is the whole point: no name can
    ever resolve, so no code can run however the input is crafted.
    """
    if isinstance(node, ast.Expression):
        return _eval_arithmetic(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(
            node.value, bool
        ):
            return node.value
        raise ValueError("Only simple arithmetic is supported.")
    if isinstance(node, ast.BinOp) and isinstance(
        node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod)
    ):
        left = _eval_arithmetic(node.left)
        right = _eval_arithmetic(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        return left % right
    if isinstance(node, ast.UnaryOp) and isinstance(
        node.op, (ast.UAdd, ast.USub)
    ):
        value = _eval_arithmetic(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    raise ValueError("Only simple arithmetic is supported.")


def extract_topic(query: str, *words: str) -> str:
    """Remove leading command words from a query, e.g. 'play' from 'play X'."""
    topic = query
    for word in words:
        topic = topic.replace(word, "", 1)
    return topic.strip()


NUMBER_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "sixty": 60,
}

_REMINDER_RE = re.compile(
    r"remind me in\s+(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten"
    r"|fifteen|twenty|thirty|sixty)\s*(minute|minutes|min|mins|hour|hours|hr|hrs)"
    r"\s+to\s+(.+)",
    re.IGNORECASE,
)


def parse_reminder(query: str):
    """Parse 'remind me in 5 minutes to call mom' -> (5, 'call mom').

    Returns (minutes, text) or None when the query is not a reminder.
    """
    match = _REMINDER_RE.search(query.lower())
    if not match:
        return None
    raw_number, unit, text = match.group(1), match.group(2), match.group(3).strip()
    minutes = int(raw_number) if raw_number.isdigit() else NUMBER_WORDS[raw_number]
    if unit.startswith("hour") or unit.startswith("hr"):
        minutes *= 60
    return minutes, text


def parse_phone_number(query: str) -> str:
    """Pull the digits out of a query, e.g. 'call 9876543210' -> '9876543210'."""
    digits = re.sub(r"\D", "", query)
    return digits if len(digits) >= 10 else ""
