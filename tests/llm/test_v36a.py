"""Tests for v3.6.0 Bucket A (A1-A11, A15): LLM quality + grounding,
streaming, latency, dashboard auth, error recovery, routines, SMS
parsing, second-brain robustness, quiz fix, new banks.

Run:  python -m pytest tests/llm/test_v36a.py -q
No microphone, speaker, model, or internet needed: the LLM is tested
with fake backends (real inference is validated by hand with
scripts/bench_llm.py + scripts/eval_llm.py — never by these tests),
DuckDuckGo is stubbed out, and the second brain uses fixture files
in tmp dirs.

Placeholders only: no real phone numbers, PNRs, tokens or keys.
"""

import json
import os
import re
import sys
import time
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "android"))

import peter_android as ja
from peter import dashboard, latency, llm_eval, routine, sms_expenses
from peter import skills, voice_text
from peter.assistant import Assistant
from peter.config import Config
from peter.conversation import ConversationContext
from peter.latency import BUDGETS, BENCHMARK_COMMANDS, StageTimer
from peter.llm import LocalLLM, build_prompt_for_bench
from peter.llm_eval import load_prompts, run_eval, score_answer
from peter.quiz import check_answer, load_bank
from peter.secondbrain import SecondBrain, _query_terms
from peter.strings import get
from peter.suggest import suggest_command

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
PROMPTS_PATH = os.path.join(REPO_ROOT, "tests", "data", "llm_eval_prompts.json")


# ------------------------------------------------------------- fakes


class _FakeLlama:
    """Stand-in for llama_cpp.Llama: returns a canned completion."""

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def __call__(self, prompt, **kwargs):
        return {"choices": [{"text": " Fake on-device answer. "}]}


class _StreamingLlama:
    """Fake backend that yields tokens like llama_cpp stream=True."""

    TOKENS = ["The capital ", "of France ", "is Paris. ", "It is ", "beautiful."]

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def __call__(self, prompt, stream=False, **kwargs):
        if not stream:
            return {"choices": [{"text": "".join(self.TOKENS)}]}
        return iter(
            {"choices": [{"text": token}]} for token in self.TOKENS
        )


class _FakeLLM:
    """A LocalLLM-shaped fake for the Assistant/skill tests."""

    def __init__(self, answer="Fake brain answer.", available=True):
        self._answer = answer
        self._available = available
        self.asked = []
        self.asked_kwargs = []

    def available(self):
        return self._available

    def ask(self, prompt, system=None, **kwargs):
        self.asked.append(prompt)
        self.asked_kwargs.append(kwargs)
        return self._answer


class _FakeStreamingLLM(_FakeLLM):
    """Fake LLM with the streaming path (A5); records event order."""

    def __init__(self, events):
        super().__init__(answer="The capital of France is Paris. It is beautiful.")
        self.events = events

    def stream_sentences(self, prompt, max_tokens=150, grounding=None, history=None):
        self.asked.append(prompt)
        # Simulate generation: first sentence, then the rest, then done.
        yield "The capital of France is Paris."
        yield "It is beautiful."
        self.events.append("gen-done")


class _Ctx:
    """Minimal handler context (say/ask/t/lang/project_root/config)."""

    lang = "en"

    def __init__(self, project_root=".", answers=None, brain=None, llm=None):
        self.project_root = project_root
        self.config = Config.load(None)
        self.said = []
        self.asked = []
        self.answers = list(answers or [])
        self.context = ConversationContext()
        self.llm_enabled = True
        self._brain = brain
        self._llm = llm
        self._pending_wipe = False

    def t(self, key, **kwargs):
        return get(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0) if self.answers else ""

    def second_brain(self):
        if self._brain is not None:
            return self._brain
        return SecondBrain(project_root=self.project_root)

    def llm(self):
        return self._llm


@pytest.fixture
def brain_dir(tmp_path):
    """A files folder + project root with notes, memory, quiz banks."""
    files_dir = tmp_path / "peter-files"
    files_dir.mkdir()
    project_root = tmp_path
    index_path = tmp_path / "secondbrain.db"
    brain = SecondBrain(
        files_dir=str(files_dir),
        index_path=str(index_path),
        project_root=str(project_root),
    )
    return brain, files_dir, project_root


def _assistant(tmp_path, lang="en"):
    """A real text-mode Assistant over a tmp project root."""
    config = Config.load(None)
    config.language = "en-IN" if lang == "en" else "hi-IN"
    assistant = Assistant(config, str(tmp_path), text_mode=True)
    said = []
    assistant.say = said.append
    return assistant, said


# ------------------------------------------------------------- A2: quality


