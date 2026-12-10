"""P1 benchmark expansion tests (tracker items 29 + 30).

The set grew from 30 to 205 prompts: 45 noisy-speech, 45
mispronunciation, 45 Hinglish slang, 40 multi-step. These tests pin
the expansion: count, schema, unique ids, per-category minimums, the
original 30 prompts unchanged, and scoring for one example per new
category — including the AgentLoop status gate for multi-step prompts
(a run that stops early fails even when the replies so far look
right). One test drives a real multi-step prompt through the real
AgentLoop on a throwaway fictional profile (``no_llm=True``); it
touches no network, no microphone, and no real user data.
"""

import datetime
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import (  # noqa: E402
    load_prompts,
    make_assistant,
    run_prompt,
    score_reply,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")

NOW = datetime.datetime(2026, 12, 1, 6, 41)  # Tuesday, 1 December 2026

#: The original 30 prompts (id, prompt) — the expansion must not
#: reword, remove, or reorder any of them.
ORIGINAL_30 = [
    ("b01", "what is the time"),
    ("b02", "what is the date today"),
    ("b03", "what day is it today"),
    ("b04", "calculate 45 * 12"),
    ("b05", "calculate 100 - 37"),
    ("b06", "calculate 7 * 8 + 2"),
    ("b07", "what is 12 times 8"),
    ("b08", "convert 5 kilometers to miles"),
    ("b09", "convert 100 celsius to fahrenheit"),
    ("b10", "is 17 a prime number"),
    ("b11", "square root of 144"),
    ("b12", "what can you do"),
    ("b13", "who are you"),
    ("b14", "hello"),
    ("b15", "tell me a joke"),
    ("b16", "flip a coin"),
    ("b17", "tell me a random fact"),
    ("b18", "samay kya hai"),
    ("b19", "time batao"),
    ("b20", "aaj ki date kya hai"),
    ("b21", "aaj kaun sa din hai"),
    ("b22", "tum kaun ho"),
    ("b23", "namaste"),
    ("b24", "aaj ki tareekh batao"),
    ("b25", "mujhe hasao"),
    ("b26", "paanch plus teen kitna hai"),
    ("b27", "what is 25 percent of 200"),
    ("b28", "what is the capital of france"),
    ("b29", "what is the capital of japan"),
    ("b30", "zzqx unknown gibberish"),
]

NEW_CATEGORIES = ("noisy_speech", "mispronunciation", "hinglish_slang",
                  "multi_step")


def test_prompt_count_at_least_200() -> None:
    prompts = load_prompts(PROMPTS_PATH)
    assert len(prompts) >= 200, f"expected 200+ prompts, got {len(prompts)}"


def test_prompt_ids_unique() -> None:
    prompts = load_prompts(PROMPTS_PATH)
    ids = [p["id"] for p in prompts]
    assert len(set(ids)) == len(ids), "prompt ids must be unique"


def test_prompt_schema_valid() -> None:
    prompts = load_prompts(PROMPTS_PATH)
    modes = {"contains", "any_of", "time", "date", "fallback", "replied"}
    for prompt in prompts:
        assert prompt["mode"] in modes, prompt["id"]
        assert prompt["category"], prompt["id"]
        assert prompt["prompt"], prompt["id"]
        assert prompt["prompt"] == prompt["prompt"].lower(), prompt["id"]
        if prompt["mode"] in ("contains", "any_of"):
            assert prompt["expected"], f"{prompt['id']} needs expected values"
        if prompt.get("agent_loop"):
            assert prompt["category"] == "multi_step", prompt["id"]
    multi = [p for p in prompts if p["category"] == "multi_step"]
    assert multi and all(p.get("agent_loop") for p in multi), \
        "every multi_step prompt must run through the AgentLoop"


def test_new_categories_present_with_minimum_counts() -> None:
    prompts = load_prompts(PROMPTS_PATH)
    for category in NEW_CATEGORIES:
        count = sum(1 for p in prompts if p["category"] == category)
        assert count >= 25, f"{category}: only {count} prompts, need >= 25"


def test_original_30_prompts_unchanged() -> None:
    prompts = load_prompts(PROMPTS_PATH)
    by_id = {p["id"]: p for p in prompts}
    assert [p["id"] for p in prompts[:30]] == [i for i, _ in ORIGINAL_30], \
        "the original 30 prompts must stay first, in order"
    for pid, text in ORIGINAL_30:
        assert by_id[pid]["prompt"] == text, f"{pid} was changed"


def test_llm_fallback_flags_only_llm_needing_categories() -> None:
    # Phase 3, 3.4/3.5: the expansion added 110 flags to the
    # original six (116 total — see test_benchmark.py for the
    # breakdown). PETER 6.0 Phase 3 added 7 more (tamil tm13-tm19),
    # 123 total. PETER 6.0 Phase 15 workstream 3 un-skipped 118
    # of the 123, leaving only tm13-tm17 flagged (see
    # test_benchmark.py). PETER 6.0 Phase 16 workstream 2
    # un-skipped those last 5 too, so no prompt carries the flag.
    # The old "only the original six" rule is gone; the rule now
    # is that a flag is allowed ONLY in an LLM-needing category,
    # and the count is pinned.
    from tests.test_benchmark import LLM_NEEDING_CATEGORIES

    prompts = load_prompts(PROMPTS_PATH)
    flagged = sorted(p["id"] for p in prompts if p.get("llm_fallback"))
    assert flagged == [], flagged
    assert len(flagged) == 0, f"flagged count changed: {len(flagged)}"
    by_id = {p["id"]: p for p in prompts}
    for pid in flagged:
        assert by_id[pid]["category"] in LLM_NEEDING_CATEGORIES, pid


def test_scoring_noisy_speech_example() -> None:
    # ns01: filler words around a time command — the time still counts.
    prompt = {"id": "ns01", "category": "noisy_speech", "mode": "time",
              "prompt": "umm what is the time"}
    assert score_reply(prompt, "It is 06:41 AM.", NOW)[0] is True
    assert score_reply(prompt, "Did you mean 'time in'?", NOW)[0] is False
    # ns26: a filler-broken arithmetic command fails honestly.
    prompt = {"id": "ns26", "category": "noisy_speech", "mode": "contains",
              "expected": ["540"], "prompt": "calculate 45 * 12 umm"}
    assert score_reply(prompt, "Sorry, I could not calculate that.")[0] is False


def test_scoring_mispronunciation_example() -> None:
    # mp21: a misspelled "calculate" is not routed to the calculator.
    prompt = {"id": "mp21", "category": "mispronunciation",
              "mode": "contains", "expected": ["540"],
              "prompt": "calculet 45 * 12"}
    assert score_reply(prompt, "Did you mean 'calculate emi'?")[0] is False
    assert score_reply(prompt, "The answer is 540.")[0] is True
    # mp02: a mild misspelling that still routes must pass.
    prompt = {"id": "mp02", "category": "mispronunciation", "mode": "time",
              "prompt": "wht is the time"}
    assert score_reply(prompt, "It is 06:41 AM.", NOW)[0] is True


def test_scoring_hinglish_slang_example() -> None:
    # hs01: colloquial Hinglish for the time.
    prompt = {"id": "hs01", "category": "hinglish_slang", "mode": "time",
              "prompt": "time ka ba"}
    assert score_reply(prompt, "It is 06:41 AM.", NOW)[0] is True
    # hs43: slang that breaks the help routing fails honestly.
    prompt = {"id": "hs43", "category": "hinglish_slang", "mode": "contains",
              "expected": ["set a timer", "tell the current time"],
              "prompt": "what can you do yaar"}
    assert score_reply(prompt, "Did you mean 'what can you do'?")[0] is False


class _FakeStep:
    def __init__(self, tool, status="done", verified=True, reply=""):
        self.tool = tool
        self.status = status
        self.verified = verified
        self.reply = reply


class _FakeRun:
    def __init__(self, status, replies, steps=()):
        self.status = status
        self.replies = list(replies)
        self.steps = list(steps)
        self.latency_ms = 1.0


class _FakeLoop:
    """Stand-in AgentLoop returning a canned run."""

    def __init__(self, ctx=None, store=None, **kwargs):
        pass

    def run(self, query):
        raise NotImplementedError


class _DoneLoop(_FakeLoop):
    def run(self, query):
        return _FakeRun(
            "done",
            ["It is 06:41 AM.", "Today is Tuesday, 01 December 2026."],
            [_FakeStep("time", reply="It is 06:41 AM."),
             _FakeStep("date", reply="Today is Tuesday, 01 December 2026.")],
        )


class _ClarificationLoop(_FakeLoop):
    """Stops early — but its replies so far would satisfy the mode."""

    def run(self, query):
        return _FakeRun(
            "needs_clarification",
            ["It is 06:41 AM.", "Today is Tuesday, 01 December 2026."],
            [_FakeStep("time", reply="It is 06:41 AM.")],
        )


class _StubAssistant:
    def __init__(self):
        self.say = print
        self.store = None
        self._last_route_ms = 0.0
        self._last_llm_ms = 0.0


def _multi_step_prompt():
    return {"id": "ms01", "category": "multi_step", "mode": "contains",
            "expected": ["it is", "today is"], "agent_loop": True,
            "prompt": "tell me the time and tell me the date"}


def test_scoring_multi_step_example(monkeypatch) -> None:
    # The joined step replies satisfy the mode and the loop finished.
    monkeypatch.setattr("peter.agent.AgentLoop", _DoneLoop)
    result = run_prompt(_StubAssistant(), _multi_step_prompt(), runs=1)
    assert result["passed"] is True
    assert result["attempts"][0]["agent_status"] == "done"
    assert [s["tool"] for s in result["attempts"][0]["agent_steps"]] == [
        "time", "date"]


def test_multi_step_status_gate(monkeypatch) -> None:
    # The replies contain every expected value, but the loop stopped
    # early (needs_clarification) — the prompt must still fail.
    monkeypatch.setattr("peter.agent.AgentLoop", _ClarificationLoop)
    result = run_prompt(_StubAssistant(), _multi_step_prompt(), runs=1)
    assert result["passed"] is False
    assert result["attempts"][0]["agent_status"] == "needs_clarification"
    assert "agent_loop status=needs_clarification" in \
        result["attempts"][0]["detail"]


def test_multi_step_live_loop() -> None:
    """One real multi-step prompt through the real AgentLoop, plus the
    formerly failing ms39 (Phase 3, 3.8: arithmetic clauses are now
    plannable as internal AgentLoop steps, so ms39 passes instead of
    ending in ``needs_clarification`` — the old limitation this test
    used to assert is fixed, see ``tests/test_agent_multistep.py``).

    ``make_assistant`` points ``PETER_PROFILE_DIR`` at its temp dir
    and (since Phase 19) ``PETER_SECONDBRAIN_DB`` /
    ``PETER_FILES_DIR`` / ``PETER_DISABLE_SCHEDULED_BACKUP`` at
    theirs, so this test saves and restores all four itself —
    otherwise later tests (e.g. test_good_morning_routine, or
    test_v35a asserting the default ``peter_files_dir``) load
    their config from a deleted temp dir and fail.
    """
    from evals.benchmarks.run_benchmark import _BENCH_ENV_VARS

    saved_env = {key: os.environ.get(key) for key in _BENCH_ENV_VARS}
    assistant, temp_dirs = make_assistant(no_llm=True)
    try:
        prompts = {p["id"]: p for p in load_prompts(PROMPTS_PATH)}
        ok = run_prompt(assistant, prompts["ms01"], runs=1)
        assert ok["passed"] is True, ok["attempts"][0]["detail"]
        fixed = run_prompt(assistant, prompts["ms39"], runs=1)
        assert fixed["passed"] is True, fixed["attempts"][0]["detail"]
        assert fixed["attempts"][0]["agent_status"] == "done"
    finally:
        for tmp in temp_dirs:
            shutil.rmtree(tmp, ignore_errors=True)
        for key, value in saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def test_prompt_set_has_no_real_personal_data() -> None:
    with open(PROMPTS_PATH, encoding="utf-8") as handle:
        raw = handle.read().lower()
    for forbidden in ("__real_person_name__", "__real_person_hometown__", "__real_person_university__"):
        assert forbidden not in raw, f"prompt set must not contain {forbidden!r}"
