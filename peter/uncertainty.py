"""Uncertainty estimation (PETER 5.0, Section 10, item 10.5).

No uncertainty estimation existed before this module. What it does
is small and honest: it combines MEASURABLE signals into one
heuristic confidence score for a routing / grounding decision:

- **Router margin** — the gap between the best and second-best tool
  scores. A wide margin means the router was not torn between two
  tools; a tie means it was guessing.
- **Router top score** — the best tool's own confidence.
- **Grounding coverage** — the fraction of the answer's content
  words that appear in the grounding (facts / retrieved context).
  An answer built from ungrounded words is less certain.
- **Model agreement** — where several independent checks voted on
  the same decision, the fraction agreeing with the majority. Only
  used when 2+ verdicts exist; a single verdict is not "agreement".

The result is a HEURISTIC, not a calibrated probability: the
weights are fixed, the combination is a weighted mean, and nothing
here was fitted to outcomes. :class:`UncertaintyEstimate` says so
on the record (``calibrated=False`` plus a disclaimer string), and
callers must never present ``confidence`` as "the probability this
is right". What the score IS good for: deciding when to clarify
(``should_clarify``), and labelling low-confidence turns for later
review.

Signals that are unavailable are EXCLUDED, not zeroed: an answer
with no grounding supplied has no coverage signal (unknown), not
zero coverage. A decision with no signal at all scores confidence
0.0 — unknown, not certain.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: A margin at or above this is treated as full routing confidence.
#: The router's ambiguity margin is 0.1, so 0.3 is a clearly
#: decisive gap (three times the ambiguity threshold).
FULL_MARGIN = 0.3

#: Uncertainty below this is "low", below HIGH_UNCERTAINTY is
#: "medium", at or above it is "high".
LOW_UNCERTAINTY = 0.25
HIGH_UNCERTAINTY = 0.55

#: Combination weights (renormalised over the signals available).
_WEIGHT_ROUTING = 0.5
_WEIGHT_COVERAGE = 0.3
_WEIGHT_AGREEMENT = 0.2

#: Words that carry no claim (function words, English + Roman Hindi).
#: The coverage check ignores these; only content words must be
#: grounded. (A small local copy of the grounding module's list:
#: this module must not depend on grounding's privates.)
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
    batao bataiye bolo boliye karo karna chahiye sakta sakti sakte
    """.split()
)

_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u0900-\u097f]+")


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _tokens(text: str) -> list[str]:
    """Lowercased word tokens (Latin + Devanagari)."""
    return _TOKEN_RE.findall((text or "").lower())


@dataclass(frozen=True)
class UncertaintyEstimate:
    """One heuristic uncertainty estimate for a decision.

    ``confidence`` is 0..1 and ``uncertainty`` is ``1 - confidence``.
    ``level`` is the uncertainty band ("low" / "medium" / "high").
    ``signals`` holds the per-signal components that were available
    (missing signals are absent, never zero). ``calibrated`` is
    ALWAYS False: this is a heuristic combination of measurable
    signals, never a fitted probability — do not present it as one.
    """

    confidence: float
    uncertainty: float
    level: str  # "low" | "medium" | "high"
    signals: dict[str, float] = field(default_factory=dict)
    should_clarify: bool = False
    calibrated: bool = False
    disclaimer: str = (
        "Heuristic confidence, not a calibrated probability: a fixed "
        "weighted mean of router margin, top score, grounding "
        "coverage and (where available) check agreement. Use it to "
        "decide when to clarify, not as the probability of being right."
    )


def routing_uncertainty(top_score: float, second_score: float = 0.0,
                        threshold: float = 0.5) -> dict:
    """Routing signals from the top two tool scores.

    Returns ``{"margin": ..., "margin_component": ...,
    "top_component": ..., "routing": ...}`` where ``routing`` is the
    routing component (0..1): half the top score, half the margin
    scaled so a 0.3+ gap is full confidence. ``should_clarify`` is
    True when the top score is below the threshold or the margin is
    within the router's ambiguity band (< 0.1).
    """
    top = _clamp(top_score)
    second = _clamp(second_score)
    margin = _clamp(top - second)
    margin_component = _clamp(margin / FULL_MARGIN)
    routing = 0.5 * top + 0.5 * margin_component
    return {
        "margin": round(margin, 2),
        "margin_component": round(margin_component, 2),
        "top_component": round(top, 2),
        "routing": round(routing, 2),
        "should_clarify": bool(top < threshold or margin < 0.1),
    }