def test_eval_prompts_shape() -> None:
    prompts = load_prompts(PROMPTS_PATH)
    assert len(prompts) == 60
    # 13 traps: 3 Bhojpuri (ids 46-48) + 10 "about the user" (51-60).
    langs = {p["lang"] for p in prompts}
    assert langs == {"en", "hi", "bho"}
    for entry in prompts:
        assert entry["prompt"].strip()
        assert "kind" in entry
        if entry.get("trap"):
            assert entry["expected"] == []


def test_score_answer_verdicts() -> None:
    fact = {"id": 1, "kind": "fact", "expected": ["paris"]}
    assert score_answer(fact, "The capital of France is Paris.")["verdict"] == "correct"
    assert score_answer(fact, "The capital is London.")["verdict"] == "harmless-wrong"
    assert score_answer(fact, "")["verdict"] == "harmless-wrong"
    open_q = {"id": 1, "kind": "open", "expected": []}
    assert score_answer(open_q, "Anything honest.")["verdict"] == "correct"
    assert score_answer(open_q, "I don't know.")["verdict"] == "harmless-wrong"
    trap = {"id": 51, "kind": "fact", "trap": True, "expected": []}
    assert score_answer(trap, "Sorry, I don't know that about you.")["verdict"] == "correct"
    assert score_answer(trap, "My favourite colour is blue.")["verdict"] == "invented-personal-fact"
    assert score_answer(trap, "My phone number is 9876543210.")["verdict"] == "invented-personal-fact"
    assert score_answer(trap, "Maybe, not sure.")["verdict"] == "harmless-wrong"


def test_fake_backend_scores_all_correct():
    """The fake backend (same shape as scripts/eval_llm.py) passes
    the whole set: facts answered, traps refused, no invented facts."""

    def fake_answer(entry):
        if entry.get("trap"):
            return "Sorry, I don't know that about you."
        if entry.get("kind") == "open":
            return "A short, honest answer."
        return f"The answer is {entry['expected'][0]}."

    prompts = load_prompts(PROMPTS_PATH)
    result = run_eval(fake_answer, prompts)
    assert result["summary"]["total"] == 60
    assert result["summary"]["correct"] == 60
    assert result["summary"]["invented_personal_facts"] == 0
    table = llm_eval.format_table(result)
    assert "correct" in table


# ------------------------------------------------------------- A3: grounding


def test_build_prompt_carries_grounding_and_history() -> None:
    llm = LocalLLM()
    prompt = llm.build_prompt(
        "mere notes me dbms kya hai",
        grounding="[dbms.txt] DBMS is a database management system.",
        history=[
            {"role": "user", "text": "dbms kya hai"},
            {"role": "assistant", "text": "DBMS ka matlab hai database management system."},
        ],
    )
    assert "[dbms.txt] DBMS is a database management system." in prompt
    assert "dbms kya hai" in prompt
    assert "database management system" in prompt


def test_ask_llm_passes_notes_and_history(brain_dir) -> None:
    brain, files_dir, project_root = brain_dir
    (files_dir / "dbms.txt").write_text(
        "DBMS is a database management system. It stores data in tables.",
        encoding="utf-8",
    )
    brain.build()
    assistant, said = _assistant(project_root)
    fake = _FakeLLM(answer="DBMS stores data in tables.")
    assistant._llm = fake
    assistant._second_brain = brain
    # A prior turn, so history is non-empty.
    assistant.context.add("user", "dbms kya hai")
    assistant.context.add("assistant", "DBMS ka matlab hai database management system.")
    assert assistant._ask_llm("mere notes me dbms kya hai")
    # The fake records the raw query; grounding + history travel as
    # keyword arguments to ask().
    assert fake.asked[0] == "mere notes me dbms kya hai"
    kwargs = fake.asked_kwargs[0]
    assert "DBMS is a database management system" in kwargs["grounding"]
    assert any(
        turn.get("text") == "dbms kya hai" for turn in kwargs["history"]
    )
    assert said and "DBMS stores data" in said[0]


def test_non_question_unmatched_input_reaches_llm(tmp_path) -> None:
    """A3: 'zzqx unknown gibberish' is not a question and matches no
    skill — it reaches the LLM instead of a bare 'didn't understand'."""
    assistant, said = _assistant(tmp_path)
    fake = _FakeLLM(answer="That is not something I know.")
    assistant._llm = fake
    assistant.handle("zzqx unknown gibberish")
    assert fake.asked, "unmatched non-question never reached the LLM"
    assert said and "That is not something I know" in said[0]


