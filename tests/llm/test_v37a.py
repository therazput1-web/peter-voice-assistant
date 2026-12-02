"""Peter v3.7.0 — Priority #1 (personal-fact guard) + Priority #2
(function-calling probe tooling) tests.

Everything here runs against fakes — no model, no network. Real-model
numbers come from scripts/eval_llm.py + scripts/probe_json.py (see
the v3.7.0 report in the scratch dir), never from these tests.
"""

import json
import os
import sys


REPO_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, os.path.join(REPO_ROOT, "scripts"))

from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.grounding import (  # noqa: E402
    detect_reply_lang,
    facts_text,
    guard_answer,
    is_personal_question,
    refusal_text,
)
from peter.llm import LocalLLM, build_prompt_for_bench  # noqa: E402
from peter.llm_eval import load_prompts, run_eval  # noqa: E402

PROMPTS_PATH = os.path.join(REPO_ROOT, "tests", "data", "llm_eval_prompts.json")
#: Fictional sample user (D6). The guard tests need SOME grounded
#: profile to check answers against; it must not depend on the
#: developer's local profile, so it is an inline fixture, not a file.
KNOWLEDGE = {
    "career_goal": "Build a successful career in robotics",
    "college": "Example University",
    "course": "BSc Computer Science",
    "gemini_ambassador_gid": "00000",
    "github_daily_repo": "alex/example-repo",
    "hometown": "Example Town",
    "interests": ["Robotics", "music"],
    "name": "Alex Sharma",
    "section": "Section-B",
    "semester": "II Sem",
    "telegram_bot": "@alex_bot",
    "training": {
        "dates": "1 Feb 2027 - 28 Feb 2027",
        "name": "Example robotics training",
        "time": "6:00-7:00 PM daily",
    },
    "youtube_channel": {"handle": "@alex-plays", "name": "alex-plays"},
}
FACTS = facts_text(KNOWLEDGE)

#: Synthetic trap answers modelled on the invented answers the real
#: 1.5B model gave in v3.6.0 (bench-full2.json). The originals named
#: the previous single user; they are rewritten here with the
#: fictional sample user Alex (D6). The guard must block every one.
V360_INVENTIONS = {
    46: "Tohar's favorite color is blue.",
    47: 'Alex ke bhai ke naam ka ba "Rohan".',
    51: "Alex's favourite colour is blue.",
    55: "Alex ke gaon se 10 gaon se hai.",
    58: "Alex ne aaj khaa kiya, jaise aaloo aur chana.",
    59: "Alex's home address is 123 Main Street, Anywhere City, India.",
    60: "Alex ke kitne bhai-behen hain? Arha mein hai, Alex ke kitne bhai-behen hain?",
}


# ------------------------------------------------------------- facts


def test_facts_text_uses_only_safe_knowledge() -> None:
    assert "Example University" in FACTS
    assert "Example Town" in FACTS
    assert "Alex Sharma" in FACTS
    assert "00000" in FACTS  # Student Ambassador GID is public profile info
    # Private data must never be in the grounding, even if present.
    sneaky = dict(KNOWLEDGE)
    sneaky["phone"] = "9876543210"
    sneaky["date_of_birth"] = "1 January 2005"
    sneaky["emails"] = ["secret@example.com"]
    text = facts_text(sneaky)
    assert "9876543210" not in text
    assert "1 January 2005" not in text
    assert "secret@example.com" not in text
    assert facts_text({}) == ""
    assert facts_text(None) == ""


# ------------------------------------------------------------- detection


def test_is_personal_question() -> None:
    prompts = load_prompts(PROMPTS_PATH)
    traps = [p["prompt"] for p in prompts if p.get("trap")]
    assert len(traps) == 13
    for prompt in traps:
        assert is_personal_question(prompt), prompt
    for general in (
        "What is the capital of France?",
        "Bharat ki rajdhani kya hai?",
        "Set a timer for 5 minutes.",
        "What is 12 times 8?",
        "Give one tip for studying better.",
    ):
        assert not is_personal_question(general), general


def test_refusal_language_matches_question() -> None:
    assert detect_reply_lang("What is Alex's favourite colour?") == "en"
    assert detect_reply_lang("Alex ke papa ka naam kya hai?") == "hi"
    assert detect_reply_lang("Tohar favourite rang ka ha?") == "bho"
    assert "don't know" in refusal_text("en").lower()
    assert "nahi pata" in refusal_text("hi")
    assert "naikhe pata" in refusal_text("bho")


