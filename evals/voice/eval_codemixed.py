"""Text-level code-mixed (Hinglish) conversation eval (P4.1, item 97).

What this measures — and what it does NOT:

* TEXT-LEVEL ONLY. Every turn is typed into
  ``Assistant.telegram_reply()`` (the assistant's text path) in one
  session, in order, so follow-up turns see the conversation. No
  audio, no STT, no microphone: this says NOTHING about voice
  conversation quality. Do not quote these numbers as voice
  numbers.
* Intent-routing accuracy: the tool (or the guard/calculate
  outcome) the turn actually produced, against the intent in
  ``codemixed_turns.json``. ``guard:about_user`` turns are answered
  by the taught-memory guard before the router runs — correct means
  the right answer with no tool routed. ``calculate`` turns take
  the arithmetic branch — correct means the reply contains the
  computed result.
* Local-answer rate: the reply came from a local tool/guard, not
  from "did not understand", a "did you mean" suggestion, or the
  on-device LLM fallback.
* Reply-language retention: whether the reply stays in the user's
  mixed language. Peter's tool replies are English templates today,
  so this metric is expected to show the gap honestly:
  ``mixed_or_hindi`` (Devanagari or Roman-Hindi words in the
  reply), ``neutral`` (a bare value — digits/punctuation only),
  ``english`` (everything else).

Replies recorded in the results JSON have the user's display name
redacted to ``<name>`` (the eval runs against the live profile
config, which knows the user's name; the repo must not gain a
copy of it).

Usage (from the repo root)::

    python evals/voice/eval_codemixed.py [--out evals/voice/codemixed_results.json]

Writes the results JSON and prints a summary. Slow turns (weather,
news) hit the network; a turn that falls through to the local LLM
is the slowest thing in the run, so the set is chosen to route
locally.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
EVALS_DIR = os.path.join(REPO_ROOT, "evals", "voice")
TURNS_PATH = os.path.join(EVALS_DIR, "codemixed_turns.json")
DEFAULT_OUT = os.path.join(EVALS_DIR, "codemixed_results.json")

METHOD = (
    "TEXT-LEVEL ONLY — no voice: 26 code-mixed (Hinglish) turns "
    "typed into the assistant's text path in one session, in order. "
    "Measures intent-routing accuracy, local-answer rate, and "
    "whether the reply stays in the user's mixed language. This is "
    "NOT a voice conversation measurement."
)

#: Reply markers that mean the turn did NOT get a local answer.
NON_LOCAL_MARKERS = (
    "did not understand",
    "did you mean",
    "from on-device ai",
)

#: Roman-Hindi / Bhojpuri words that mark a reply as mixed/Hindi.
from peter.hinglish import MIXED_WORDS, NUMBER_WORDS  # noqa: E402

_HINDI_REPLY_WORDS = frozenset(
    list(MIXED_WORDS) + list(NUMBER_WORDS)
    + ["ba", "bani", "kaisan", "hamar", "tohar", "raur", "kaise",
       "kaha", "bajal", "khabar", "haal", "batao", "sunao", "lagao"]
)
_WORD_RE = re.compile(r"[a-z']+")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")
_NEUTRAL_RE = re.compile(r"^[\d\s:.,%°+\-₹/()apmAPM]*$")


def classify_reply(reply: str) -> str:
    """Reply language: "mixed_or_hindi" | "neutral" | "english".

    Devanagari characters or Roman-Hindi words in the reply mean
    it stayed (partly) in the user's language. A bare value
    (digits/punctuation only) is language-neutral. Everything else
    is an English reply.
    """
    text = reply or ""
    if _DEVANAGARI_RE.search(text):
        return "mixed_or_hindi"
    words = set(_WORD_RE.findall(text.lower()))
    if words & _HINDI_REPLY_WORDS:
        return "mixed_or_hindi"
    if _NEUTRAL_RE.match(text.strip()) and any(ch.isdigit() for ch in text):
        return "neutral"
    return "english"


def is_local_answer(reply: str | None) -> bool:
    """True when the reply came from a local tool/guard, not a fallback."""
    if not reply:
        return False
    lowered = reply.lower()
    return not any(marker in lowered for marker in NON_LOCAL_MARKERS)


def load_turns(path: str = TURNS_PATH) -> list[dict]:
    """Eval turns (``[{id, turn, expected, ...}]``) from JSON."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)["turns"]