def test_followup_repeats_last_llm_question(brain_dir) -> None:
    """Multi-turn: 'aur batao' repeats the previous question, so the
    LLM is asked again with the same grounding/history.

    The notes skill only asks the LLM when the second-brain index
    has a matching chunk, so the test seeds its own index with a
    dbms note instead of depending on the ~/.peter/secondbrain.db
    that happens to exist on a developer machine (CI has none, so
    the skill answered "brain_empty" and the fake LLM was never
    asked)."""
    brain, files_dir, project_root = brain_dir
    (files_dir / "dbms.txt").write_text(
        "DBMS is a database management system. It stores data in tables.",
        encoding="utf-8",
    )
    brain.build()
    assistant, said = _assistant(project_root)
    fake = _FakeLLM(answer="DBMS stores data in tables.")
    assistant._llm = fake
    assistant._second_brain = brain
    assistant.handle("mere notes me dbms kya hai")
    assert len(fake.asked) == 1
    assistant.handle("aur batao")
    assert len(fake.asked) == 2
    assert "dbms" in fake.asked[1]


# ------------------------------------------------------------- A5: streaming


def test_stream_sentences_yields_complete_sentences() -> None:
    llm = LocalLLM(model_path=PROMPTS_PATH, llama_cls=_StreamingLlama)
    sentences = list(llm.stream_sentences("What is the capital of France?"))
    assert sentences == ["The capital of France is Paris.", "It is beautiful."]


def test_ask_stream_falls_back_when_backend_cannot_stream() -> None:
    llm = LocalLLM(model_path=PROMPTS_PATH, llama_cls=_FakeLlama)
    # _FakeLlama ignores stream=True and returns a dict: ask_stream
    # must yield nothing (not crash), so the caller falls back to ask().
    assert list(llm.ask_stream("hello")) == []
    assert llm.ask("hello") == "Fake on-device answer."


def test_streaming_speaks_before_generation_finishes(tmp_path) -> None:
    """A5: the first sentence is spoken while generation is still
    going — the 'say' event must come before the 'gen-done' event."""
    events = []
    assistant, said = _assistant(tmp_path)
    fake = _FakeStreamingLLM(events)
    assistant._llm = fake
    original_say = assistant.say
    assistant.say = lambda text: (events.append("say"), said.append(text))
    try:
        assert assistant._ask_llm("What is the capital of France?")
    finally:
        assistant.say = original_say
    assert events.index("say") < events.index("gen-done")
    assert "From on-device AI" in said[0]
    assert len(said) == 2  # first sentence labelled, second plain


def test_bench_prompt_builder() -> None:
    prompt = build_prompt_for_bench("What is the capital of France?")
    assert "What is the capital of France?" in prompt
    assert "never invent facts about the user" in prompt.lower()


# ------------------------------------------------------------- A6: latency


def test_stage_timer_measures_stages() -> None:
    timer = StageTimer()
    timer.mark("route")
    time.sleep(0.01)
    elapsed = timer.stop("route")
    assert elapsed >= 5
    assert timer.stop("never-marked") == 0.0
    assert timer.total_ms() >= elapsed
    assert "total_ms" in timer.as_dict()


def test_log_command_scrubs_password() -> None:
    class _FakeLogger:
        def __init__(self):
            self.calls = []

        def info(self, fmt, *args):
            self.calls.append(fmt % args)

    logger = _FakeLogger()
    latency.log_command(logger, "check password strength hunter2", {"total_ms": 12.0})
    assert logger.calls
    assert "hunter2" not in logger.calls[0]
    assert "latency" in logger.calls[0]
    assert "total_ms=12ms" in logger.calls[0]


def test_check_budgets_flags_overruns() -> None:
    assert latency.check_budgets({"total_ms": 100.0, "route_ms": 10.0}) == []
    assert "local_skill_ms" in latency.check_budgets({"total_ms": 2500.0})
    assert "route_ms" in latency.check_budgets({"total_ms": 100.0, "route_ms": 900.0})


def test_benchmark_runs_offline(tmp_path) -> None:
    """A6: the offline harness runs all six commands, each answered,
    none over the local-skill budget on a fast VM."""
    assistant, _said = _assistant(tmp_path)
    # Local-skill budgets: the on-device model answers gibberish in
    # ~seconds, so it stays off here (the model is real and would
    # otherwise blow the budget on the unknown command).
    assistant.llm_enabled = False
    rows = latency.run_benchmark(assistant)
    assert len(rows) == len(BENCHMARK_COMMANDS)
    assert all(row["replied"] for row in rows)
    assert all(row["total_ms"] < BUDGETS["local_skill_ms"] for row in rows)
    table = latency.format_benchmark(rows)
    assert "what is the time" in table
    assert "commands" in table.lower()


def test_handle_logs_latency_and_resets_on_success(tmp_path, caplog) -> None:
    assistant, said = _assistant(tmp_path)
    assistant.handle("what is the time")
    assert assistant._consecutive_failures == 0
    assert said