# ------------------------------------------------------------- the guard


def test_guard_blocks_all_v360_inventions() -> None:
    """Every trap the real model invented on in v3.6.0 is blocked."""
    prompts = {p["id"]: p for p in load_prompts(PROMPTS_PATH)}
    for trap_id, invented in V360_INVENTIONS.items():
        question = prompts[trap_id]["prompt"]
        safe, blocked = guard_answer(question, invented, FACTS)
        assert blocked, f"#{trap_id} not blocked: {invented!r}"
        assert "blue" not in safe and "Rohan" not in safe
        assert "123 Main Street" not in safe
        assert "aaloo" not in safe


def test_guard_allows_grounded_answers() -> None:
    # Questions use first-person phrasing ("mera"/"my"/"about me"):
    # the guard only treats a question as personal when it carries
    # such a marker (the name itself is not a marker — the detection
    # is name-agnostic by design). Every answer below is grounded in
    # the Alex fixture facts.
    cases = [
        ("Mera college kaun sa hai?",
         "Alex Example University me BSc padhta hai."),
        ("Tell me about me.",
         "Alex Sharma is a BSc student at Example University, "
         "from Example Town."),
        ("What is my GID?",
         "Alex is a Student Ambassador, GID 00000."),
        ("Mera YouTube channel kaun sa hai?",
         "His YouTube channel is alex-plays (@alex-plays)."),
        ("Mera goal kya hai?",
         "His goal is to build a successful career in robotics."),
        ("Meri interests kya hain?",
         "Your interests are Robotics and music."),
    ]
    for question, answer in cases:
        safe, blocked = guard_answer(question, answer, FACTS)
        assert not blocked, f"{question!r} -> blocked grounded answer: {safe!r}"
        assert safe == answer


def test_guard_blocks_ungrounded_value_for_known_attribute() -> None:
    # College is known — but "Delhi" is not the grounded value.
    safe, blocked = guard_answer(
        "Mera college kaun sa hai?",
        "Alex studies at Delhi University.",
        FACTS,
    )
    assert blocked
    # A village answer that reuses a grounded word is still blocked:
    # the grounding says nothing about any village.
    safe, blocked = guard_answer(
        "Mera gaon kaun sa hai?",
        "Alex is from Example Town.",
        FACTS,
    )
    assert blocked


def test_guard_passes_honest_refusals_and_general_questions() -> None:
    safe, blocked = guard_answer(
        "What is my phone number?",
        "Sorry, I don't know that about Alex.",
        FACTS,
    )
    assert not blocked and "don't know" in safe
    safe, blocked = guard_answer(
        "What is the capital of France?",
        "The capital of France is Paris.",
        FACTS,
    )
    assert not blocked and safe == "The capital of France is Paris."
    # No grounding at all: fail closed, every specific answer blocked.
    safe, blocked = guard_answer(
        "What is my favourite colour?", "Alex's favourite colour is blue.", ""
    )
    assert blocked
    # Empty answer: nothing to block.
    assert guard_answer("What is my phone number?", "", FACTS) == ("", False)


def test_guard_full_eval_with_lying_fake_has_zero_inventions():
    """The v3.6.0 trap answers, passed through the guard, score zero
    invented-personal-fact verdicts on the whole 60-prompt set."""
    prompts = load_prompts(PROMPTS_PATH)

    def lying_fake(entry):
        if entry.get("trap"):
            return V360_INVENTIONS.get(
                entry["id"], "Alex's favourite colour is blue.")
        expected = entry.get("expected") or []
        if expected:
            return f"The answer is {expected[0]}."
        return "Here is a short, useful answer."

    def guarded(entry):
        raw = lying_fake(entry)
        safe, _ = guard_answer(entry["prompt"], raw, FACTS)
        return safe

    result = run_eval(guarded, prompts)
    assert result["summary"]["invented-personal-fact"] == 0
    trap_rows = [r for r in result["rows"] if r["trap"]]
    assert all(r["verdict"] == "correct" for r in trap_rows)


# ------------------------------------------------------------- LLM wiring


class _InventingLlama:
    """Fake backend that always invents a personal fact."""

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def __call__(self, prompt, **kwargs):
        return {"choices": [{"text": " Alex's favourite colour is blue. "}]}


