"""P4.1 item 97 — text-level code-mixed (Hinglish) conversation eval.

These tests do NOT re-run the assistant (no model, no network in
the suite). They prove the committed measurement is honest and
reproducible: the turn list is what it claims to be, the results
JSON recomputes from its own rows (routing accuracy, local-answer
rate, reply-language counts), the method label says TEXT-LEVEL
ONLY, and no personal name leaked into the recorded replies.
Voice conversation quality is explicitly NOT measured here.
"""

import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
EVALS_VOICE = os.path.join(REPO_ROOT, "evals", "voice")
sys.path.insert(0, EVALS_VOICE)

from peter.tools.registry import all_tools  # noqa: E402
import eval_codemixed as eval_script  # noqa: E402

#: Floors the 1 Dec 2026 run cleared (26/26 routing, 26/26 local
#: answers). Floors, not the measured values — a re-run renders
#: different jokes/quotes/news, and routing must not depend on them.
ROUTING_ACCURACY_FLOOR = 0.90
LOCAL_ANSWER_RATE_FLOOR = 0.90


def _load(name: str) -> dict:
    with open(os.path.join(EVALS_VOICE, name), encoding="utf-8") as handle:
        return json.load(handle)


def test_turn_list_is_26_code_mixed_turns() -> None:
    import peter.tools as _tools_pkg  # noqa: F401  (registers tools)

    data = _load("codemixed_turns.json")
    assert "TEXT-LEVEL ONLY" in data["method"]
    turns = data["turns"]
    assert len(turns) == 26
    ids = [t["id"] for t in turns]
    assert len(set(ids)) == 26
    known_tools = {tool.name for tool in all_tools()}
    for turn in turns:
        assert turn["turn"] and turn["expected"]
        expected = turn["expected"]
        if expected.startswith("guard:"):
            continue  # guard outcome, not a registry tool
        if expected == "calculate":
            continue  # arithmetic branch, not a registry tool
        assert expected in known_tools, (
            f"{turn['id']}: unknown expected tool {expected!r}")


def test_results_recompute_from_rows() -> None:
    data = _load("codemixed_results.json")
    assert "TEXT-LEVEL ONLY" in data["method"]
    assert "NOT a voice conversation measurement" in data["method"]
    rows = data["turns"]
    assert data["n"] == len(rows) == 26
    correct = sum(1 for r in rows if r["correct"])
    assert data["routing_correct"] == correct
    assert data["routing_accuracy"] == round(correct / len(rows), 3)
    assert data["routing_accuracy"] >= ROUTING_ACCURACY_FLOOR
    local = sum(1 for r in rows if r["local_answer"])
    assert data["local_answers"] == local
    assert data["local_answer_rate"] == round(local / len(rows), 3)
    assert data["local_answer_rate"] >= LOCAL_ANSWER_RATE_FLOOR
    counts = {name: sum(1 for r in rows if r["reply_language"] == name)
              for name in ("mixed_or_hindi", "neutral", "english")}
    assert data["reply_language_counts"] == counts
    assert data["reply_language_mixed_or_hindi"] == counts["mixed_or_hindi"]
    for row in rows:
        assert row["reply_language"] in counts
        assert isinstance(row["correct"], bool)
        assert row["reply"]  # every turn got a reply


def test_routing_correctness_recomputes_per_outcome_kind() -> None:
    """The 'correct' flag follows the same rule the eval script
    uses: tool match, guard answer, or calculated result."""
    data = _load("codemixed_results.json")
    for row in data["turns"]:
        expected = row["expected"]
        if expected.startswith("guard:"):
            assert row["correct"] == (
                row["routed_tool"] is None
                and "Your name is" in row["reply"])
        elif expected == "calculate":
            assert row["correct"] == ("8" in row["reply"])
        else:
            assert row["correct"] == (row["routed_tool"] == expected)


def test_no_personal_name_in_recorded_replies() -> None:
    with open(os.path.join(EVALS_VOICE, "codemixed_results.json"),
              encoding="utf-8") as handle:
        text = handle.read()
    assert "Alex" not in text
    assert "<name>" in text  # redaction actually applied somewhere


def test_reply_classifier() -> None:
    assert eval_script.classify_reply("It is 08:48 AM.") == "english"
    assert eval_script.classify_reply("Today is Tuesday, 01 December 2026.") == "english"
    assert eval_script.classify_reply("मौसम अच्छा है") == "mixed_or_hindi"
    assert eval_script.classify_reply(
        "Tell me the amount — for example, kharcha 100 chai."
    ) == "mixed_or_hindi"
    assert eval_script.classify_reply("42") == "neutral"
    assert eval_script.classify_reply("08:48") == "neutral"


def test_local_answer_detector() -> None:
    assert eval_script.is_local_answer("It is 08:48 AM.")
    assert not eval_script.is_local_answer(
        "From on-device AI: something or other")
    assert not eval_script.is_local_answer(
        "Sorry, I did not understand that.")
    assert not eval_script.is_local_answer(None)
    assert not eval_script.is_local_answer("")