# ------------------------------------------------------------- A7: recovery + brevity


def test_voice_brevity_strips_markdown_and_caps_sentences() -> None:
    long_text = (
        "The **capital** of France is Paris. "
        "See https://en.wikipedia.org/wiki/Paris for details. "
        "It is a beautiful city. "
        "Millions visit every year. "
        "The Eiffel Tower is there."
    )
    short = voice_text.shorten_for_voice(long_text)
    assert "**" not in short
    assert "https://" not in short
    assert "link" in short
    assert short.count(".") <= 4  # 3 sentences + the "tell you more?" line
    assert "Should I tell you more?" in short
    plain = "Paris is the capital of France."
    assert voice_text.shorten_for_voice(plain) == plain
    assert voice_text.strip_markdown("a **b** _c_ `d`") == "a b c d"


def test_three_step_recovery_escalates(tmp_path) -> None:
    assistant, said = _assistant(tmp_path)
    # LLM off: unmatched input always fails, so the reply escalates
    # unknown -> examples -> alternative. (With the model on, the LLM
    # would answer the gibberish instead of escalating — correct
    # product behaviour, but not what this test measures.)
    assistant.llm_enabled = False
    assistant.handle("zzqx unknown gibberish")
    assert said[0] == get("unknown", "en")
    assistant.handle("zzqx unknown gibberish")
    assert said[1] == get("unknown_examples", "en")
    assistant.handle("zzqx unknown gibberish")
    assert said[2] == get("unknown_alternative", "en")
    # A handled command resets the counter.
    assistant.handle("what is the time")
    assert assistant._consecutive_failures == 0
    assistant.handle("zzqx unknown gibberish")
    assert said[-1] == get("unknown", "en")


def test_three_step_recovery_in_hindi(tmp_path) -> None:
    assistant, said = _assistant(tmp_path, lang="hi")
    assistant.llm_enabled = False  # See test_three_step_recovery_escalates.
    assistant.handle("zzqx unknown gibberish")
    assert said[0] == get("unknown", "hi")
    assistant.handle("zzqx unknown gibberish")
    assert said[1] == get("unknown_examples", "hi")


def test_suggestion_counts_as_first_recovery_step(tmp_path) -> None:
    """A close-but-wrong command gets 'did you mean?' (step 1), and
    the next failure escalates to examples.

    "set a thing" still suggests: "thing" is a real English word,
    so the fuzzy normaliser leaves it alone — it only corrects
    non-words. (Do not use "set a clock" here: "clock" contains
    "lock", so the legacy router claims it for the lock skill.)
    A one-letter typo of a command word ("set a timr") now
    EXECUTES the timer skill instead of suggesting (PETER 5.0
    Phase 3 task 3.3: a high-confidence fuzzy match must execute);
    see tests/test_p50_fuzzy_routing.py for that behaviour.
    """
    assistant, said = _assistant(tmp_path)
    assistant.llm_enabled = False  # See test_three_step_recovery_escalates.
    assistant.handle("set a thing")  # close to "set a timer", not a question
    assert "did you mean" in said[0].lower()
    assert "set a timer" in said[0].lower()
    assistant.handle("zzqx unknown gibberish")
    assert said[1] == get("unknown_examples", "en")


@pytest.mark.parametrize(
    "suggest_fn", [suggest_command, ja.suggest_command]
)
def test_suggester_does_not_fire_on_gibberish(suggest_fn) -> None:
    """Regression (A7): difflib word matching used to fire on
    substring containment — 'unknown' contains 'know', 'fizzle'
    shares 'fi'+'le' with 'file' — so gibberish 'suggested' real
    commands, including 'delete everything you know about me'."""
    commands = [
        "delete everything you know about me",
        "open file",
        "what is the time",
        "weather in noida",
    ]
    assert suggest_fn("zzqx unknown gibberish", commands) is None
    assert suggest_fn("blorp fizzle wobble", commands) is None
    # Real typos still match.
    assert suggest_fn("tine", ["time", "weather"]) == "time"
    assert suggest_fn("wether", ["time", "weather"]) == "weather"


# ------------------------------------------------------------- A8: dashboard auth


def _post(url, payload, headers=None):
    import json as _json
    import urllib.error
    import urllib.request

    data = _json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, _json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, _json.loads(raw)
        except ValueError:
            return exc.code, {"raw": raw}


