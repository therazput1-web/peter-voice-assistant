"""PETER 6.0 Phase 8, workstream D — benchmark expansion.

+41 tuning prompts (rs121-rs135, td01-td06, hi01-hi04, gf01-gf02,
hg01-hg06, ar21-ar24, cv17-cv20), 1225 -> 1266 total. Every one
was probe-verified through the real text-mode Assistant before
it was added (see ~/workspace/peter-phase60-8/expansion/
probe*.log). No microphone, model or network needed here: these
tests load the prompt file and check structure only.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")

#: The 42 Phase 8 tuning-only ids (see
#: tests/test_benchmark_prompts.py NEW_PHASE8_IDS).
NEW_PHASE8_IDS = (
    {f"rs{i}" for i in range(121, 136)}
    | {f"td{i:02d}" for i in range(1, 7)}
    | {f"hi{i:02d}" for i in range(1, 5)}
    | {f"gf{i:02d}" for i in range(1, 3)}
    | {f"hg{i:02d}" for i in range(1, 7)}
    | {f"ar{i}" for i in range(21, 25)}
    | {f"cv{i}" for i in range(17, 21)}
)


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1225 at Phase 7; Phase 8 added 41 more; Phase 9 added 26
    # more (fa01-fa04, gc01-gc04, np01-np02, dg01-dg04, rm01-rm02,
    # cv21-cv30); Phase 10 added 28 more; Phase 11 added 42 more;
    # Phase 12 added 10 more.
    assert len(prompts) == 1537
    by_id = {p["id"]: p for p in prompts}
    assert NEW_PHASE8_IDS <= set(by_id), NEW_PHASE8_IDS - set(by_id)
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE8_IDS:
        text = " ".join(by_id[pid]["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    for pid in NEW_PHASE8_IDS:
        assert not by_id[pid].get("llm_fallback"), pid


def test_new_prompts_expected_counts() -> None:
    """Per-category counts after the Phase 8 expansion.

    Phase 9 added 16 math + 10 convert prompts on top of these;
    Phase 10 added 28 more math prompts (math 33 -> 61);
    Phase 11 added 42 more math prompts (math 61 -> 103);
    Phase 12 added 10 more math prompts (math 103 -> 113);
    Phase 12 workstream 1 added 43 more math prompts
    (math 113 -> 156); Phase 13 workstream 3 added 20 more math
    prompts (math 156 -> 176); Phase 15 workstream 3 added 16
    more reasoning prompts (reasoning 135 -> 151) and 8 llm_path
    prompts (llm_path 33 -> 41); Phase 17 workstream 4 added 4
    more greeting_fun prompts (greeting_fun 6 -> 10) and 1 more
    hinglish prompt (hinglish 15 -> 16); Phase 18 workstream 3
    added 2 more greeting_fun prompts (greeting_fun 10 -> 12)
    and 1 more reasoning prompt (reasoning 151 -> 152).
    """
    prompts = _load_prompts()
    counts = {}
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts["reasoning"] == 152
    assert counts["time_date"] == 9
    assert counts["help_intro"] == 6
    assert counts["greeting_fun"] == 12
    assert counts["hinglish"] == 16
    assert counts["arithmetic"] == 28
    assert counts["convert"] == 32
    assert counts["math"] == 176
