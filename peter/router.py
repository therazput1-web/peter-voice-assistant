"""Confidence-based router (Phase 1, F1.9).

Replaces the keyword-order router (``skills.find_handler``: first
keyword match wins, order of ``COMMANDS`` decides everything). Every
registered tool is SCORED against the query and the best-scoring tool
wins — a new keyword can no longer shadow an old command silently.

Scoring (deterministic, no model): each matched keyword contributes
by kind — an exact multi-word phrase scores 0.9, a single word 0.6,
or 0.9 when it is the bare topic word of a short query ("time" in
"time ka ba") — plus 0.1 per additional distinct matched keyword,
capped at 1.0. Single words match on word boundaries ("time" does
not fire on "sometimes").
``route`` returns the best tool when its confidence clears
``CONFIDENCE_THRESHOLD``; when the top two tools are within
``AMBIGUITY_MARGIN`` the result is ambiguous and the caller falls
back to the legacy router (Phase 2 adds the ask-before-guessing
clarification flow, A2.5).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .tools.registry import Tool, all_tools

#: Route only when the best tool is at least this confident.
CONFIDENCE_THRESHOLD = 0.5
#: Top-two gap below this means "ambiguous, do not guess".
AMBIGUITY_MARGIN = 0.1


@dataclass(frozen=True)
class RouteResult:
    tool: Tool | None
    confidence: float
    ambiguous: bool
    candidates: tuple[tuple[Tool, float], ...] = ()


def _keyword_matches(query: str, keyword: str) -> bool:
    """Substring match for phrases, whole-word match for single words.

    Whole-word matching stops "time" firing on "sometimes"; phrases
    still match as substrings ("what is the time" contains "time").
    """
    if " " in keyword:
        return keyword in query
    return re.search(r"\b" + re.escape(keyword) + r"\b", query) is not None


#: Question-word phrases that name no topic of their own. A tool
#: that matched ONLY one of these must not outrank a tool that
#: matched a real topic word, and must not fire at all on a personal
#: question (where the answer has to come from the guard, not the web).
_GENERIC_QUESTION = frozenset({"what is", "who is"})


def _score(query: str, tool: Tool) -> tuple[float, list[str]]:
    """Score + the matched keywords (the demotion rule needs them)."""
    matched = [kw for kw in tool.keywords if kw and _keyword_matches(query, kw)]
    if not matched:
        return 0.0, []
    short_query = len(query.split()) <= 4
    best = 0.0
    for kw in matched:
        if " " in kw:
            value = 0.9
        elif short_query:
            # A bare topic word ("time") in a short query names the
            # tool as surely as a phrase does; scoring it lower let
            # the generic "what is" (wiki) win "time ka ba".
            value = 0.9
        else:
            value = 0.6
        best = max(best, value)
    extra = 0.1 * (len(set(matched)) - 1)
    # Rounded so a 0.1 gap is exactly 0.1 (float 1.0 - 0.9 is 0.0999…).
    return round(min(1.0, best + extra), 2), matched


def _is_personal(query: str) -> bool:
    """True when the query asks about the user (guard, not the web)."""
    from .grounding import is_personal_question

    return is_personal_question(query)


def route(query: str, tools: list[Tool] | None = None) -> RouteResult:
    """Score every tool against ``query``; return the best (or none)."""
    query = (query or "").strip().lower()
    if not query:
        return RouteResult(None, 0.0, False)
    if tools is None:
        # Importing the package registers the built-in tools.
        from . import tools as _tools_pkg  # noqa: F401

        tools = all_tools()
    scored: list[tuple[Tool, float]] = []
    matched: dict[str, list[str]] = {}
    for tool in tools:
        score, keywords = _score(query, tool)
        if score > 0:
            scored.append((tool, score))
            matched[tool.name] = keywords
    scored.sort(key=lambda item: (-item[1], item[0].name))
    if not scored:
        return RouteResult(None, 0.0, False)
    # Generic-question demotion (see _GENERIC_QUESTION): wiki matched
    # only "what is"/"who is" while another tool matched a topic word
    # ("weather" in "what is the weather in London") — drop wiki so
    # the topic tool wins. With no topic match, a personal question
    # ("what is my favourite colour") drops wiki too: the guard, not
    # the web, must answer it. Otherwise wiki keeps the query.
    top_tool, top_score = scored[0]
    if top_tool.name == "wiki" and set(matched["wiki"]) <= _GENERIC_QUESTION:
        has_topic = any(
            set(matched[tool.name]) - _GENERIC_QUESTION
            for tool, _ in scored[1:]
        )
        if has_topic or _is_personal(query):
            scored = [c for c in scored if c[0].name != "wiki"]
            if not scored:
                return RouteResult(None, 0.0, False)
    best_tool, best_score = scored[0]
    ambiguous = (
        len(scored) > 1
        # Rounded: float 1.0 - 0.9 is 0.0999…, not 0.1.
        and round(best_score - scored[1][1], 2) < AMBIGUITY_MARGIN
    )
    if ambiguous:
        # Tie-break (Phase 3): a tool that matched an exact
        # multi-word phrase ("generate file") beats one that only
        # matched a bare single word ("hello" inside "hello.py").
        # Two phrase matches stay ambiguous — the router must not
        # guess between them ("what is my name").
        def _has_phrase(name: str) -> bool:
            return any(" " in kw for kw in matched.get(name, []))

        if _has_phrase(best_tool.name) and not _has_phrase(
                scored[1][0].name):
            ambiguous = False
        elif _has_phrase(best_tool.name) and _has_phrase(scored[1][0].name):
            # Phase 6 (3E.33): two phrase matches — resolve ONLY when
            # one matched phrase strictly contains the other, so the
            # longer one is unambiguously the more specific form of
            # the same phrase ("what should i do next" contains
            # "what should i do"; "remind me every day" contains
            # "remind me"). Unrelated phrases ("your name" vs
            # "what is") stay ambiguous, as before.
            def _longest_phrase(name: str) -> str:
                phrases = [kw for kw in matched.get(name, [])
                           if " " in kw]
                return max(phrases, key=len, default="")

            first = _longest_phrase(best_tool.name)
            second = _longest_phrase(scored[1][0].name)
            if first and second and first != second:
                if second in first:
                    ambiguous = False
                elif first in second:
                    scored = [scored[1], scored[0]] + list(scored[2:])
                    best_tool, best_score = scored[0]
                    ambiguous = False
    if best_score < CONFIDENCE_THRESHOLD:
        return RouteResult(None, best_score, ambiguous, tuple(scored))
    return RouteResult(
        None if ambiguous else best_tool,
        best_score,
        ambiguous,
        tuple(scored),
    )