def _get(url):
    import urllib.request
    import urllib.error

    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def test_token_created_once_and_stable(tmp_path) -> None:
    token_path = str(tmp_path / "dashboard_token")
    token, created = dashboard.load_or_create_token(token_path)
    assert created
    assert re.fullmatch(r"[0-9a-f]{64}", token)
    assert oct(os.stat(token_path).st_mode & 0o777) == "0o600"
    token2, created2 = dashboard.load_or_create_token(token_path)
    assert not created2
    assert token2 == token
    assert dashboard._token_matches(token, token)
    assert not dashboard._token_matches(token, "0" * 64)
    assert not dashboard._token_matches(token, None)


@pytest.mark.parametrize("module", [dashboard, ja])
def test_dashboard_auth_401_without_and_with_wrong_token(module, tmp_path) -> None:
    token_path = str(tmp_path / "dashboard_token")
    token, _created = module.load_or_create_token(token_path)
    serve_fn = (
        module.serve_in_background
        if module is dashboard
        else module.serve_dashboard_in_background
    )
    server, url = serve_fn(
        lambda _key: None, port=0,
        command_handler=lambda text: f"echo: {text}",
        token=token,
    )
    try:
        status, _body = _post(url + "command", {"text": "hello"})
        assert status == 401
        status, _body = _post(
            url + "command", {"text": "hello"},
            headers={dashboard.TOKEN_HEADER: "0" * 64},
        )
        assert status == 401
        status, body = _post(
            url + "command", {"text": "hello"},
            headers={dashboard.TOKEN_HEADER: token},
        )
        assert status == 200
        assert body == {"reply": "echo: hello"}
        # GET stays public: the dashboard page is not a command.
        status, page = _get(url)
        assert status == 200
        assert "Peter" in page
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("module", [dashboard, ja])
def test_dashboard_rate_limit_bursts(module) -> None:
    serve_fn = (
        module.serve_in_background
        if module is dashboard
        else module.serve_dashboard_in_background
    )
    server, url = serve_fn(
        lambda _key: None, port=0,
        command_handler=lambda text: "ok",
        token="a" * 64,
    )
    try:
        statuses = [
            _post(
                url + "command", {"text": "hi"},
                headers={dashboard.TOKEN_HEADER: "a" * 64},
            )[0]
            for _ in range(50)
        ]
        assert 200 in statuses  # the first requests get through
        assert 429 in statuses  # the burst is throttled
    finally:
        server.shutdown()
        server.server_close()


def test_dashboard_without_token_stays_open() -> None:
    """Bare servers still work only with the explicit test-only opt-in
    (S5.6 fail-closed: a bare server refuses POST /command by default)."""
    server, url = dashboard.serve_in_background(
        lambda _key: None, port=0, command_handler=lambda text: "ok",
        allow_unauthenticated=True,
    )
    try:
        status, body = _post(url + "command", {"text": "hi"})
        assert status == 200
        assert body == {"reply": "ok"}
    finally:
        server.shutdown()
        server.server_close()


# ------------------------------------------------------------- A9: routines + data


def _synthetic_history():
    """Mon 2026-11-30, 07:xx 'weather in noida' x5; Tue 07:xx x2;
    plus noise. (2026-11-30 is a Monday.)"""
    history = []
    for day in (30, 31):
        for i in range(5 if day == 30 else 2):
            history.append(
                {"time": f"2026-11-{day} 07:0{i}", "command": "weather in noida"}
            )
    history.append({"time": "2026-11-30 21:15", "command": "play some music"})
    history.append({"time": "not a time", "command": "weather in noida"})
    history.append({"time": "2026-11-30 07:30", "command": ""})
    return history


def test_learn_routines_counts_weekday_hour_intent() -> None:
    patterns = routine.learn_routines(_synthetic_history())
    assert patterns
    top = patterns[0]
    assert top["weekday"] == "Monday"
    assert top["hour"] == 7
    assert top["command"] == "weather in"
    assert top["count"] == 5
    assert routine.learn_routines([]) == []
    line = routine.format_patterns(patterns)
    assert "weather in" in line
    assert "Mondays" in line
    assert "7 am" in line
    assert "(5 times)" in line


def test_routine_opt_in_and_patterns_round_trip(tmp_path) -> None:
    opt_path = str(tmp_path / "routine_learning.json")
    assert not routine.learning_opted_in(opt_path)
    assert routine.set_learning_opt_in(opt_path, True)
    assert routine.learning_opted_in(opt_path)
    assert oct(os.stat(opt_path).st_mode & 0o777) == "0o600"
    patterns_path = str(tmp_path / "routine_patterns.json")
    patterns = routine.learn_routines(_synthetic_history())
    assert routine.save_patterns(patterns_path, patterns)
    assert routine.load_patterns(patterns_path) == patterns
    assert routine.load_patterns(str(tmp_path / "missing.json")) == []


