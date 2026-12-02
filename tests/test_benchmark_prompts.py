"""Schema/counts validation for the public benchmark prompt set (v3).

PETER 5.0 Phase 3, tasks 3.4 + 3.5: the set grew from 205 to 1029
prompts, with a fixed held-out split in evals/benchmarks/held_out.json.

These tests load the real files and check structure only — no live
model calls, no network, no real Assistant. The live behaviour of the
prompts is measured by evals/benchmarks/run_benchmark.py itself.

What is enforced here:
- every prompt has id / category / mode / prompt, ids are unique;
- categories and modes are from the known sets;
- modes that need an expected value have one (non-empty strings),
  modes that do not need one have none;
- optional flags are well-typed (llm_fallback / agent_loop are bools,
  absent is a list of strings, tool is one of the 14 shipped
  function-calling tools);
- dialogue groups (memory / reference / multi-turn) are consecutive
  in the file, turns are 1..N, and no group is split across the
  held-out / tuning partition;
- the held-out file records seed 20261202, its ids match its prompts,
  its per-category counts match, and held-out + tuning == the full set;
- total >= 1000 prompts with the exact per-category counts of v3;
- no real personal data in any prompt text (sample user is the
  fictional "Alex"; no phone/PNR-shaped 10+ digit runs, no email
  addresses, no "Golu");
- every prompt scores cleanly through the runner's own score_reply
  with a canned reply (the scorer must not raise on any shipped mode).
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import (  # noqa: E402
    filter_prompts, load_prompts, score_reply)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")
HELD_OUT_PATH = os.path.join(ROOT, "evals", "benchmarks", "held_out.json")

HELD_OUT_SEED = 20261202

#: Categories in the v3 set (13 original + 16 added in Phase 3).
CATEGORIES = {
    "time_date", "arithmetic", "convert", "math", "help_intro",
    "greeting_fun", "hinglish", "llm_path", "unknown", "noisy_speech",
    "mispronunciation", "hinglish_slang", "multi_step",
    "bhojpuri", "devanagari", "memory_recall", "reference_resolution",
    "multi_turn", "reasoning", "browser_automation", "function_calling",
    "code_mixed", "ambiguous", "tool_failure", "adversarial", "offline",
    "real_world_workflows",
}

#: Scoring modes the runner implements.
MODES = {"contains", "any_of", "time", "date", "fallback", "replied"}

#: Modes that require a non-empty "expected" list.
MODES_NEED_EXPECTED = {"contains", "any_of"}

#: The 14 shipped function-calling tools (peter/function_calling.py).
FUNCTION_CALLING_TOOLS = {
    "set_timer", "set_alarm", "add_expense", "weather", "search_notes",
    "get_expenses_today", "remember", "add_reminder", "get_time",
    "get_date", "tell_joke", "wiki_search", "get_news", "get_quote",
}

#: Exact per-category counts of the v3 set (205 original + 824 new).
EXPECTED_COUNTS = {
    "adversarial": 40, "ambiguous": 30, "arithmetic": 24,
    "bhojpuri": 60, "browser_automation": 40, "code_mixed": 50,
    "convert": 18, "devanagari": 25, "function_calling": 84,
    "greeting_fun": 4, "help_intro": 2, "hinglish": 9,
    "hinglish_slang": 65, "llm_path": 33, "math": 17,
    "memory_recall": 40, "mispronunciation": 85, "multi_step": 80,
    "multi_turn": 32, "noisy_speech": 85, "offline": 30,
    "real_world_workflows": 40, "reasoning": 70,
    "reference_resolution": 32, "time_date": 3, "tool_failure": 30,
    "unknown": 1,
}


def _load_prompts():
    prompts = load_prompts(PROMPTS_PATH)
    assert isinstance(prompts, list)
    return prompts


def test_total_and_counts():
    prompts = _load_prompts()
    assert len(prompts) == 1029, f"total {len(prompts)} != 1029"
    assert len(prompts) >= 1000
    counts = {}
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts == EXPECTED_COUNTS, (
        "per-category counts drifted: "
        + ", ".join(f"{c}: {counts.get(c, 0)}!={n}"
                    for c, n in sorted(EXPECTED_COUNTS.items())
                    if counts.get(c, 0) != n))


def test_ids_unique_and_shape():
    prompts = _load_prompts()
    ids = [p["id"] for p in prompts]
    assert len(ids) == len(set(ids)), "duplicate prompt ids"
    for p in prompts:
        assert isinstance(p["id"], str) and p["id"], p
        assert isinstance(p["prompt"], str) and p["prompt"].strip(), p
        assert p["category"] in CATEGORIES, p
        assert p["mode"] in MODES, p
        if p["mode"] in MODES_NEED_EXPECTED:
            exp = p.get("expected")
            assert isinstance(exp, list) and exp, p
            assert all(isinstance(e, str) and e for e in exp), p
        else:
            assert "expected" not in p, p
        for flag in ("llm_fallback", "agent_loop"):
            if flag in p:
                assert isinstance(p[flag], bool), p
        if "absent" in p:
            assert isinstance(p["absent"], list) and all(
                isinstance(a, str) and a for a in p["absent"]), p
        if "tool" in p:
            assert p["tool"] in FUNCTION_CALLING_TOOLS, p
        if "note" in p:
            assert isinstance(p["note"], str) and p["note"], p


def test_original_205_unchanged():
    """The first 205 prompts are the v2 set, in order, untouched."""
    prompts = _load_prompts()
    assert prompts[0]["id"] == "b01"
    assert prompts[204]["id"] == "ms40"
    assert [p["id"] for p in prompts[:205]] == (
        [f"b{i:02d}" for i in range(1, 31)]
        + [f"ns{i:02d}" for i in range(1, 46)]
        + [f"mp{i:02d}" for i in range(1, 46)]
        + [f"hs{i:02d}" for i in range(1, 46)]
        + [f"ms{i:02d}" for i in range(1, 41)])


def test_dialogue_groups_consecutive_and_complete():
    prompts = _load_prompts()
    groups = {}
    for i, p in enumerate(prompts):
        if "dialogue" in p:
            groups.setdefault(p["dialogue"], []).append((i, p))
    assert groups, "no dialogue groups found"
    for dlg, members in groups.items():
        idxs = [i for i, _ in members]
        assert idxs == list(range(idxs[0], idxs[0] + len(idxs))), (
            f"dialogue {dlg} is not consecutive in the file")
        turns = sorted(p["turn"] for _, p in members)
        assert turns == list(range(1, len(members) + 1)), (
            f"dialogue {dlg} turns are not 1..N: {turns}")
        assert len({p["category"] for _, p in members}) == 1, dlg


def test_no_real_personal_data():
    prompts = _load_prompts()
    for p in prompts:
        text = p["prompt"]
        assert "golu" not in text.lower(), p
        assert not re.search(r"\d{10,}", text), p
        assert "@" not in text, p


def test_scorer_accepts_every_prompt():
    """score_reply must not raise on any shipped prompt/mode."""
    prompts = _load_prompts()
    for p in prompts:
        canned = " ".join(p.get("expected") or ["ok"]) or "ok"
        if p["mode"] == "time":
            canned = "It is 12:00 PM."
        elif p["mode"] == "date":
            import datetime
            canned = "Today is " + datetime.datetime.now().strftime(
                "%A, %d %B %Y") + "."
        elif p["mode"] == "fallback":
            canned = "I did not understand, please clarify."
        passed, _detail = score_reply(p, canned)
        assert isinstance(passed, bool)


def test_llm_fallback_filter_counts():
    prompts = _load_prompts()
    attempted, skipped = filter_prompts(prompts, skip_llm_fallback=True)
    assert len(skipped) == 116, f"llm_fallback prompts: {len(skipped)} != 116"
    assert len(attempted) == 913
    assert all(not p.get("llm_fallback") for p in attempted)
    assert all(p.get("llm_fallback") for p in skipped)


def test_held_out_split():
    with open(HELD_OUT_PATH, encoding="utf-8") as fh:
        held = json.load(fh)
    prompts = _load_prompts()
    assert held["seed"] == HELD_OUT_SEED
    assert held["version"] == 3
    assert "EVALUATION ONLY" in held["policy"]
    held_prompts = held["prompts"]
    assert [p["id"] for p in held_prompts] == held["held_out_ids"]
    assert held["held_out_count"] == len(held_prompts) == 176
    assert held["tuning_count"] == 853
    assert held["total_prompts"] == 1029
    by_id = {p["id"]: p for p in prompts}
    assert set(held["held_out_ids"]).isdisjoint(held["tuning_ids"])
    assert (set(held["held_out_ids"]) | set(held["tuning_ids"])
            == set(by_id))
    # counts per category match the file
    for cat, bucket in held["counts_per_category"].items():
        total = sum(1 for p in prompts if p["category"] == cat)
        held_n = sum(1 for p in held_prompts if p["category"] == cat)
        assert bucket == {"total": total, "held_out": held_n,
                          "tuning": total - held_n}, cat
    # held-out prompts keep prompts.json order
    order = {p["id"]: i for i, p in enumerate(prompts)}
    ids = [p["id"] for p in held_prompts]
    assert ids == sorted(ids, key=lambda i: order[i])
    # dialogue groups are atomic across the split
    for p in held_prompts:
        if "dialogue" in p:
            siblings = [q["id"] for q in prompts
                        if q.get("dialogue") == p["dialogue"]]
            assert all(s in held["held_out_ids"] for s in siblings), p
    for pid in held["tuning_ids"]:
        p = by_id[pid]
        if "dialogue" in p:
            siblings = [q["id"] for q in prompts
                        if q.get("dialogue") == p["dialogue"]]
            assert all(s in held["tuning_ids"] for s in siblings), p
