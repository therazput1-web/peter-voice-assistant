"""Hallucination detection (PETER 5.0, Section 10, item 10.6).

The grounding guard (``peter.grounding``) already refuses invented
PERSONAL facts (0 invented in the model eval). What was missing is
general hallucination detection: a verification step that flags an
answer containing claims not supported by the retrieved facts /
grounding. This module is that step.

How it works (pure string matching, no model — unit-testable):

1. :func:`extract_claims` pulls the checkable claims out of an
   answer: numbers (a number is a specific claim), multi-word
   capitalised names ("Main Street"), and "X is Y" assertions
   (the value after the copula).
2. :func:`check_answer` marks each claim supported when every
   content word of the claim appears in the facts (or the claim
   text appears verbatim), and unsupported otherwise. A refusal
   ("I don't know") carries no claim and is never flagged.
3. :func:`verify_answer` runs the personal-question guard first
   (``peter.grounding.guard_answer`` — the hard rule for "about
   the user" questions) and the claim check for everything else.

What it does NOT do (documented, not hidden):

- It cannot catch a wrong answer whose every word happens to be
  grounded — e.g. answering a hometown question with a place name
  that IS in the facts but is the wrong place for that question.
  Word-level grounding is not semantic verification.
- It only sees claims its extractors can find (numbers, names,
  copula assertions). A fabricated claim phrased some other way
  ("he enjoys skydiving every Sunday", no number/name/copula)
  passes unflagged.
- It does not rewrite answers: a flagged answer is returned
  unchanged with its check, so the caller can surface the flag
  ("I couldn't verify: blue, 123 Main Street") instead of
  silently editing or inventing a replacement.

Do not claim detection of all hallucinations. The honest claim is:
claims of these three shapes, checked against the facts supplied,
are flagged when unsupported — measured below in the tests with
fabricated-claim prompts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: Words that carry no claim (function words, English + Roman Hindi).
#: Shared shape with the grounding module's list; a small local copy
#: keeps this module independent of grounding's privates.
_STOPWORDS = frozenset(
    """
    a an the is am are was were be been being do does did have has had
    i you he she it we they me him her us them my your his her its our
    their this that these those there here what which who whom whose
    when where why how and or but if then so as at by for from in into
    of on to with about over under not no yes can could will would
    should may might must shall
    hai hain ho hoga hogi honge tha thi the theen rahe rahi raha
    ka ke ki ko se me mein par aur ye yeh wo woh kya kaun kahan
    kaise kab kitne kitni kyun kyon mera meri mere tumhara tumhari
    aapka aapki uska uski iska iski jiska jisme mujhe tujhe use
    """.split()
)

_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u0900-\u097f]+")
_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
#: Multi-word capitalised sequences ("Main Street", "Noida
#: International University"). Single capitalised words are usually
#: sentence starts, not names.
_NAME_RE = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b")
#: Copula + the value after it ("is blue", "hai Mumbai").
_COPULA_RE = re.compile(
    r"\b(?:is|are|was|were|hai|hain|ba)\b", re.IGNORECASE
)
#: Words that end an assertion value ("is blue and ..." -> "blue").
_ASSERTION_STOPS = frozenset({"and", "but", "or", "so", "then", ","})

#: A claim value is at most this many words ("is New York City" is
#: three; longer captures are usually the rest of the sentence).
_MAX_ASSERTION_WORDS = 3


@dataclass(frozen=True)
class Claim:
    """One checkable claim extracted from an answer."""

    text: str
    kind: str  # "number" | "name" | "assertion"


@dataclass
class HallucinationCheck:
    """The verdict of :func:`check_answer` / :func:`verify_answer`.

    ``flagged`` is True when at least one extracted claim is
    unsupported by the facts. ``unsupported`` / ``supported`` hold
    the claim texts. ``coverage`` is the fraction of claims that
    are supported (None when the answer had no extractable claims).
    ``detail`` names what happened, for logging and for the caller
    to surface.
    """

    flagged: bool
    unsupported: list[str] = field(default_factory=list)
    supported: list[str] = field(default_factory=list)
    coverage: float | None = None
    detail: str = ""


def _content_words(text: str) -> list[str]:
    """Content words of ``text`` (3+ letters, outside stopwords)."""
    return [
        token for token in _TOKEN_RE.findall((text or "").lower())
        if token not in _STOPWORDS and len(token) >= 3
    ]


def extract_claims(answer: str) -> list[Claim]:
    """The checkable claims in ``answer`` (deduped, in order).

    Numbers, multi-word capitalised names, and copula-assertion
    values. A refusal ("I don't know") yields no claims.
    """
    from .llm_eval import DONT_KNOW_PHRASES

    answer = answer or ""
    if not answer.strip():
        return []
    low = answer.lower()
    if any(phrase in low for phrase in DONT_KNOW_PHRASES):
        return []
    claims: list[Claim] = []
    seen: set[str] = set()

    def _add(kind: str, text: str) -> None:
        text = (text or "").strip(" .,;:!?\"'")
        if not text:
            return
        key = text.lower()
        if key not in seen:
            seen.add(key)
            claims.append(Claim(text=text, kind=kind))

    for match in _NUMBER_RE.finditer(answer):
        _add("number", match.group(0))
    for match in _NAME_RE.finditer(answer):
        _add("name", match.group(0))
    for match in _COPULA_RE.finditer(answer):
        rest = answer[match.end():]
        words: list[str] = []
        for raw in re.findall(r"[A-Za-z][\w'’-]*", rest):
            if raw.lower() in _STOPWORDS or raw.lower() in _ASSERTION_STOPS:
                if words:
                    break
                continue
            words.append(raw)
            if len(words) >= _MAX_ASSERTION_WORDS:
                break
        if words:
            _add("assertion", " ".join(words))
    return claims


def _claim_supported(claim: Claim, facts_tokens: set[str],
                     facts_low: str) -> bool:
    """True when the facts support ``claim``.

    A number must appear verbatim (commas stripped). Any other
    claim is supported when its full text appears in the facts, or
    when every content word of the claim appears in the facts.
    """
    if claim.kind == "number":
        number = claim.text.replace(",", "")
        return number in facts_low
    if claim.text.lower() in facts_low:
        return True
    words = _content_words(claim.text)
    if not words:
        return True
    return all(word in facts_tokens for word in words)


def check_answer(answer: str, facts: str | None) -> HallucinationCheck:
    """Flag claims in ``answer`` not supported by ``facts``.

    ``facts`` is the retrieved grounding (facts text, retrieved
    context, or ""). With no facts at all, every extracted claim is
    unsupported — an answer with specific claims and nothing to
    ground them on is flagged, not passed.
    """
    claims = extract_claims(answer)
    if not claims:
        return HallucinationCheck(
            flagged=False, coverage=None,
            detail="no checkable claims in the answer",
        )
    facts_low = (facts or "").lower()
    facts_tokens = set(_TOKEN_RE.findall(facts_low))
    supported: list[str] = []
    unsupported: list[str] = []
    for claim in claims:
        if _claim_supported(claim, facts_tokens, facts_low):
            supported.append(claim.text)
        else:
            unsupported.append(claim.text)
    coverage = round(len(supported) / len(claims), 2)
    if unsupported:
        return HallucinationCheck(
            flagged=True, unsupported=unsupported, supported=supported,
            coverage=coverage,
            detail=(
                "unsupported claims: " + ", ".join(unsupported)
            ),
        )
    return HallucinationCheck(
        flagged=False, supported=supported, coverage=coverage,
        detail="all claims supported by the facts",
    )


def flagged_summary(check: HallucinationCheck) -> str:
    """A user-facing sentence for a flagged check ("" when clean)."""
    if not check.flagged:
        return ""
    return (
        "I couldn't verify this part: " + ", ".join(check.unsupported)
        + ". Please double-check it."
    )


def verify_answer(question: str, answer: str | None,
                  grounding: str | None) -> tuple[str, HallucinationCheck]:
    """Verify ``answer`` to ``question`` against ``grounding``.

    Personal questions go through the grounding guard first (the
    hard rule: an invented personal fact is replaced with an honest
    refusal). Everything else gets the claim check. The answer is
    returned unchanged in the claim-check path — the check flags,
    it does not rewrite — so the caller can surface
    :func:`flagged_summary` next to it.
    """
    from .grounding import guard_answer

    answer = (answer or "").strip()
    if not answer:
        return answer, HallucinationCheck(
            flagged=False, coverage=None, detail="empty answer"
        )
    safe, blocked = guard_answer(question, answer, grounding or "")
    if blocked:
        return safe, HallucinationCheck(
            flagged=True, unsupported=["personal fact"],
            coverage=0.0,
            detail="personal fact refused by the grounding guard",
        )
    check = check_answer(safe, grounding)
    return safe, check