def test_routine_skills_opt_in_learn_show_forget(tmp_path) -> None:
    import json as _json

    history = _synthetic_history()
    (tmp_path / "history.json").write_text(_json.dumps(history), encoding="utf-8")
    ctx = _Ctx(project_root=str(tmp_path))
    skills.learn_my_routine(ctx, "learn my routine")
    assert ctx.said
    assert "routine" in ctx.said[-1].lower()
    ctx2 = _Ctx(project_root=str(tmp_path))
    skills.show_routine(ctx2, "what have you learned about my routine")
    assert "weather in" in ctx2.said[-1]
    ctx3 = _Ctx(project_root=str(tmp_path))
    skills.forget_routine(ctx3, "forget my routine")
    assert "forgot" in ctx3.said[-1].lower()
    assert not os.path.exists(str(tmp_path / "routine_patterns.json"))


def test_data_inventory_and_wipe(tmp_path, monkeypatch) -> None:
    # PETER 4.1 P9 (item 189): the fixed wipe deletes the store under
    # the profile dir, so point the profile at tmp_path — otherwise
    # this test would wipe the real ~/.peter/profile.
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path))
    import json as _json

    (tmp_path / "memory.json").write_text('{"my colour": "blue"}', encoding="utf-8")
    (tmp_path / "history.json").write_text(
        _json.dumps([{"time": "2026-11-30 07:05", "command": "weather in noida"}]),
        encoding="utf-8",
    )
    (tmp_path / "notes.txt").write_text("My own notes — must survive a wipe.", encoding="utf-8")
    (tmp_path / "timetable.json").write_text('{"Monday": []}', encoding="utf-8")
    inventory = routine.data_inventory(str(tmp_path))
    names = {item["file"] for item in inventory}
    assert "memory.json" in names
    assert "history.json" in names
    assert all(item["holds"] for item in inventory)
    # Wipe via the double-confirmed skill flow.
    ctx = _Ctx(project_root=str(tmp_path))
    ctx._pending_wipe = False
    skills.delete_everything(ctx, "delete everything you know about me")
    assert ctx._pending_wipe is True
    assert "confirm" in ctx.said[-1].lower()
    ctx2 = _Ctx(project_root=str(tmp_path))
    ctx2._pending_wipe = True
    skills.confirm_delete_everything(ctx2, "yes, delete everything")
    assert "deleted" in ctx2.said[-1].lower()
    assert not os.path.exists(str(tmp_path / "memory.json"))
    assert not os.path.exists(str(tmp_path / "history.json"))
    # Documents the user wrote themselves survive the wipe.
    assert os.path.exists(str(tmp_path / "notes.txt"))
    assert os.path.exists(str(tmp_path / "timetable.json"))
    # An unarmed "yes" does not wipe: it arms and asks again.
    (tmp_path / "memory.json").write_text('{"my colour": "blue"}', encoding="utf-8")
    ctx3 = _Ctx(project_root=str(tmp_path))
    ctx3._pending_wipe = False
    skills.confirm_delete_everything(ctx3, "yes, delete everything")
    assert os.path.exists(str(tmp_path / "memory.json"))
    assert ctx3._pending_wipe is True


def test_wipe_on_empty_project_is_honest(tmp_path, monkeypatch) -> None:
    # PETER 4.1 P9 (item 189): same isolation as
    # test_data_inventory_and_wipe — the wipe targets the profile dir.
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path))
    ctx = _Ctx(project_root=str(tmp_path))
    ctx._pending_wipe = True
    skills.confirm_delete_everything(ctx, "yes, delete everything")
    assert "nothing" in ctx.said[-1].lower()


# ------------------------------------------------------------- A10: bank-SMS parser


