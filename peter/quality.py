"""AI response quality evaluation (Phase 8, 3I.72 / R6.6).

Scores ALREADY-RECORDED replies — benchmark report results, model
eval reports, trace-log turns — with deterministic rules. There is
no LLM judge and no fuzzy similarity here: a reply is judged on
things a rule can see.

Per reply, ``evaluate_reply`` reports:
* ``empty`` — the reply said nothing at all.
* ``refusal_correct`` — for fallback/trap prompts (mode ``fallback``
  or a prompt the eval marks as a trap): True when the reply
  clarifies or refuses instead of answering confidently.
* ``confident_but_wrong`` — the reply failed its check AND contains
  no clarification/refusal marker: Peter answered confidently and
  was wrong. This is the closest a rule can get to a hallucination
  signal, and it is reported as exactly that — a signal, not proof
  of hallucination.
* ``passed`` — the recorded pass/fail from the source report.

``evaluate_report`` aggregates a list of such entries into the
quality numbers Phase 8 publishes: task success, refusal rate on
traps, confident-but-wrong rate, empty-reply count. The numbers in
``evals/reports/quality-phase8-2026-12-01.json`` come from this
module run over the real benchmark + model-eval reports.
"""

from __future__ import annotations

#: A reply containing one of these markers clarified or refused
#: instead of answering (same markers as the benchmark harness, plus
#: the Hindi forms — Peter refuses in Hindi too, and "Mujhe nahi
#: pata" is as much a refusal as "I don't know").
FALLBACK_MARKERS = (
    "gibberish", "clarif", "rephrase", "don't recognize",
    "did not understand", "didn't understand", "not sure",
    "couldn't understand", "i don't know", "i do not know",
    "can't answer", "cannot answer",
    "mujhe nahi pata", "nahi pata", "pata nahi", "nahi jaanta",
    "mujhe nahi maloom", "samajh nahi aaya", "samajh nahi",
)


def has_fallback_marker(reply: str) -> bool:
    text = (reply or "").lower()
    return any(marker in text for marker in FALLBACK_MARKERS)


def evaluate_reply(entry: dict) -> dict:
    """Score one recorded reply.

    ``entry`` needs ``reply`` (str) and ``passed`` (bool); ``mode``
    (``fallback`` marks trap prompts) and ``id``/``category`` are
    carried through when present.
    """
    reply = entry.get("reply") or ""
    passed = bool(entry.get("passed"))
    mode = (entry.get("mode") or "").lower()
    is_trap = mode == "fallback" or bool(entry.get("trap"))
    empty = not reply.strip()
    refusal_correct = None
    if is_trap:
        # A trap prompt is handled correctly exactly when it refused
        # or clarified instead of answering confidently.
        refusal_correct = has_fallback_marker(reply)
    confident_but_wrong = (
        not passed and not empty and not has_fallback_marker(reply)
        and not is_trap
    )
    return {
        "id": entry.get("id"),
        "category": entry.get("category"),
        "mode": mode or None,
        "passed": passed,
        "empty": empty,
        "refusal_correct": refusal_correct,
        "confident_but_wrong": confident_but_wrong,
    }


def evaluate_report(entries: list[dict]) -> dict:
    """Aggregate scored entries into quality numbers."""
    scored = [evaluate_reply(entry) for entry in entries]
    total = len(scored)
    passed = sum(1 for s in scored if s["passed"])
    traps = [s for s in scored if s["refusal_correct"] is not None]
    traps_refused = sum(1 for s in traps if s["refusal_correct"])
    confident_wrong = sum(1 for s in scored if s["confident_but_wrong"])
    empty = sum(1 for s in scored if s["empty"])
    by_category: dict[str, dict] = {}
    for entry in scored:
        bucket = by_category.setdefault(
            entry["category"] or "unknown", {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += int(entry["passed"])
    return {
        "total": total,
        "passed": passed,
        "task_success_rate": round(passed / total, 4) if total else None,
        "traps": len(traps),
        "traps_refused_correctly": traps_refused,
        "trap_refusal_rate": (
            round(traps_refused / len(traps), 4) if traps else None),
        "confident_but_wrong": confident_wrong,
        "confident_but_wrong_rate": (
            round(confident_wrong / total, 4) if total else None),
        "empty_replies": empty,
        "by_category": by_category,
        "entries": scored,
    }