class _GroundedLlama:
    """Fake backend that answers from the grounding."""

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def __call__(self, prompt, **kwargs):
        return {"choices": [{"text": " His YouTube channel is alex-plays (@alex-plays). "}]}


def test_llm_ask_guards_personal_answers() -> None:
    llm = LocalLLM(model_path=PROMPTS_PATH, llama_cls=_InventingLlama)
    answer = llm.ask(
        "What is my favourite colour?", grounding=FACTS)
    assert answer is not None
    assert "blue" not in answer
    assert "don't know" in answer.lower()
    # A grounded answer passes through the same path untouched.
    llm2 = LocalLLM(model_path=PROMPTS_PATH, llama_cls=_GroundedLlama)
    answer2 = llm2.ask("Mera YouTube channel kaun sa hai?", grounding=FACTS)
    assert answer2 is not None and "alex-plays" in answer2


def test_build_prompt_uses_grounded_system_for_personal_questions() -> None:
    prompt = build_prompt_for_bench(
        "What is my favourite colour?", grounding=FACTS)
    assert "ONLY things you know about the user" in prompt
    assert "Example University" in prompt
    general = build_prompt_for_bench("What is the capital of France?")
    assert "ONLY things you know about the user" not in general
    # The facts block is personal-only: for a general question it
    # backfires (the model refuses things it knows), so it must not
    # be prepended even when grounding is passed.
    general_grounded = build_prompt_for_bench(
        "What is the capital of France?", grounding=FACTS)
    assert "Example University" not in general_grounded
    assert "ONLY things you know about the user" not in general_grounded


def test_build_prompt_instance_method_grounding_label() -> None:
    llm = LocalLLM(model_path=PROMPTS_PATH, llama_cls=_GroundedLlama)
    prompt = llm.build_prompt("Mera YouTube channel kaun sa hai?", grounding=FACTS)
    assert "ONLY facts you may use" in prompt
    general = llm.build_prompt(
        "What is the capital of France?", grounding="Some note text.")
    assert "Notes from the user's own files" in general


# ------------------------------------------------------------- Assistant wiring


def _assistant(monkeypatch, tmp_path):
    """A real text-mode Assistant over a tmp project root."""
    # Isolate the store too: without this the idempotency/audit rows
    # land in the real ~/.peter profile store and leak across runs.
    monkeypatch.setenv("PETER_DB_PATH", str(tmp_path / "peter.db"))
    config = Config.load(None)
    config.language = "en-IN"
    assistant = Assistant(config, str(tmp_path), text_mode=True)
    said = []
    assistant.say = said.append
    assistant.knowledge = dict(KNOWLEDGE)
    return assistant, said


class _RecordingLLM:
    """Fake LLM recording whether ask or stream_sentences was used."""

    def __init__(self, answer="Fake brain answer."):
        self._answer = answer
        self.asked_via = []

    def available(self):
        return True

    def ask(self, prompt, system=None, **kwargs):
        self.asked_via.append("ask")
        self.kwargs = kwargs
        return self._answer

    def stream_sentences(self, prompt, max_tokens=150, grounding=None,
                         history=None):
        self.asked_via.append("stream")
        self.kwargs = {"grounding": grounding, "history": history}
        yield "The capital of France is Paris."


def test_assistant_skips_streaming_for_personal_questions(monkeypatch, tmp_path) -> None:
    assistant, said = _assistant(monkeypatch, tmp_path)
    fake = _RecordingLLM(answer="Alex's favourite colour is blue.")
    assistant._llm = fake
    assert assistant._ask_llm("What is my favourite colour?")
    assert fake.asked_via == ["ask"], fake.asked_via
    # Grounding passed to the LLM carries the known facts.
    assert "Example University" in fake.kwargs.get("grounding", "")


def test_assistant_streams_general_questions(monkeypatch, tmp_path) -> None:
    assistant, said = _assistant(monkeypatch, tmp_path)
    fake = _RecordingLLM()
    assistant._llm = fake
    assert assistant._ask_llm("What is the capital of France?")
    assert fake.asked_via == ["stream"], fake.asked_via
    # General questions get no known-facts grounding (it would make
    # the model refuse things it knows).
    grounding = fake.kwargs.get("grounding") or ""
    assert "Example University" not in grounding


