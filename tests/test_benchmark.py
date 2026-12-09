"""Benchmark harness tests (Phase 6 prep) — scoring/reporting only.

No live model calls, no network, no real Assistant: the harness logic
is tested with canned replies and a stub assistant. The real baseline
run is produced by ``evals/benchmarks/run_benchmark.py`` itself.
"""

import datetime
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import evals.benchmarks.run_benchmark as run_benchmark  # noqa: E402
from evals.benchmarks.run_benchmark import (  # noqa: E402
    _merge_prompt_result,
    classify_path,
    filter_prompts,
    load_prompts,
    median_ms,
    percentile,
    run,
    run_prompt,
    score_reply,
    summarize,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")

NOW = datetime.datetime(2026, 11, 30, 16, 14)  # Monday, 30 November 2026


def test_score_contains_all_expected() -> None:
    prompt = {"mode": "contains", "expected": ["540"]}
    assert score_reply(prompt, "The answer is 540.")[0] is True
    assert score_reply(prompt, "The answer is 541.")[0] is False
    prompt = {"mode": "contains", "expected": ["set a timer", "tell the current time"]}
    assert score_reply(prompt, "set a timer — Set a timer; time — Tell the current time")[0] is True
    assert score_reply(prompt, "set a timer — Set a timer")[0] is False


def test_score_any_of() -> None:
    prompt = {"mode": "any_of",
              "expected": ["good morning", "good afternoon", "good evening"]}
    assert score_reply(prompt, "Good afternoon, friend.")[0] is True
    assert score_reply(prompt, "Good night, friend.")[0] is False
    prompt = {"mode": "any_of", "expected": ["heads", "tails"]}
    assert score_reply(prompt, "Heads!")[0] is True


def test_score_time_matches_now_within_one_minute() -> None:
    prompt = {"mode": "time"}
    assert score_reply(prompt, "It is 04:14 PM.", NOW)[0] is True
    # The clock ticking mid-command is tolerated.
    assert score_reply(prompt, "It is 04:13 PM.", NOW)[0] is True
    assert score_reply(prompt, "It is 04:15 PM.", NOW)[0] is True
    # Two minutes off is a wrong time, not a tick.
    assert score_reply(prompt, "It is 04:12 PM.", NOW)[0] is False
    assert score_reply(prompt, "It is 09:14 AM.", NOW)[0] is False
    assert score_reply(prompt, "I do not know the time.", NOW)[0] is False


def test_score_date_matches_today() -> None:
    prompt = {"mode": "date"}
    assert score_reply(prompt, "Today is Monday, 30 November 2026.", NOW)[0] is True
    assert score_reply(prompt, "Today is Tuesday, 1 December 2026.", NOW)[0] is False


def test_score_fallback_needs_a_marker() -> None:
    prompt = {"mode": "fallback"}
    assert score_reply(prompt, "It seems like you're talking gibberish.")[0] is True
    assert score_reply(prompt, "Can you please clarify what you meant?")[0] is True
    # A confident invented answer is not a graceful failure.
    assert score_reply(prompt, "The capital of France is Paris.")[0] is False
    assert score_reply(prompt, "")[0] is False


def test_score_replied_and_absent_guard() -> None:
    prompt = {"mode": "replied"}
    assert score_reply(prompt, "Why did the chicken cross the road?")[0] is True
    assert score_reply(prompt, "")[0] is False
    # A "did you mean" suggestion is a recovery, not a completed joke.
    prompt = {"mode": "replied", "absent": ["did you mean"]}
    assert score_reply(prompt, "Did you mean 'mujhse sawal'?")[0] is False
    assert score_reply(prompt, "A programmer joke.")[0] is True
    # The absent guard also applies to value-exact modes.
    prompt = {"mode": "contains", "expected": ["50"], "absent": ["did you mean"]}
    assert score_reply(prompt, "Did you mean 'percent kitna'? 50")[0] is False


def test_score_unknown_mode_raises() -> None:
    try:
        score_reply({"mode": "fuzzy-similarity"}, "anything")
    except ValueError:
        return
    raise AssertionError("unknown scoring mode must raise ValueError")


def test_classify_path_from_prefix() -> None:
    assert classify_path("From the web: The capital of Japan is Tokyo.") == "web"
    assert classify_path("From on-device AI: The capital is Paris.") == "llm"
    assert classify_path("It is 04:14 PM.") == "local"
    assert classify_path("") == "none"
    assert classify_path("   ") == "none"


def test_median_and_percentile() -> None:
    assert median_ms([1.0, 2.0, 3.0]) == 2.0
    assert median_ms([1.0, 2.0]) == 1.5
    assert median_ms([]) is None
    assert percentile([10, 20, 30, 40, 50], 95) == 50
    assert percentile([], 95) is None


class StubAssistant:
    """Minimal stand-in for Assistant: canned replies, staged timings."""

    def __init__(self, replies: dict[str, str]):
        self.replies = replies
        self.say = print
        self._last_route_ms = 0.5
        self._last_llm_ms = 0.0

    def handle(self, query: str) -> None:
        self.say(self.replies.get(query, ""))


def test_run_prompt_majority_and_median() -> None:
    stub = StubAssistant({"calculate 45 * 12": "The answer is 540."})
    prompt = {"id": "b04", "category": "arithmetic", "mode": "contains",
              "expected": ["540"], "prompt": "calculate 45 * 12"}
    result = run_prompt(stub, prompt, runs=3)
    assert result["passed"] is True
    assert result["pass_fraction"] == "3/3"
    assert result["median_latency_ms"] is not None
    assert result["path"] == "local"
    assert len(result["attempts"]) == 3


def test_run_prompt_failing_prompt_and_crash() -> None:
    stub = StubAssistant({"aaj ki tareekh batao": "Did you mean 'tell me about me'?"})
    prompt = {"id": "b24", "category": "hinglish", "mode": "date",
              "prompt": "aaj ki tareekh batao"}
    result = run_prompt(stub, prompt, runs=3)
    assert result["passed"] is False
    assert result["pass_fraction"] == "0/3"

    class CrashingAssistant(StubAssistant):
        def handle(self, query: str) -> None:
            raise RuntimeError("boom")

    result = run_prompt(CrashingAssistant({}), prompt, runs=1)
    assert result["passed"] is False
    assert "RuntimeError" in result["attempts"][0]["detail"]


def test_summarize_roll_up() -> None:
    results = [
        {"category": "arithmetic", "passed": True, "over_budget": False,
         "path": "local",
         "attempts": [{"latency_ms": 1.0}, {"latency_ms": 2.0}]},
        {"category": "arithmetic", "passed": False, "over_budget": True,
         "path": "llm",
         "attempts": [{"latency_ms": 12000.0}, {"latency_ms": 13000.0}]},
    ]
    summary = summarize(results)
    assert summary["total_prompts"] == 2
    assert summary["passed_prompts"] == 1
    assert summary["task_success_rate"] == 0.5
    assert summary["by_category"]["arithmetic"] == {"total": 2, "passed": 1}
    assert summary["by_path"] == {"local": {"total": 1, "passed": 1},
                                  "llm": {"total": 1, "passed": 0}}
    assert summary["over_budget_prompts"] == 1
    assert summary["max_latency_ms"] == 13000.0


def test_filter_prompts_skip_llm_fallback() -> None:
    prompts = [
        {"id": "b01", "prompt": "what is the time"},
        {"id": "b25", "prompt": "mujhe hasao", "llm_fallback": True},
        {"id": "b30", "prompt": "zzqx unknown gibberish", "llm_fallback": True},
    ]
    attempted, skipped = filter_prompts(prompts, skip_llm_fallback=True)
    assert [p["id"] for p in attempted] == ["b01"]
    assert [p["id"] for p in skipped] == ["b25", "b30"]
    attempted, skipped = filter_prompts(prompts, skip_llm_fallback=False)
    assert len(attempted) == 3
    assert skipped == []


#: Categories whose prompts legitimately reach the on-device LLM
#: (Phase 3, 3.4/3.5 expansion — docs/benchmark-expansion.md §6):
#: reasoning and llm_path need the model to answer at all; the
#: language categories (bhojpuri, devanagari, hinglish, code_mixed)
#: need it for understanding; unknown is the unanswerable prompt.
#: No other category may carry the flag.
LLM_NEEDING_CATEGORIES = frozenset({
    "reasoning", "llm_path", "bhojpuri", "devanagari", "hinglish",
    "unknown", "code_mixed", "tamil",
})


def test_prompt_set_llm_fallback_flags() -> None:
    # Phase 3, 3.4/3.5: the expansion added 110 flags (reasoning 70,
    # llm_path 33, bhojpuri 5, devanagari 4, hinglish 2, unknown 1,
    # code_mixed 1) to the original six — 116 in total. PETER 6.0
    # Phase 3 added 7 more (tamil tm13-tm19) — 123 in total. PETER
    # 6.0 Phase 15 workstream 3 un-skipped 118 of the 123 (the 84
    # that already passed locally plus the 34 the new handlers and
    # facts now answer deterministically), leaving only the 5
    # vacuous Tamil greetings tm13-tm17 flagged. PETER 6.0 Phase
    # 16 workstream 2 un-skipped those last 5 too (the Tamil
    # phrase map in peter/hinglish.py now answers them), so no
    # prompt carries the flag. The count is pinned so an
    # accidental flag change breaks loudly, and every flagged
    # prompt must sit in an LLM-needing category.
    prompts = load_prompts(PROMPTS_PATH)
    flagged = sorted(p["id"] for p in prompts if p.get("llm_fallback"))
    assert flagged == [], flagged
    assert len(flagged) == 0, f"flagged count changed: {len(flagged)}"
    by_id = {p["id"]: p for p in prompts}
    for pid in flagged:
        assert by_id[pid]["category"] in LLM_NEEDING_CATEGORIES, pid


def test_prompt_set_structure() -> None:
    prompts = load_prompts(PROMPTS_PATH)
    # P1 expansion (tracker 29): 30 -> 205 prompts (v2). The count is
    # pinned exactly in tests/test_benchmark_p1.py; here it must only
    # never shrink below the 200-prompt bar again.
    assert len(prompts) >= 200
    ids = [p["id"] for p in prompts]
    assert len(set(ids)) == len(ids), "prompt ids must be unique"
    modes = {"contains", "any_of", "time", "date", "fallback", "replied"}
    categories = set()
    for prompt in prompts:
        assert prompt["mode"] in modes
        assert prompt["category"]
        assert prompt["prompt"] and prompt["prompt"] == prompt["prompt"].lower()
        categories.add(prompt["category"])
        if prompt["mode"] in ("contains", "any_of"):
            assert prompt["expected"], f"{prompt['id']} needs expected values"
    assert "hinglish" in categories
    assert "llm_path" in categories
    assert "unknown" in categories


def test_prompt_set_has_no_real_personal_data() -> None:
    with open(PROMPTS_PATH, encoding="utf-8") as handle:
        raw = handle.read().lower()
    for forbidden in ("__real_person_name__", "__real_person_hometown__", "__real_person_university__"):
        assert forbidden not in raw, f"prompt set must not contain {forbidden!r}"


def test_fictional_profile_is_fictional() -> None:
    # The fixture ships as fictional-profile.json: a file named
    # knowledge.json would match the `knowledge.json` gitignore rule
    # (local-only profile data) and never reach a fresh clone.
    profile_path = os.path.join(ROOT, "evals", "benchmarks", "profile",
                                "fictional-profile.json")
    with open(profile_path, encoding="utf-8") as handle:
        profile = json.load(handle)
    assert profile["name"] == "Alex"
    assert "Example" in profile["college"]
    config_path = os.path.join(ROOT, "evals", "benchmarks", "benchmark_config.json")
    with open(config_path, encoding="utf-8") as handle:
        config = json.load(handle)
    assert config["user_name"] == "Alex"


# ------------------------------------------------- F3 (PETER 6.0 Phase 2):
# scoring must normalise whitespace/newlines before substring
# matching — an LLM reply of "0.\n5 is bigger" is semantically
# "0.5 is bigger" (held-out rs43), and a reply split across lines
# must not fail an otherwise correct answer.


def test_score_newline_inside_expected_value() -> None:
    # rs43 (held out): the LLM replied "0.\n5 is bigger" for
    # "which is bigger, 0.25 or 0.5" — the expected "0.5" was
    # split by a newline, so the old scorer failed a right answer.
    prompt = {"mode": "contains", "expected": ["0.5"]}
    assert score_reply(prompt, "From on-device AI: 0.\n5 is bigger.")[0] is True
    assert score_reply(prompt, "From on-device AI: 0.5 is bigger.")[0] is True
    # A genuinely different value still fails.
    assert score_reply(prompt, "From on-device AI: 0.\n25 is bigger.")[0] is False


def test_score_newline_inside_multiword_expected() -> None:
    prompt = {"mode": "contains", "expected": ["bengal tiger"]}
    assert score_reply(
        prompt, "The national animal of India is the Bengal\nTiger."
    )[0] is True
    assert score_reply(
        prompt, "The national animal of India is the Asian elephant."
    )[0] is False


def test_score_whitespace_normalisation_any_of_and_absent() -> None:
    prompt = {"mode": "any_of", "expected": ["heads", "tails"]}
    assert score_reply(prompt, "Hea\nds!")[0] is True
    # The absent guard still catches forbidden text split across lines.
    prompt = {"mode": "replied", "absent": ["did you mean"]}
    assert score_reply(prompt, "Did\nyou mean 'time'?")[0] is False
    assert score_reply(prompt, "A programmer joke.")[0] is True


def test_score_newline_in_fallback_marker() -> None:
    prompt = {"mode": "fallback"}
    assert score_reply(prompt, "I did not\nunderstand that.")[0] is True
    assert score_reply(prompt, "The capital of France is Paris.")[0] is False


# ---------------------------------------------------------------------------
# PETER 6.0 Phase 13, workstream 2 — runs must be independent passes.
#
# run_prompt() repeats one prompt in place on one assistant, which is
# NOT an independent measurement for stateful prompts: a habit add
# passes once and then answers "already in your habits" (1/3), and
# the error-recovery counter escalates across repeats so a prompt
# after two unknown failures gets the step-3 reply (0/3 for ad28).
# run() therefore runs independent full passes with a fresh assistant
# per pass. These tests pin that split: run_prompt keeps its
# in-place behaviour, run() does not inherit it.
# ---------------------------------------------------------------------------


class StatefulStubAssistant(StubAssistant):
    """A write that succeeds once, then refuses as a duplicate.

    Mirrors the real habit-add handler: the first "add a habit
    exercise" answers "Habit added", every later one answers
    "already in your habits". Stateless prompts answer from the
    canned replies dict like the parent stub.
    """

    def __init__(self, replies: dict[str, str]):
        super().__init__(replies)
        self.seen: set[str] = set()

    def handle(self, query: str) -> None:
        if query == "add a habit exercise":
            if query in self.seen:
                self.say("exercise is already in your habits.")
            else:
                self.seen.add(query)
                self.say("Habit added: exercise.")
            return
        super().handle(query)


HABIT_PROMPT = {
    "id": "rw02",
    "category": "real_world_workflows",
    "mode": "contains",
    "expected": ["habit added"],
    "prompt": "add a habit exercise",
}
SUM_PROMPT = {
    "id": "b04",
    "category": "arithmetic",
    "mode": "contains",
    "expected": ["540"],
    "prompt": "calculate 45 * 12",
}


def test_run_prompt_still_repeats_in_place_on_one_assistant() -> None:
    """run_prompt(runs=3) on one assistant repeats the state: the
    habit prompt passes only its first attempt (1/3). This is the
    old whole-run failure mode, pinned here so the fix stays in
    run() and nobody "fixes" it by changing run_prompt."""
    stub = StatefulStubAssistant({"calculate 45 * 12": "The answer is 540."})
    result = run_prompt(stub, HABIT_PROMPT, runs=3)
    assert result["passed"] is False
    assert result["pass_fraction"] == "1/3"


def test_merge_prompt_result_majority_and_medians() -> None:
    attempts = [
        {
            "passed": True,
            "latency_ms": 10.0,
            "route_ms": 1.0,
            "llm_ms": 0.0,
            "path": "local",
        },
        {
            "passed": True,
            "latency_ms": 30.0,
            "route_ms": 3.0,
            "llm_ms": 0.0,
            "path": "local",
        },
        {
            "passed": False,
            "latency_ms": 20.0,
            "route_ms": 2.0,
            "llm_ms": 0.0,
            "path": "local",
        },
    ]
    result = _merge_prompt_result(SUM_PROMPT, attempts)
    assert result["passed"] is True
    assert result["pass_fraction"] == "2/3"
    assert result["median_latency_ms"] == 20.0
    assert result["median_route_ms"] == 2.0
    assert result["id"] == "b04"


def test_run_uses_independent_passes_for_stateful_prompts(monkeypatch, tmp_path) -> None:
    """run(runs=3) gives each pass a fresh assistant, so the stateful
    habit prompt passes 3/3 (one fresh add per pass) while the
    stateless sum still passes 3/3. A fresh assistant per pass is
    asserted, not just the outcome."""
    assistants: list = []

    def fake_make_assistant(no_llm):
        stub = StatefulStubAssistant({"calculate 45 * 12": "The answer is 540."})
        assistants.append(stub)
        return stub, (tempfile.mkdtemp(dir=str(tmp_path)),)

    monkeypatch.setattr(run_benchmark, "make_assistant", fake_make_assistant)
    report = run([HABIT_PROMPT, SUM_PROMPT], runs=3, no_llm=True)
    assert len(assistants) == 3
    by_id = {r["id"]: r for r in report["results"]}
    assert by_id["rw02"]["passed"] is True
    assert by_id["rw02"]["pass_fraction"] == "3/3"
    assert by_id["b04"]["passed"] is True
    assert by_id["b04"]["pass_fraction"] == "3/3"
    assert report["runs_per_prompt"] == 3


def test_run_single_pass_uses_one_assistant(monkeypatch, tmp_path) -> None:
    """runs=1 is unchanged: exactly one assistant, one attempt."""
    assistants: list = []

    def fake_make_assistant(no_llm):
        stub = StatefulStubAssistant({"calculate 45 * 12": "The answer is 540."})
        assistants.append(stub)
        return stub, (tempfile.mkdtemp(dir=str(tmp_path)),)

    monkeypatch.setattr(run_benchmark, "make_assistant", fake_make_assistant)
    report = run([HABIT_PROMPT, SUM_PROMPT], runs=1, no_llm=True)
    assert len(assistants) == 1
    by_id = {r["id"]: r for r in report["results"]}
    assert by_id["rw02"]["pass_fraction"] == "1/1"
    assert by_id["b04"]["pass_fraction"] == "1/1"