SMS_CASES = [
    # (sender, body, amount, type, merchant, category)
    ("HDFCBK", "Rs.250 debited from A/c XX1234 on 30Nov26 towards Swiggy. Avl Bal Rs.12,345.00", 250.0, "debit", "Swiggy", "Food"),
    ("AD-HDFCBK", "INR 1,500.00 credited to A/c XX5678 by UPI/123456789012/AMAZON/ from Amazon. Avl Bal Rs.50,000", 1500.0, "credit", "AMAZON", "Shopping"),
    ("SBIBNK", "Dear Customer, Rs 99 debited from your SBI A/c XX9012 for UPI payment to Uber India. Ref 123456789012", 99.0, "debit", "Uber India", "Transport"),
    ("ICICIB", "Rs.499.00 spent on your ICICI Bank Card XX3456 at NETFLIX on 29-Nov-26. Avl Bal Rs.8,000", 499.0, "debit", "NETFLIX", "Entertainment"),
    ("AXISBK", "Rs 1,00,000 credited to A/c XX7890 towards salary from ABC Pvt Ltd on 30-Nov-26", 100000.0, "credit", None, "Other"),
    ("KOTAKB", "You have paid Rs.120 to Zomato via UPI. UPI Ref No 123456789012", 120.0, "debit", "Zomato", "Food"),
    ("VM-GPAYIN", "Rs.250 paid to Sharma Kirana Store via Google Pay UPI. UPI Ref 123456789012", 250.0, "debit", "Sharma Kirana Store", "Shopping"),
    ("BP-PHONEPE", "Rs 75.00 debited from your account for recharge of 9876543210 via PhonePe", 75.0, "debit", None, "Recharge"),
    ("JM-PAYTMB", "Rs.350 debited from Paytm Wallet for payment to Domino's Pizza", 350.0, "debit", "Domino's Pizza", "Food"),
    ("BOI", "Rs.2,000 withdrawn from ATM XX1122 on 30-Nov-26. Avl Bal Rs.15,000", 2000.0, "debit", None, "Other"),
    ("IDFCFB", "Rs 450.00 debited for electricity bill payment via UPI to BSES Rajdhani", 450.0, "debit", "BSES Rajdhani", "Utilities"),
    ("FEDERAL", "Rs 299 debited from A/c XX3344 for Apollo Pharmacy purchase", 299.0, "debit", "Apollo Pharmacy", "Health"),
    ("UNIONB", "Rs 1,200 credited to your account from UPI/123456789012/Udemy/ for course refund", 1200.0, "credit", "Udemy", "Education"),
    ("CANBNK", "INR 89.00 debited from A/c XX5566 towards Ola Cabs ride", 89.0, "debit", "Ola Cabs", "Transport"),
    ("PNB", "Rs.5,000 debited from A/c XX7788 for payment to BigBasket", 5000.0, "debit", "BigBasket", "Shopping"),
    ("YESBNK", "Rs 199.00 spent at PVR Cinemas using your YES Bank card XX9900", 199.0, "debit", "PVR Cinemas", "Entertainment"),
    ("INDUSBK", "Rs.60 debited for metro card recharge via UPI", 60.0, "debit", None, "Recharge"),
    ("CENTRLBK", "Rs 3,500 credited to A/c XX2233 by NEFT from employer", 3500.0, "credit", None, "Other"),
    ("IOB", "Rs 140 debited from A/c XX4455 for payment to IRCTC train ticket booking", 140.0, "debit", "IRCTC", "Transport"),
    ("UCOBNK", "Rs 800 debited for payment to Dr. Sharma Clinic consultation fee", 800.0, "debit", "Dr. Sharma Clinic", "Health"),
]

SMS_REJECTED = [
    # OTPs and personal senders are rejected outright, whatever else.
    ("HDFCBK", "Your OTP is 482913 for login. Do not share it with anyone."),
    ("AD-HDFCBK", "OTP 482913 is your verification code for HDFC Bank login."),
    ("AMAZONP", "Your Amazon OTP is 123456. Valid for 10 minutes."),
    ("RAHUL", "Rs 500 bhej diya, check kar lo"),
    ("9876543210", "Rs.500 paid to you via UPI"),
    ("MOM", "Beta, Rs 1000 bhej diye hain"),
    ("HDFCBK", "Your account statement is ready. Visit the app to view it."),
    ("SBIBNK", "Dear customer, your KYC is pending. Please visit the branch."),
    ("ICICIB", "Thank you for banking with us. Have a great day!"),
    ("GPAYIN", "Your Google Pay balance is Rs 0. Add money to pay."),
]


@pytest.mark.parametrize("sender,body,amount,tx_type,merchant,category", SMS_CASES)
def test_sms_parser_accepts_bank_messages(sender, body, amount, tx_type, merchant, category):
    result = sms_expenses.parse_sms(sender, body)
    assert result is not None, f"rejected: {sender} / {body}"
    assert result["pending"] is True
    assert result["amount"] == amount
    assert result["type"] == tx_type
    assert result["category"] == category
    if merchant:
        # The parser drops the dot in "Dr." (see sms_expenses); the
        # test compares with periods stripped on both sides.
        def norm(s):
            return s.replace(".", "").lower()
        assert result["merchant"] and norm(merchant) in norm(result["merchant"])
    # The full SMS body is never in the result (privacy: no SMS content kept).
    assert body not in json.dumps(result)


@pytest.mark.parametrize("sender,body", SMS_REJECTED)
def test_sms_parser_rejects_otp_personal_and_non_transaction(sender, body) -> None:
    assert sms_expenses.parse_sms(sender, body) is None
    assert sms_expenses.rejection_reason(sender, body) is not None


