"""Gibberish guard before the on-device LLM (PETER 5.0, Phase 3, task 3.3).

b30 "zzqx unknown gibberish" was answered confidently by the small
model with capitals echoed from preceding prompts. The guard stops
input with no recognisable intent BEFORE the model is asked, and
replies with a clarification instead.
"""

from peter.grounding import GIBBERISH_CLARIFICATION, is_gibberish_query
from peter.llm import LocalLLM


class _FakeLlama:
    """Records prompts; returns a canned answer (never the real model)."""

    def __init__(self, *args, **kwargs):
        self.calls: list[str] = []

    def __call__(self, prompt, **kwargs):
        self.calls.append(prompt)
        if kwargs.get("stream"):
            return [{"choices": [{"text": "Fake on-device answer."}]}]
        return {"choices": [{"text": "Fake on-device answer."}]}


def _llm_with_fake():
    llm = LocalLLM(model_path="fake.gguf", llama_cls=_FakeLlama)
    assert llm.load()
    return llm


def test_is_gibberish_query_b30() -> None:
    assert is_gibberish_query("zzqx unknown gibberish")


def test_is_gibberish_query_other_nonsense() -> None:
    assert is_gibberish_query("asdfgh")
    assert is_gibberish_query("zzqx?")
    assert is_gibberish_query("blorp fizzle wobble zzqx")


def test_is_gibberish_query_real_questions_pass() -> None:
    for query in (
        "what is the capital of france",
        "tell me about black holes",
        "why is the sky blue",
        "how do i make tea",
        "who wrote hamlet",
        "is 17 a prime number",
        "tell me the time",
        "black holes",
        "the time?",
    ):
        assert not is_gibberish_query(query), query


def test_is_gibberish_query_edge_cases() -> None:
    assert not is_gibberish_query("")
    assert not is_gibberish_query("12345")
    assert not is_gibberish_query("rhythm")  # "y" stands in for a vowel
    assert not is_gibberish_query("hello zzqx")  # intent word present
    assert not is_gibberish_query("wht is the time")  # question word present


def test_clarification_contains_fallback_marker() -> None:
    # The benchmark's fallback mode needs one of these markers.
    low = GIBBERISH_CLARIFICATION.lower()
    assert "don't recognize" in low or "rephrase" in low


def test_llm_ask_returns_clarification_without_calling_model() -> None:
    llm = _llm_with_fake()
    fake = llm._llm
    assert llm.ask("zzqx unknown gibberish") == GIBBERISH_CLARIFICATION
    assert fake.calls == []


def test_llm_ask_stream_yields_clarification_without_calling_model() -> None:
    llm = _llm_with_fake()
    fake = llm._llm
    assert list(llm.ask_stream("zzqx unknown gibberish")) == [
        GIBBERISH_CLARIFICATION
    ]
    assert fake.calls == []


def test_llm_stream_sentences_clarifies_gibberish() -> None:
    llm = _llm_with_fake()
    assert list(llm.stream_sentences("zzqx unknown gibberish")) == [
        GIBBERISH_CLARIFICATION
    ]


def test_llm_still_answers_real_questions() -> None:
    llm = _llm_with_fake()
    fake = llm._llm
    assert llm.ask("What is the capital of France?") == "Fake on-device answer."
    assert len(fake.calls) == 1
    assert list(llm.ask_stream("What is the capital of France?")) == [
        "Fake on-device answer."
    ]
