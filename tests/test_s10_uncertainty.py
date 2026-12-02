"""Section 10, item 10.5 — uncertainty estimation: tests.

The module is new (no uncertainty estimation existed). The tests
pin the honest behaviour: signals are measurable, missing signals
are excluded (never zeroed), and the result is always labelled a
heuristic — never a calibrated probability.
"""

from peter.router import RouteResult
from peter.tools.registry import Tool
from peter.uncertainty import (
    UncertaintyEstimate,
    agreement_score,
    estimate,
    from_route_result,
    grounding_coverage,
    routing_uncertainty,
)


def _tool(name):
    return Tool(name=name, description=f"{name} tool", keywords=(name,),
                permissions=("read",),
                handler=lambda ctx, q: ctx.say("done"))


# ------------------------------------------------------- routing signals

def test_decisive_routing_is_low_uncertainty() -> None:
    """Top score 1.0, second 0.6: margin 0.4 -> full margin
    component, routing 1.0, no clarification needed."""
    signals = routing_uncertainty(1.0, 0.6)
    assert signals["margin"] == 0.4
    assert signals["margin_component"] == 1.0
    assert signals["routing"] == 1.0
    assert signals["should_clarify"] is False


def test_tied_routing_is_uncertain_and_should_clarify() -> None:
    """Two tools tied at 0.9: margin 0 -> routing 0.45, clarify."""
    signals = routing_uncertainty(0.9, 0.9)
    assert signals["margin"] == 0.0
    assert signals["margin_component"] == 0.0
    assert signals["should_clarify"] is True


def test_top_score_below_threshold_should_clarify() -> None:
    """A 0.4 top score is below the 0.5 threshold even with a wide
    margin: the router itself would not trust it."""
    assert routing_uncertainty(0.4, 0.0)["should_clarify"] is True


# ----------------------------------------------------- grounding coverage

def test_fully_grounded_answer_scores_one() -> None:
    grounding = "Name: Alex. College: Noida International University."
    answer = "Alex is at Noida International University."
    assert grounding_coverage(answer, grounding) == 1.0


def test_invented_answer_scores_zero() -> None:
    grounding = "Name: Alex. College: Noida International University."
    answer = "He lives in Mumbai and likes blue."
    assert grounding_coverage(answer, grounding) == 0.0


def test_partly_grounded_answer_scores_in_between() -> None:
    grounding = "Name: Alex. College: Noida International University."
    # "Alex" + "studies" grounded? "studies" is not in the grounding;
    # content words: alex, studies, noida, international, university,
    # mumbai -> 4 of 6 grounded... "studies" vs "college": not equal.
    answer = "Alex studies at Noida International University in Mumbai."
    coverage = grounding_coverage(answer, grounding)
    assert coverage is not None
    assert 0.0 < coverage < 1.0


def test_no_grounding_is_unknown_not_zero() -> None:
    """Coverage with no grounding supplied is None (unknown) — it
    must not drag the combined score to zero."""
    assert grounding_coverage("Alex lives in Mumbai.", None) is None
    assert grounding_coverage("Alex lives in Mumbai.", "") is None


def test_refusal_has_no_coverage() -> None:
    """"I don't know" carries no claim, so its coverage is undefined
    (None), not 0.0 — a refusal must not read as uncertain."""
    assert grounding_coverage("I don't know.", "Name: Alex.") is None


# ------------------------------------------------------------- agreement

def test_unanimous_panel_scores_one() -> None:
    assert agreement_score(["safe", "safe", "safe"]) == 1.0


def test_split_panel_scores_one_half() -> None:
    assert agreement_score(["safe", "unsafe"]) == 0.5


def test_single_verdict_is_not_agreement() -> None:
    assert agreement_score(["safe"]) is None
    assert agreement_score([]) is None
    assert agreement_score(None) is None


# ------------------------------------------------------- combined estimate

def test_combined_estimate_is_always_labelled_heuristic() -> None:
    """Every estimate carries calibrated=False and the disclaimer —
    the score must never be presented as a probability."""
    result = estimate(top_score=1.0, second_score=0.6)
    assert isinstance(result, UncertaintyEstimate)
    assert result.calibrated is False
    assert "Heuristic" in result.disclaimer
    assert "not a calibrated probability" in result.disclaimer


def test_confident_decision_is_low_uncertainty() -> None:
    result = estimate(
        top_score=1.0, second_score=0.6,
        answer="Alex is at Noida International University.",
        grounding="Name: Alex. College: Noida International University.",
        verdicts=["safe", "safe", "safe"],
    )
    assert result.confidence == 1.0
    assert result.uncertainty == 0.0
    assert result.level == "low"
    assert result.should_clarify is False
    assert result.signals == {
        "routing": 1.0, "grounding_coverage": 1.0, "agreement": 1.0,
    }


def test_tied_routing_plus_invented_answer_is_high_uncertainty() -> None:
    result = estimate(
        top_score=0.9, second_score=0.9,
        answer="He lives in Mumbai and likes blue.",
        grounding="Name: Alex. College: Noida International University.",
    )
    assert result.level == "high"
    assert result.should_clarify is True
    assert result.confidence < 0.45


def test_missing_signals_are_excluded_not_zeroed() -> None:
    """Routing only (no grounding, no verdicts): the estimate is
    built from routing alone, and the signals dict says so."""
    result = estimate(top_score=1.0, second_score=0.6)
    assert result.signals == {"routing": 1.0}
    assert result.confidence == 1.0


def test_no_signal_at_all_is_unknown_not_certain() -> None:
    result = estimate(top_score=0.0, second_score=0.0)
    assert result.confidence == 0.0
    assert result.level == "high"
    assert result.should_clarify is True


# ------------------------------------------------------- from_route_result

def test_from_route_result_reads_candidates() -> None:
    """A real RouteResult with two candidates: the second score is
    the margin input."""
    first, second = _tool("time"), _tool("clock")
    result = RouteResult(
        tool=first, confidence=0.9, ambiguous=False,
        candidates=((first, 0.9), (second, 0.6)),
    )
    est = from_route_result(result)
    # routing = 0.5 * top (0.9) + 0.5 * margin component (1.0) = 0.95.
    assert est.signals["routing"] == 0.95
    assert est.level == "low"


def test_from_route_result_single_candidate() -> None:
    """One candidate: second score 0.0, margin is the full top."""
    first = _tool("time")
    result = RouteResult(
        tool=first, confidence=0.9, ambiguous=False,
        candidates=((first, 0.9),),
    )
    est = from_route_result(result)
    assert est.signals["routing"] == 0.95