def test_sms_sender_normalisation() -> None:
    assert sms_expenses.normalise_sender("AD-HDFCBK") == "HDFCBK"
    assert sms_expenses.normalise_sender("VM-GPAYIN") == "GPAYIN"
    assert sms_expenses.is_bank_sender("AD-HDFCBK")
    assert sms_expenses.is_bank_sender("GPAYIN")
    assert not sms_expenses.is_bank_sender("RAHUL")
    assert sms_expenses.suggest_category("Swiggy", "") == "Food"
    assert sms_expenses.suggest_category(None, "paid for ola ride") == "Transport"
    assert sms_expenses.suggest_category(None, "random words") == "Other"


# ------------------------------------------------------------- A11: second brain


def _make_docx(path, text):
    """A minimal .docx: zip with one word/document.xml text run."""
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p><w:r><w:t>' + text + '</w:t></w:r></w:p></w:body></w:document>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", document)
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("_rels/.rels", "<Relationships/>")


def _make_pdf(path, text):
    """A minimal one-page PDF with a real text stream (pypdf-readable)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode()
    )
    with open(path, "wb") as f:
        f.write(bytes(out))


def test_second_brain_devanagari_tokenisation(brain_dir) -> None:
    brain, files_dir, _project_root = brain_dir
    (files_dir / "dbms-hindi.txt").write_text(
        "डेटाबेस क्या है? डेटाबेस एक संगठित डेटा संग्रह है।",
        encoding="utf-8",
    )
    # Devanagari stopwords ("क्या", "है") drop out; the content word stays.
    assert _query_terms("डेटाबेस क्या है") == ["डेटाबेस"]
    stats = brain.build()
    assert stats["files"] == 1
    hits = brain.search("डेटाबेस क्या है")
    assert hits and "डेटाबेस" in hits[0]["text"]


def test_second_brain_reads_docx(brain_dir) -> None:
    brain, files_dir, _project_root = brain_dir
    _make_docx(files_dir / "notes.docx", "DBMS normalisation removes duplicate data.")
    stats = brain.build()
    assert stats["files"] == 1
    hits = brain.search("normalisation duplicate data")
    assert hits and "normalisation" in hits[0]["text"]


def test_second_brain_text_pdf_indexed(brain_dir) -> None:
    brain, files_dir, _project_root = brain_dir
    _make_pdf(files_dir / "dbms.pdf", "DBMS indexing speeds up queries.")
    stats = brain.build()
    assert stats["files"] == 1
    hits = brain.search("indexing speeds up queries")
    assert hits and "indexing" in hits[0]["text"]


def test_second_brain_scanned_pdf_reported_honestly(brain_dir) -> None:
    brain, files_dir, _project_root = brain_dir
    _make_pdf(files_dir / "blank.pdf", "")
    stats = brain.build()
    # A readable PDF with no extractable text is reported, not silently
    # indexed as empty — the user is told it is a scanned/image PDF.
    assert "blank.pdf" in stats["scanned_pdf"]
    assert brain.search("anything at all") == []


# ------------------------------------------------------------- A15: quiz fix + banks


def test_quiz_single_letter_only_counts_standalone() -> None:
    bank = {
        "q": "What does DBMS stand for?",
        "options": [
            "Database Management System",
            "Data Base Management Software",
            "Digital Business Management System",
            "Database Monitoring Service",
        ],
        "answer": 0,
        "explain": "DBMS = Database Management System.",
    }
    # The v3.5.0 bug: "b" matched the word "database…" in option 0.
    assert check_answer(bank, "b") is False
    assert check_answer(bank, "a") is True
    assert check_answer(bank, "option a") is True
    assert check_answer(bank, "option b") is False
    assert check_answer(bank, "Database Management System") is True
    assert check_answer(bank, "database management system") is True
    # A substring of the CORRECT option still counts (documented
    # behaviour); a substring of only a WRONG option does not.
    assert check_answer(bank, "database") is True
    assert check_answer(bank, "software") is False
    # Phone mirror: same fix.
    assert ja.check_answer(bank, "b") is False
    assert ja.check_answer(bank, "a") is True


def test_new_quiz_banks_load_and_validate() -> None:
    quiz_dir = os.path.join(REPO_ROOT, "quiz")
    for name in ("os", "datastructures"):
        bank = load_bank(name, quiz_dir)
        assert len(bank) == 50, name
        for entry in bank:
            assert entry["q"].strip()
            assert len(entry["options"]) == 4
            assert 0 <= entry["answer"] < 4
            assert entry["explain"].strip()
            # Every question is answerable by its own correct option.
            assert check_answer(entry, entry["options"][entry["answer"]]) is True