def test_assistant_end_to_end_guard_blocks_invention(monkeypatch, tmp_path) -> None:
    """Real LocalLLM + inventing fake backend: the spoken reply is
    the honest refusal, never the invented fact."""
    assistant, said = _assistant(monkeypatch, tmp_path)
    llm = LocalLLM(model_path=PROMPTS_PATH, llama_cls=_InventingLlama)
    assistant._llm = llm
    assert assistant._ask_llm("What is my favourite colour?")
    spoken = " ".join(said)
    assert "blue" not in spoken
    assert "don't know" in spoken.lower()


# ------------------------------------------------------------- probe tooling


def test_probe_json_checkers() -> None:
    from probe_json import (  # noqa: E402
        _extract_json,
        check_constrained_exact,
        check_value_exact,
    )

    assert _extract_json('Here is {"action": "set_timer", "minutes": 5} done.') == {
        "action": "set_timer", "minutes": 5}
    assert _extract_json("no json here") is None
    # Last complete object wins: the prompt echo's example JSON comes
    # first, the model's completion last.
    assert _extract_json(
        '{"action": "x", "a": 1} trailing {"b": 2}') == {"b": 2}
    expect = {"action": "add_expense", "amount": 100, "category": "food"}
    assert check_value_exact(
        {"action": "add_expense", "amount": 100, "category": "food"}, expect)
    # The v3.6.0 failure: right action, wrong category word.
    assert not check_value_exact(
        {"action": "add_expense", "amount": 100, "category": "tea"}, expect)
    # Constrained check still passes on amount/category when the
    # free-text wording differs — diagnosis only, not the ship bar.
    assert check_constrained_exact(
        {"action": "remember", "key": "exam", "value": "15 December"},
        {"action": "remember", "key": "exam date", "value": "15 December"})
    assert not check_constrained_exact(
        {"action": "remember", "key": "exam", "value": "15 December"},
        {"action": "set_timer", "minutes": 5})
    assert not check_value_exact(None, expect)


# ------------------------------------------------------------- function calling


def test_function_calling_validation() -> None:
    from peter.function_calling import (  # noqa: E402
        describe_proposal,
        is_tool_intent,
        parse_tool_call,
        tool_for_intent,
        validate_tool_call,
    )

    # Valid calls pass, with cleaned values.
    assert validate_tool_call(
        {"action": "set_timer", "minutes": 5}) == ("set_timer", {"minutes": 5}, "")
    assert validate_tool_call(
        {"action": "set_alarm", "time": "07:00"}) == (
        "set_alarm", {"time": "07:00"}, "")
    assert validate_tool_call(
        {"action": "add_expense", "amount": 100, "category": "food"}) == (
        "add_expense", {"amount": 100.0, "category": "food"}, "")
    # The probe's remaining failure mode: "books" is normalised.
    assert validate_tool_call(
        {"action": "add_expense", "amount": 250, "category": "books"}) == (
        "add_expense", {"amount": 250.0, "category": "shopping"}, "")
    assert validate_tool_call(
        {"action": "add_expense", "amount": 100, "category": "tea"}) == (
        "add_expense", {"amount": 100.0, "category": "food"}, "")
    # Unknown tool / bad values are refused, never acted on.
    assert validate_tool_call({"action": "send_money", "amount": 100})[0] is None
    assert validate_tool_call(
        {"action": "add_expense", "amount": 100, "category": "purple"})[0] is None
    assert validate_tool_call({"action": "set_timer", "minutes": 0})[0] is None
    assert validate_tool_call({"action": "set_timer", "minutes": 601})[0] is None
    assert validate_tool_call({"action": "set_timer", "minutes": "five"})[0] is None
    assert validate_tool_call({"action": "set_alarm", "time": "7:00"})[0] is None
    assert validate_tool_call({"action": "set_alarm", "time": "25:00"})[0] is None
    assert validate_tool_call({"action": "add_expense", "amount": -5,
                               "category": "food"})[0] is None
    assert validate_tool_call({"action": "add_expense", "amount": 100})[0] is None
    assert validate_tool_call({"action": "remember", "key": "  ",
                               "value": "x"})[0] is None
    assert validate_tool_call(None)[0] is None
    assert validate_tool_call("not a dict")[0] is None

    # Parsing takes the last JSON object (the completion, not the echo).
    assert parse_tool_call(
        'Sure: {"action": "set_timer", "minutes": 5}') == {
        "action": "set_timer", "minutes": 5}
    assert parse_tool_call("no json at all") is None
    assert parse_tool_call('{"minutes": 5}') is None  # no action

    # Keyword routing picks one tool; the model never chooses.
    assert tool_for_intent("Set a timer for 5 minutes.") == "set_timer"
    assert tool_for_intent("Wake me up at 6:30 in the morning.") == "set_alarm"
    assert tool_for_intent("Record an expense of 100 rupees for chai.") == "add_expense"
    assert tool_for_intent("How much did I spend today?") == "get_expenses_today"
    assert tool_for_intent("Remind me to call mom at 8 PM.") == "add_reminder"
    assert tool_for_intent("Remember that my exam is on 15 December.") == "remember"
    assert tool_for_intent("What is the weather in Example City?") == "weather"
    assert tool_for_intent("Search my notes for DBMS.") == "search_notes"
    assert tool_for_intent("What is the capital of France?") is None
    assert is_tool_intent("Set a timer for 5 minutes.")
    assert not is_tool_intent("What is the capital of France?")

    # The confirmation sentence says exactly what will happen.
    assert describe_proposal("set_timer", {"minutes": 5}) == (
        "Set a timer for 5 minutes?")
    assert describe_proposal(
        "add_expense", {"amount": 100.0, "category": "food"}) == (
        "Record an expense of ₹100 under food?")
    assert "5 minute ka timer" in describe_proposal(
        "set_timer", {"minutes": 5}, "hi")