def run_eval(turns: list[dict]) -> dict:
    """Run every turn through the assistant's text path; score it."""
    from peter.assistant import Assistant
    from peter.config import Config

    rows: list[dict] = []
    with tempfile.TemporaryDirectory() as profile_dir:
        assistant = Assistant(Config.load(None), profile_dir,
                              text_mode=True)
        display_name = (assistant.config.display_name or "").strip()
        first_name = display_name.split()[0] if display_name else ""

        def redact(text: str) -> str:
            if not text:
                return text
            if display_name:
                text = text.replace(display_name, "<name>")
            if first_name and first_name != display_name:
                text = text.replace(first_name, "<name>")
            return text

        for turn in turns:
            route_before = assistant._last_route
            reply = assistant.telegram_reply(turn["turn"])
            route_after = assistant._last_route
            routed = None
            confidence = None
            if route_after is not route_before and route_after is not None:
                if route_after.tool is not None:
                    routed = route_after.tool.name
                confidence = round(route_after.confidence, 2)
            expected = turn["expected"]
            if expected.startswith("guard:"):
                correct = (
                    routed is None
                    and reply is not None
                    and turn.get("expected_reply_contains", "") in reply
                )
                outcome = "guard"
            elif expected == "calculate":
                correct = (
                    reply is not None
                    and turn.get("expected_reply_contains", "") in reply
                )
                outcome = "calculate"
            else:
                correct = routed == expected
                outcome = routed
            reply_lang = classify_reply(reply or "")
            rows.append({
                "id": turn["id"],
                "turn": turn["turn"],
                "expected": expected,
                "routed_tool": routed,
                "confidence": confidence,
                "outcome": outcome,
                "correct": bool(correct),
                "reply": redact(reply or ""),
                "reply_language": reply_lang,
                "local_answer": is_local_answer(reply),
            })
    n = len(rows)
    correct = sum(1 for r in rows if r["correct"])
    local = sum(1 for r in rows if r["local_answer"])
    lang_counts = {name: sum(1 for r in rows if r["reply_language"] == name)
                   for name in ("mixed_or_hindi", "neutral", "english")}
    return {
        "method": METHOD,
        "date": "2026-12-01",
        "n": n,
        "routing_correct": correct,
        "routing_accuracy": round(correct / n, 3) if n else None,
        "local_answers": local,
        "local_answer_rate": round(local / n, 3) if n else None,
        "reply_language_counts": lang_counts,
        "reply_language_mixed_or_hindi": lang_counts["mixed_or_hindi"],
        "turns": rows,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--turns", default=TURNS_PATH)
    args = parser.parse_args(argv)

    turns = load_turns(args.turns)
    result = run_eval(turns)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
    print(f"turns: {result['n']}")
    print(f"routing accuracy: {result['routing_correct']}/{result['n']} "
          f"= {result['routing_accuracy']}")
    print(f"local answers: {result['local_answers']}/{result['n']} "
          f"= {result['local_answer_rate']}")
    print(f"reply language: {result['reply_language_counts']} "
          f"(TEXT-LEVEL only — not voice conversation quality)")
    for row in result["turns"]:
        if not row["correct"]:
            print(f"  MISS {row['id']}: {row['turn']!r} expected "
                  f"{row['expected']}, got {row['routed_tool']!r} "
                  f"-> {row['reply'][:100]!r}")
    print(f"results written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
