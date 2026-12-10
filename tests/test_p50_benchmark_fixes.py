"""End-to-end regression: the 36 in-scope benchmark failures (PETER 5.0,
Phase 3, task 3.3) must now pass through Assistant.handle.

Each prompt is run once (no LLM) and scored with the benchmark's own
score_reply against the live prompt set. b30 (gibberish) is covered at
the LocalLLM level in tests/test_p50_gibberish_guard.py plus an
assistant-level fake-LLM test below; ms37-ms40 are multi-step and
belong to the AgentLoop worker, so they are not asserted here.
"""

import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals" / "benchmarks"))

from run_benchmark import load_prompts, make_assistant, score_reply  # noqa: E402

from peter.llm import LocalLLM  # noqa: E402

PROMPTS_PATH = Path(__file__).resolve().parents[1] / "evals" / "benchmarks" / "prompts.json"

# The 36 failures from the 1 Dec 2026 baseline that this task owns.
IN_SCOPE = [
    "ns26", "ns27", "ns28", "ns29",
    "mp01", "mp06", "mp07", "mp08", "mp09", "mp14", "mp15", "mp18",
    "mp20", "mp21", "mp22", "mp23", "mp24", "mp25", "mp26", "mp27",
    "mp30", "mp31", "mp32", "mp35", "mp36", "mp37", "mp38", "mp39",
    "mp40", "mp42", "mp43", "mp44",
    "hs42", "hs43", "hs44", "hs45",
]

# Follow-up bugs from the benchmark-expansion worker (2 Dec 2026):
# expense categories mangled by the fuzzy normaliser ("chai" -> "6")
# and "quit" in ordinary content raising StopAssistant.
FOLLOW_UP = [
    "bh53", "mt24", "fc14", "fc16", "ns79", "ns80",  # chai expenses
    "ad12", "ad30",  # "quit" in content must not stop the assistant
]

# Expansion-set prompts fixed by the same work (chunk 6 findings,
# 2 Dec 2026): month-name typos and two-letter phrase completion
# (mispronunciation), the "do"->"2" gate, trailing "batao", "hota"
# and "ko" (code-mixed), and the "chae"->"chhe" number-word trap.
EXPANSION_FIXED = [
    "mp52", "mp53",  # "even or od 7/11"
    "mp54", "mp57", "mp58",  # month typos: Febuary / Janury / Mach
    "mp70",  # "palindrom madam" ("madam" -> "madad")
    "mp77",  # "kharcha 100 chae" ("chae" -> "chhe" -> 6)
    "cm01", "cm06",  # code-mixed arithmetic ("hota", trailing batao)
    "cm13", "cm14", "cm15", "cm16", "cm18",  # "ko ... me" converts
    "cm45",  # "what can you do batao" ("do" -> "2")
]


@pytest.fixture(scope="module")
def assistant():
    from run_benchmark import _BENCH_ENV_VARS

    saved_env = {key: os.environ.get(key) for key in _BENCH_ENV_VARS}
    a, temp_dirs = make_assistant(no_llm=True)
    yield a
    for d in temp_dirs:
        shutil.rmtree(d, ignore_errors=True)
    for key, value in saved_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def _prompts_by_id():
    return {p["id"]: p for p in load_prompts(PROMPTS_PATH)}


def test_all_in_scope_prompts_now_pass(assistant) -> None:
    by_id = _prompts_by_id()
    failures = []
    for pid in IN_SCOPE:
        prompt = by_id[pid]
        said: list[str] = []
        assistant.say = said.append
        assistant.handle(prompt["prompt"])
        # Mirror the runner: the reply is the joined spoken lines.
        passed, detail = score_reply(prompt, "\n".join(said))
        if not passed:
            failures.append((pid, prompt["prompt"], detail, said))
    assert not failures, failures


def test_follow_up_prompts_now_pass(assistant) -> None:
    by_id = _prompts_by_id()
    failures = []
    for pid in FOLLOW_UP:
        prompt = by_id[pid]
        said: list[str] = []
        assistant.say = said.append
        assistant.handle(prompt["prompt"])
        passed, detail = score_reply(prompt, "\n".join(said))
        if not passed:
            failures.append((pid, prompt["prompt"], detail, said))
    assert not failures, failures


def test_expansion_fixed_prompts_now_pass(assistant) -> None:
    by_id = _prompts_by_id()
    failures = []
    for pid in EXPANSION_FIXED:
        prompt = by_id[pid]
        said: list[str] = []
        assistant.say = said.append
        assistant.handle(prompt["prompt"])
        passed, detail = score_reply(prompt, "\n".join(said))
        if not passed:
            failures.append((pid, prompt["prompt"], detail, said))
    assert not failures, failures


def test_misspelled_timer_executes(assistant) -> None:
    # A high-confidence fuzzy match EXECUTES: "set a timr" asks for
    # the duration instead of suggesting.
    said: list[str] = []
    assistant.say = said.append
    assistant.handle("set a timr")
    assert said and "for how long" in said[0].lower()


class _FakeLlama:
    """Canned on-device answer, so the gibberish guard is the only
    thing that can refuse b30."""

    def __init__(self, *args, **kwargs):
        pass

    def __call__(self, prompt, **kwargs):
        if kwargs.get("stream"):
            return [{"choices": [{"text": "The capital of France is Paris."}]}]
        return {"choices": [{"text": "The capital of France is Paris."}]}


def test_gibberish_prompt_clarifies_instead_of_hallucinating(
    assistant,
) -> None:
    # b30 through the assistant with a real LocalLLM (fake backend):
    # the guard must answer with a clarification, never the echoed
    # hallucination the model would produce.
    by_id = _prompts_by_id()
    prompt = by_id["b30"]
    assistant._llm = LocalLLM(model_path="fake.gguf", llama_cls=_FakeLlama)
    assistant.llm_enabled = True
    said: list[str] = []
    assistant.say = said.append
    try:
        assistant.handle(prompt["prompt"])
    finally:
        assistant._llm = None
        assistant.llm_enabled = False
    assert said, "no reply to b30"
    passed, detail = score_reply(prompt, "\n".join(said))
    assert passed, (detail, said)