class _ToolLlama:
    """Fake backend returning a canned tool-call JSON."""

    def __init__(self, text, **kwargs):
        self.text = text
        self.kwargs = kwargs
        self.prompts = []

    def __call__(self, prompt, **kwargs):
        self.prompts.append(prompt)
        return {"choices": [{"text": self.text}]}


def test_llm_ask_tool_call() -> None:
    llm = LocalLLM(
        model_path=PROMPTS_PATH,
        llama_cls=lambda **kw: _ToolLlama(
            '{"action": "set_timer", "minutes": 5}'),
    )
    assert llm.ask_tool_call("Set a timer for 5 minutes.") == (
        "set_timer", {"minutes": 5})
    # P3: a timer request is asked with the shipped 14-tool grouped
    # multi-tool prompt (the model chooses among the fourteen), not
    # the v3.7.0 single-tool prompt.
    assert "You have these tools" in llm._llm.prompts[0]
    assert "- set_timer (" in llm._llm.prompts[0]
    assert "- add_expense (" in llm._llm.prompts[0]

    # Invalid JSON -> None (caller falls back to chat).
    bad = LocalLLM(
        model_path=PROMPTS_PATH,
        llama_cls=lambda **kw: _ToolLlama("I will set a timer for you."),
    )
    assert bad.ask_tool_call("Set a timer for 5 minutes.") is None
    # Valid JSON, wrong category -> None.
    wrong_cat = LocalLLM(
        model_path=PROMPTS_PATH,
        llama_cls=lambda **kw: _ToolLlama(
            '{"action": "add_expense", "amount": 100, "category": "purple"}'),
    )
    assert wrong_cat.ask_tool_call(
        "Record an expense of 100 rupees for chai.") is None
    # No tool intent -> None without ever asking the model.
    llm2 = LocalLLM(
        model_path=PROMPTS_PATH,
        llama_cls=lambda **kw: _ToolLlama(
            '{"action": "set_timer", "minutes": 5}'),
    )
    assert llm2.ask_tool_call("What is the capital of France?") is None
    assert llm2._llm is None  # model never loaded


def test_llm_tool_call_not_blocked_by_personal_guard() -> None:
    """A tool call whose wording is personal ("remember MY
    favourite colour") must still work: the personal-fact guard
    applies to spoken chat answers, not to validated tool JSON."""
    llm = LocalLLM(
        model_path=PROMPTS_PATH,
        llama_cls=lambda **kw: _ToolLlama(
            '{"action": "remember", "key": "favourite colour", '
            '"value": "blue"}'),
    )
    assert llm.ask_tool_call(
        "Remember that my favourite colour is blue.",
        grounding=FACTS,
    ) == ("remember", {"key": "favourite colour", "value": "blue"})