def grounding_coverage(answer: str | None,
                       grounding: str | None) -> float | None:
    """Fraction of the answer's content words found in the grounding.

    None when there is nothing to measure: no grounding supplied, or
    the answer has no content words (a refusal like "I don't know"
    carries no claim, so its coverage is undefined, not zero).
    Content words are tokens of 3+ letters outside the stopword set;
    numbers always count (a number is a specific claim).
    """
    if not grounding or not (answer or "").strip():
        return None
    # A refusal carries no claim ("don't know" tokenises into
    # content-looking words like "don" / "know"), so its coverage
    # is undefined, not zero.
    from .llm_eval import DONT_KNOW_PHRASES

    low = (answer or "").lower()
    if any(phrase in low for phrase in DONT_KNOW_PHRASES):
        return None
    ground = set(_tokens(grounding))
    content = [
        token for token in _tokens(answer or "")
        if (token not in _STOPWORDS and len(token) >= 3)
        or token.isdigit()
    ]
    if not content:
        return None
    covered = sum(1 for token in content if token in ground)
    return round(covered / len(content), 2)


def agreement_score(verdicts: list[str] | None) -> float | None:
    """Fraction of verdicts agreeing with the majority verdict.

    None when fewer than two verdicts exist — one check cannot
    "agree" with itself. A unanimous panel scores 1.0; an evenly
    split one scores 0.5.
    """
    verdicts = list(verdicts or [])
    if len(verdicts) < 2:
        return None
    counts: dict[str, int] = {}
    for verdict in verdicts:
        counts[verdict] = counts.get(verdict, 0) + 1
    return round(max(counts.values()) / len(verdicts), 2)


def estimate(*, top_score: float, second_score: float = 0.0,
             threshold: float = 0.5, answer: str | None = None,
             grounding: str | None = None,
             verdicts: list[str] | None = None) -> UncertaintyEstimate:
    """Combine the available signals into one heuristic estimate.

    Signals that are unavailable are excluded (renormalising the
    weights), never zeroed. With no signal at all the estimate is
    confidence 0.0 / uncertainty "high" — unknown, not certain.
    ``should_clarify`` is True when the uncertainty is high or the
    routing itself says to clarify (top below threshold / margin in
    the ambiguity band).
    """
    routing = routing_uncertainty(top_score, second_score, threshold)
    coverage = grounding_coverage(answer, grounding)
    agreement = agreement_score(verdicts)
    signals: dict[str, float] = {"routing": routing["routing"]}
    total_weight = _WEIGHT_ROUTING
    weighted = _WEIGHT_ROUTING * routing["routing"]
    if coverage is not None:
        signals["grounding_coverage"] = coverage
        total_weight += _WEIGHT_COVERAGE
        weighted += _WEIGHT_COVERAGE * coverage
    if agreement is not None:
        signals["agreement"] = agreement
        total_weight += _WEIGHT_AGREEMENT
        weighted += _WEIGHT_AGREEMENT * agreement
    confidence = round(weighted / total_weight, 2) if total_weight else 0.0
    uncertainty = round(1.0 - confidence, 2)
    if uncertainty < LOW_UNCERTAINTY:
        level = "low"
    elif uncertainty < HIGH_UNCERTAINTY:
        level = "medium"
    else:
        level = "high"
    return UncertaintyEstimate(
        confidence=confidence,
        uncertainty=uncertainty,
        level=level,
        signals=signals,
        should_clarify=bool(level == "high" or routing["should_clarify"]),
    )


def from_route_result(result, answer: str | None = None,
                      grounding: str | None = None,
                      verdicts: list[str] | None = None,
                      ) -> UncertaintyEstimate:
    """Build an estimate from a :class:`peter.router.RouteResult`.

    The second score comes from the result's candidate list (0.0
    when there is only one candidate). The router's confidence
    threshold (0.5) is used unless the caller passes another.
    """
    from .router import CONFIDENCE_THRESHOLD

    candidates = list(getattr(result, "candidates", ()) or ())
    second = candidates[1][1] if len(candidates) > 1 else 0.0
    return estimate(
        top_score=result.confidence,
        second_score=second,
        threshold=CONFIDENCE_THRESHOLD,
        answer=answer,
        grounding=grounding,
        verdicts=verdicts,
    )