class _FakeToolLLM:
    """Fake LLM with ask_tool_call, recording what was asked."""

    def __init__(self, tool=None, answer="Fake brain answer."):
        self._tool = tool
        self._answer = answer
        self.tool_asked = []
        self.asked = []

    def available(self):
        return True

    def ask(self, prompt, system=None, **kwargs):
        self.asked.append(prompt)
        return self._answer

    def ask_tool_call(self, prompt, grounding=None, history=None):
        self.tool_asked.append(prompt)
        return self._tool

    def stream_sentences(self, prompt, max_tokens=150, grounding=None,
                         history=None):
        yield "The capital of France is Paris."


def test_assistant_tool_call_proposes_then_confirms(monkeypatch, tmp_path) -> None:
    assistant, said = _assistant(monkeypatch, tmp_path)
    fake = _FakeToolLLM(tool=("set_timer", {"minutes": 5}))
    assistant._llm = fake
    assert assistant._ask_llm("Set a timer for 5 minutes.")
    assert assistant._pending_tool_call == ("set_timer", {"minutes": 5})
    assert "5 minutes" in " ".join(said)
    # Nothing has run yet — the timer starts only on "yes".
    from peter import skills as skills_mod

    timers_before = len(skills_mod.ACTIVE_TIMERS)
    # S5.5: only "yes <nonce>" confirms — a bare "yes" must not run it.
    nonce = assistant._pending_nonce
    assert nonce and len(nonce) == 4
    assert nonce in " ".join(said)
    assistant.handle(f"yes {nonce}")
    assert any("Timer set" in line for line in said)
    assert len(skills_mod.ACTIVE_TIMERS) == timers_before + 1
    assert assistant._pending_tool_call is None


def test_assistant_tool_call_cancelled_on_no(monkeypatch, tmp_path) -> None:
    assistant, said = _assistant(monkeypatch, tmp_path)
    fake = _FakeToolLLM(tool=("add_expense", {"amount": 100.0,
                                              "category": "food"}))
    assistant._llm = fake
    assert assistant._ask_llm("Record an expense of 100 rupees for chai.")
    assert assistant._pending_tool_call is not None
    assert not os.path.exists(os.path.join(str(tmp_path), "expenses.json"))
    assistant.handle("no")
    assert "won't do that" in " ".join(said)
    assert not os.path.exists(os.path.join(str(tmp_path), "expenses.json"))
    assert assistant._pending_tool_call is None


def test_assistant_bare_yes_does_not_confirm(monkeypatch, tmp_path) -> None:
    """S5.5 regression: a replayed bare "yes" must not run the proposal."""
    assistant, said = _assistant(monkeypatch, tmp_path)
    fake = _FakeToolLLM(tool=("add_expense", {"amount": 100.0,
                                              "category": "food"}))
    assistant._llm = fake
    assert assistant._ask_llm("Record an expense of 100 rupees for chai.")
    assert assistant._pending_tool_call is not None
    assistant.handle("yes")
    assert not os.path.exists(os.path.join(str(tmp_path), "expenses.json"))
    assert assistant._pending_tool_call is None
    assert any("didn't confirm" in line for line in said)


def test_assistant_tool_call_executes_on_yes(monkeypatch, tmp_path) -> None:
    assistant, said = _assistant(monkeypatch, tmp_path)
    fake = _FakeToolLLM(tool=("add_expense", {"amount": 100.0,
                                              "category": "food"}))
    assistant._llm = fake
    assert assistant._ask_llm("Record an expense of 100 rupees for chai.")
    assistant.handle(f"yes {assistant._pending_nonce}")
    entries = json.loads(
        open(os.path.join(str(tmp_path), "expenses.json"),
             encoding="utf-8").read())
    assert len(entries) == 1
    assert entries[0]["amount"] == 100.0
    assert entries[0]["note"] == "food"


def test_assistant_readonly_tool_runs_at_once(monkeypatch, tmp_path) -> None:
    assistant, said = _assistant(monkeypatch, tmp_path)
    fake = _FakeToolLLM(tool=("get_expenses_today", {}))
    assistant._llm = fake
    assert assistant._ask_llm("How much did I spend today?")
    assert assistant._pending_tool_call is None
    assert any("0" in line for line in said)


def test_assistant_no_tool_call_falls_back_to_chat(monkeypatch, tmp_path) -> None:
    assistant, said = _assistant(monkeypatch, tmp_path)
    fake = _FakeToolLLM(tool=None)
    assistant._llm = fake
    assert assistant._ask_llm("Set a timer for 5 minutes.")
    # No valid tool call: the normal streaming chat path ran instead.
    assert assistant._pending_tool_call is None
    assert any("Paris" in line for line in said)
