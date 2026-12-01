"""Tests for the v3.5.0 AI brain (workstream A): on-device LLM + second brain.

Run:  python -m pytest tests/test_v35a.py -q
No microphone, speaker, model or internet needed: the LLM is tested
with a fake ``llama_cpp`` class, DuckDuckGo with a failing opener, and
the second brain with fixture files in tmp dirs. Real inference is
NOT faked — when a real model is downloaded, that is validated by hand
(see README), never by these tests.

Placeholders only: no real phone numbers, PNRs, tokens or keys.
"""

import json
import os

import pytest

import main as main_module
from peter import skills
from peter.assistant import Assistant
from peter.config import Config
from peter.conversation import ConversationContext
from peter.llm import (
    RECOMMENDED_MODEL,
    SMALL_MODEL,
    LocalLLM,
    backend_available,
    download_instructions,
    find_model,
)
from peter.secondbrain import (
    DEFAULT_FILES_DIR,
    SecondBrain,
    _chunk_text,
    _query_terms,
)
from peter.strings import STRINGS, get

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")


# ------------------------------------------------------------- fakes


class _FakeLlama:
    """Stand-in for llama_cpp.Llama: returns a canned completion."""

    instances = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        _FakeLlama.instances.append(self)

    def __call__(self, prompt, **kwargs):
        return {"choices": [{"text": " Fake on-device answer. "}]}


class _FailingLlama:
    """A backend that raises on every call (bad file, OOM, ...)."""

    def __init__(self, **kwargs):
        pass

    def __call__(self, prompt, **kwargs):
        raise RuntimeError("boom")


class _FakeLLM:
    """A LocalLLM-shaped fake for the Assistant/skill tests."""

    def __init__(self, answer="Fake brain answer.", available=True):
        self._answer = answer
        self._available = available
        self.asked = []

    def available(self):
        return self._available

    def ask(self, prompt, system=None, **kwargs):
        self.asked.append(prompt)
        return self._answer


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
    (files_dir / "dbms-notes.txt").write_text(
        "DBMS stands for Database Management System. "
        "A primary key uniquely identifies each row in a table.\n\n"
        "Normalisation removes redundant data. Second normal form "
        "removes partial dependency on the primary key.",
        encoding="utf-8",
    )
    (files_dir / "python.md").write_text(
        "# Python notes\n\nA list is ordered and changeable. "
        "A tuple is ordered and unchangeable.",
        encoding="utf-8",
    )
    sub = files_dir / "college"
    sub.mkdir()
    (sub / "timetable.txt").write_text(
        "Monday: DBMS 9am, Python 11am.", encoding="utf-8"
    )
    # A PDF with no reader installed must be skipped, not faked.
    (files_dir / "slides.pdf").write_bytes(b"%PDF-1.4 fake pdf bytes")
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "notes.txt").write_text(
        "Remember: revise DBMS joins before Friday.", encoding="utf-8"
    )
    (project_root / "memory.json").write_text(
        json.dumps({"my favourite colour": "blue"}), encoding="utf-8"
    )
    # Private info must NEVER be indexed.
    (project_root / "my_info_private.json").write_text(
        json.dumps({"phone": "9876543210", "secret_token_xyz": "abc123"}),
        encoding="utf-8",
    )
    quiz_dir = project_root / "quiz"
    quiz_dir.mkdir()
    (quiz_dir / "dbms.json").write_text(
        json.dumps(
            [
                {
                    "q": "What does DBMS stand for?",
                    "options": ["Database Management System", "Other"],
                    "answer": 0,
                    "explain": "DBMS is Database Management System.",
                }
            ]
        ),
        encoding="utf-8",
    )
    index_path = tmp_path / "secondbrain.db"
    brain = SecondBrain(
        files_dir=str(files_dir),
        index_path=str(index_path),
        project_root=str(project_root),
    )
    return brain, files_dir, project_root


# ------------------------------------------------------------- strings


V35A_KEYS = [
    "from_llm",
    "llm_on", "llm_off", "llm_no_model",
    "llm_status_on", "llm_status_off",
    "brain_found", "brain_empty", "brain_how",
    "brain_indexed", "brain_no_files",
]


def test_v35a_strings_exist_in_all_languages() -> None:
    for key in V35A_KEYS:
        for lang in ("en", "hi", "bho"):
            assert key in STRINGS[lang], f"{key} missing in {lang}"


def test_v35a_strings_placeholders_match() -> None:
    import string

    for key in V35A_KEYS:
        placeholders = None
        for lang in ("en", "hi", "bho"):
            fields = {
                field
                for _, field, _, _ in string.Formatter().parse(STRINGS[lang][key])
                if field
            }
            if placeholders is None:
                placeholders = fields
            assert fields == placeholders, f"{key} placeholders differ in {lang}"


# ------------------------------------------------------------- llm module


def test_find_model_prefers_recommended(tmp_path) -> None:
    model_dir = tmp_path / "models"
    model_dir.mkdir()
    (model_dir / "other-model.gguf").write_text("fake", encoding="utf-8")
    assert find_model(str(model_dir)).endswith("other-model.gguf")
    (model_dir / RECOMMENDED_MODEL["file"]).write_text("fake", encoding="utf-8")
    assert find_model(str(model_dir)).endswith(RECOMMENDED_MODEL["file"])


def test_find_model_none_when_empty(tmp_path, monkeypatch) -> None:
    # The real model is downloaded in this VM now, so "no model"
    # is simulated by pointing the model search at this empty dir.
    monkeypatch.setattr("peter.llm.MODEL_BASE", str(tmp_path))
    assert find_model(str(tmp_path)) is None


def test_backend_available_false_without_llama_cpp() -> None:
    # Only meaningful where llama_cpp is NOT installed. In this VM
    # it is installed now (v3.6.0 A1 built it for the real-LLM bench),
    # so the missing-backend path is covered by the injected-class
    # test below instead.
    import importlib.util

    if importlib.util.find_spec("llama_cpp") is not None:
        pytest.skip("llama_cpp is installed in this VM")
    assert backend_available() is False


def test_backend_available_true_with_injected_class() -> None:
    assert backend_available(llama_cls=_FakeLlama) is True


def test_llm_unavailable_without_model(tmp_path, monkeypatch) -> None:
    # The real model is downloaded in this VM now, so "no model"
    # is simulated by pointing the model search at this empty dir.
    monkeypatch.setattr("peter.llm.MODEL_BASE", str(tmp_path))
    llm = LocalLLM(model_dir=str(tmp_path))
    assert llm.available() is False
    assert llm.error == "no-model"
    assert llm.ask("hello") is None
    assert llm.status()["available"] is False


def test_llm_ask_with_fake_backend(tmp_path) -> None:
    model = tmp_path / "tiny.gguf"
    model.write_text("fake", encoding="utf-8")
    llm = LocalLLM(model_path=str(model), llama_cls=_FakeLlama)
    assert llm.available() is True
    assert llm.ask("what is a primary key?") == "Fake on-device answer."
    assert llm.status()["loaded"] is True
    assert llm.status()["model_name"] == "tiny.gguf"


def test_llm_ask_returns_none_when_backend_fails(tmp_path) -> None:
    model = tmp_path / "tiny.gguf"
    model.write_text("fake", encoding="utf-8")
    llm = LocalLLM(model_path=str(model), llama_cls=_FailingLlama)
    assert llm.ask("hello") is None


def test_llm_empty_prompt_asks_nothing(tmp_path) -> None:
    model = tmp_path / "tiny.gguf"
    model.write_text("fake", encoding="utf-8")
    llm = LocalLLM(model_path=str(model), llama_cls=_FakeLlama)
    assert llm.ask("   ") is None


def test_llm_prompt_uses_chat_template(tmp_path) -> None:
    model = tmp_path / "tiny.gguf"
    model.write_text("fake", encoding="utf-8")
    llm = LocalLLM(model_path=str(model), llama_cls=_FakeLlama)
    prompt = llm.build_prompt("kya hai dbms?")
    assert "<|im_start|>user" in prompt
    assert "kya hai dbms?" in prompt
    assert prompt.rstrip().endswith("<|im_start|>assistant")


def test_llm_model_constants_are_real_downloads() -> None:
    for model in (RECOMMENDED_MODEL, SMALL_MODEL):
        assert model["url"].startswith("https://huggingface.co/")
        assert model["file"].lower().endswith(".gguf")
        assert model["size_bytes"] > 100_000_000
    # Recommended model is the ~1 GB 1.5B one; small is the ~380 MB 0.5B.
    assert RECOMMENDED_MODEL["size_bytes"] > SMALL_MODEL["size_bytes"]
    assert "1.5b" in RECOMMENDED_MODEL["file"].lower()
    assert "0.5b" in SMALL_MODEL["file"].lower()


def test_download_instructions_name_model_and_size() -> None:
    text = download_instructions()
    assert RECOMMENDED_MODEL["url"] in text
    assert "~1.0 GB" in text
    assert "~/.peter/models" in text
    assert "Termux" in text
    assert "laptop" in text.lower()


# ------------------------------------------------------------- second brain


def test_chunk_text_splits_long_text() -> None:
    long_text = "\n\n".join(f"Paragraph {i} " + ("word " * 100) for i in range(5))
    chunks = _chunk_text(long_text, "test.txt")
    assert len(chunks) >= 3
    assert all(c["source"] == "test.txt" for c in chunks)
    assert all(c["text"].strip() for c in chunks)


def test_query_terms_drop_stopwords() -> None:
    assert _query_terms("mere notes me dbms kya hai") == ["dbms"]
    assert _query_terms("what is a primary key") == ["primary", "key"]


def test_brain_build_indexes_files_notes_memory_quiz(brain_dir) -> None:
    brain, _files, _root = brain_dir
    stats = brain.build()
    assert stats["files"] >= 5  # 3 files dir + notes.txt + memory + quiz
    assert stats["chunks"] >= 5
    assert brain.is_indexed() is True
    assert brain.count() == stats["chunks"]


def test_brain_pdf_skipped_without_reader(brain_dir) -> None:
    # Only meaningful where no PDF reader is installed. In this VM
    # pypdf is installed now (v3.6.0 A11), so the fixture PDF is
    # read (and lands in scanned_pdf, since it is fake bytes with no
    # text) instead of skipped. The with-reader behaviour is covered
    # by tests/test_v36a.py (real text PDF indexed, blank PDF
    # reported as scanned).
    import importlib.util

    if importlib.util.find_spec("pypdf") is not None or importlib.util.find_spec(
        "PyPDF2"
    ) is not None:
        pytest.skip("a PDF reader is installed in this VM")
    brain, _files, _root = brain_dir
    stats = brain.build()
    assert "slides.pdf" in stats["skipped_pdf"]
    assert stats["skipped_pdf_no_reader"] is True


def test_brain_search_finds_relevant_chunk(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    hits = brain.search("what is a primary key?")
    assert hits, "primary key chunk should match"
    assert "primary key" in hits[0]["text"].lower()
    assert hits[0]["source"] in ("dbms-notes.txt", "quiz/dbms")


def test_brain_search_no_match_is_empty(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    assert brain.search("quantum entanglement zebras") == []


def test_brain_search_stopwords_only_is_empty(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    assert brain.search("kya hai") == []


def test_brain_answer_extractive_quotes_sources(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    answer, sources = brain.answer("second normal form kya hai")
    assert answer is not None
    assert "second normal form" in answer.lower()
    assert sources, "extractive answer must name its sources"
    assert all(isinstance(s, str) and s for s in sources)


def test_brain_answer_with_llm_uses_llm(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    fake = _FakeLLM(answer="LLM says: second normal form removes partial dependency.")
    answer, sources = brain.answer("second normal form kya hai", llm=fake)
    assert answer == "LLM says: second normal form removes partial dependency."
    assert sources
    assert fake.asked, "the LLM should have been asked with notes context"
    assert "second normal form" in fake.asked[0].lower()


def test_brain_answer_llm_falls_back_to_extractive(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    fake = _FakeLLM(answer=None, available=True)
    answer, sources = brain.answer("primary key", llm=fake)
    assert answer is not None and "primary key" in answer.lower()


def test_brain_answer_no_match(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    assert brain.answer("quantum entanglement zebras") == (None, [])


def test_brain_rebuild_picks_up_new_file(brain_dir) -> None:
    brain, files_dir, _root = brain_dir
    brain.build()
    assert brain.search("photosynthesis") == []
    (files_dir / "bio.txt").write_text(
        "Photosynthesis is how plants make food from sunlight.",
        encoding="utf-8",
    )
    brain.rebuild()
    hits = brain.search("photosynthesis")
    assert hits and "photosynthesis" in hits[0]["text"].lower()


def test_brain_never_indexes_private_info(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    assert brain.search("9876543210") == []
    assert brain.search("secret_token_xyz") == []
    answer, _sources = brain.answer("9876543210")
    assert answer is None


def test_brain_memory_facts_are_searchable(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    hits = brain.search("favourite colour")
    assert hits and "blue" in hits[0]["text"].lower()


def test_brain_quiz_bank_is_searchable(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    hits = brain.search("what does DBMS stand for")
    assert hits
    assert any(h["source"] == "quiz/dbms" for h in hits)


# ------------------------------------------------------------- skills


def test_second_brain_skill_routes(brain_dir) -> None:
    brain, _files, _root = brain_dir
    brain.build()
    for query in (
        "mere notes me dbms kya hai",
        "my notes me dbms",
        "in my notes dbms",
        "mere notes me primary key kya hai",
    ):
        assert skills.find_handler(query) is skills.search_second_brain
    # The old line-search keeps its own trigger.
    assert skills.find_handler("search my notes dbms") is not skills.search_second_brain
    # Rebuild must win over the "my notes" keyword inside it.
    assert skills.find_handler("rebuild my notes") is skills.rebuild_second_brain
    assert skills.find_handler("rebuild notes") is skills.rebuild_second_brain
    assert skills.find_handler("reindex my notes") is skills.rebuild_second_brain


def test_second_brain_skill_answers_from_notes(brain_dir) -> None:
    brain, _files, _root = brain_dir
    ctx = _Ctx(project_root=str(_root), brain=brain)
    skills.search_second_brain(ctx, "mere notes me dbms kya hai")
    assert ctx.said, "the skill should say something"
    joined = " ".join(ctx.said).lower()
    assert "database management system" in joined
    assert "dbms-notes.txt" in joined or "quiz/dbms" in joined


def test_second_brain_skill_with_llm(brain_dir) -> None:
    brain, _files, _root = brain_dir
    fake = _FakeLLM(answer="LLM: DBMS is Database Management System.")
    ctx = _Ctx(project_root=str(_root), brain=brain, llm=fake)
    skills.search_second_brain(ctx, "mere notes me dbms kya hai")
    assert any("LLM: DBMS" in s for s in ctx.said)


def test_second_brain_skill_empty_when_no_match(brain_dir) -> None:
    brain, _files, _root = brain_dir
    ctx = _Ctx(project_root=str(_root), brain=brain)
    skills.search_second_brain(ctx, "mere notes me quantum zebras kya hai")
    assert any("did not find" in s.lower() for s in ctx.said)


def test_second_brain_skill_asks_when_no_topic(brain_dir) -> None:
    brain, _files, _root = brain_dir
    ctx = _Ctx(project_root=str(_root), brain=brain, answers=["dbms"])
    skills.search_second_brain(ctx, "mere notes me")
    assert ctx.asked, "the skill should ask what to look up"
    assert any("database management system" in s.lower() for s in ctx.said)


def test_rebuild_skill_reports_counts(brain_dir, tmp_path) -> None:
    brain, _files, _root = brain_dir
    ctx = _Ctx(project_root=str(_root), brain=brain)
    skills.rebuild_second_brain(ctx, "rebuild my notes")
    assert any("indexed" in s.lower() for s in ctx.said)


def test_llm_on_without_model_says_so(monkeypatch):
    class _NoModel:
        def __init__(self, *a, **k):
            pass

        def available(self):
            return False

    monkeypatch.setattr("peter.llm.LocalLLM", _NoModel)
    ctx = _Ctx()
    skills.llm_on(ctx, "llm on")
    assert any("needs its model" in s for s in ctx.said)
    assert ctx.llm_enabled is True  # still on; it just has no model yet


def test_llm_on_with_model_says_on(monkeypatch):
    class _HasModel:
        def __init__(self, *a, **k):
            pass

        def available(self):
            return True

    monkeypatch.setattr("peter.llm.LocalLLM", _HasModel)
    ctx = _Ctx()
    ctx.llm_enabled = False
    skills.llm_on(ctx, "llm on")
    assert any("On-device AI is on" in s for s in ctx.said)
    assert ctx.llm_enabled is True


def test_llm_off_turns_it_off() -> None:
    ctx = _Ctx()
    skills.llm_off(ctx, "llm off")
    assert ctx.llm_enabled is False
    assert any("off" in s.lower() for s in ctx.said)


def test_llm_status_names_model(monkeypatch):
    class _HasModel:
        def __init__(self, *a, **k):
            pass

        def status(self):
            return {"model_name": "qwen2.5-1.5b-instruct-q4_k_m.gguf"}

    monkeypatch.setattr("peter.llm.LocalLLM", _HasModel)
    ctx = _Ctx()
    skills.llm_status(ctx, "llm status")
    assert any("qwen2.5-1.5b-instruct-q4_k_m.gguf" in s for s in ctx.said)


# ------------------------------------------------------------- routing (Assistant)


def _make_assistant(tmp_path, **overrides):
    config = Config.load(None)
    for key, value in overrides.items():
        setattr(config, key, value)
    assistant = Assistant(config, str(tmp_path), text_mode=True)
    return assistant


def test_assistant_llm_is_none_without_model(tmp_path, monkeypatch) -> None:
    # The real model is downloaded in this VM now, so "no model"
    # is simulated by pointing the model search at this empty dir.
    monkeypatch.setattr("peter.llm.MODEL_BASE", str(tmp_path))
    assistant = _make_assistant(tmp_path)
    assert assistant.llm() is None
    assert assistant.llm_enabled is True


def test_assistant_llm_disabled_by_config(tmp_path) -> None:
    assistant = _make_assistant(tmp_path, llm_enabled=False)
    assert assistant.llm_enabled is False


def test_assistant_llm_none_when_disabled_even_with_model(tmp_path) -> None:
    """llm() honours the off flag: the second-brain path asks for the
    LLM object directly, so a flag checked only in _ask_llm left
    notes questions running a ~30 s model inference with the LLM
    "off" once a model file existed."""
    assistant = _make_assistant(tmp_path, llm_enabled=False)
    assert assistant.llm() is None


def test_ask_llm_speaks_labelled_answer(tmp_path, monkeypatch) -> None:
    assistant = _make_assistant(tmp_path)
    fake = _FakeLLM(answer="The capital of France is Paris.")
    assistant._llm = fake
    said = []
    assistant.say = said.append
    assert assistant._ask_llm("what is the capital of france?") is True
    assert said and said[0].startswith("From on-device AI: ")


def test_ask_llm_skipped_when_off(tmp_path) -> None:
    assistant = _make_assistant(tmp_path, llm_enabled=False)
    assistant._llm = _FakeLLM()
    said = []
    assistant.say = said.append
    assert assistant._ask_llm("anything") is False
    assert said == []


def test_ask_llm_skipped_without_model(tmp_path, monkeypatch) -> None:
    # The real model is downloaded in this VM now, so "no model"
    # is simulated by pointing the model search at this empty dir.
    monkeypatch.setattr("peter.llm.MODEL_BASE", str(tmp_path))
    assistant = _make_assistant(tmp_path)
    said = []
    assistant.say = said.append
    assert assistant._ask_llm("anything") is False
    assert said == []


def test_ask_web_prefers_llm_over_gemini(tmp_path, monkeypatch) -> None:
    """DuckDuckGo fails -> LLM answers -> Gemini never reached."""
    assistant = _make_assistant(tmp_path)
    assistant._llm = _FakeLLM(answer="On-device answer.")
    said = []
    assistant.say = said.append

    def _boom(request, timeout=None):
        raise OSError("no network")

    monkeypatch.setattr(
        "peter.assistant.urllib.request.urlopen", _boom
    )
    assert assistant._ask_web("some obscure question") is True
    assert said == ["From on-device AI: On-device answer."]


def test_ask_web_returns_false_with_no_llm_no_gemini(tmp_path, monkeypatch) -> None:
    # The real model is downloaded in this VM now, so "no LLM"
    # is simulated by pointing the model search at this empty dir.
    monkeypatch.setattr("peter.llm.MODEL_BASE", str(tmp_path))
    assistant = _make_assistant(tmp_path)
    said = []
    assistant.say = said.append

    def _boom(request, timeout=None):
        raise OSError("no network")

    monkeypatch.setattr(
        "peter.assistant.urllib.request.urlopen", _boom
    )
    assert assistant._ask_web("some obscure question") is False
    assert said == []


def test_handle_routes_notes_question_to_second_brain(tmp_path) -> None:
    brain = SecondBrain(
        files_dir=str(tmp_path / "empty"),
        index_path=str(tmp_path / "sb.db"),
        project_root=str(tmp_path),
    )
    (tmp_path / "notes.txt").write_text(
        "DBMS stands for Database Management System.", encoding="utf-8"
    )
    assistant = _make_assistant(tmp_path)
    assistant._second_brain = brain
    assistant._llm = _FakeLLM(answer=None, available=False)
    said = []
    assistant.say = said.append
    assistant.handle("mere notes me dbms kya hai")
    assert said
    assert "database management system" in " ".join(said).lower()


# ------------------------------------------------------------- config / CLI


def test_config_llm_defaults_on_and_env_off(monkeypatch) -> None:
    config = Config.load(None)
    assert config.llm_enabled is True
    assert config.peter_files_dir == ""
    monkeypatch.setenv("PETER_LLM", "0")
    monkeypatch.setenv("PETER_FILES_DIR", "/tmp/somewhere")
    config = Config.load(None)
    assert config.llm_enabled is False
    assert config.peter_files_dir == "/tmp/somewhere"


def test_main_flags_llm_and_no_llm() -> None:
    parser = main_module.build_parser()
    assert parser.parse_args(["--llm"]).llm is True
    assert parser.parse_args(["--no-llm"]).no_llm is True
    assert parser.parse_args([]).no_llm is False


def test_default_files_dir_is_home_peter_files() -> None:
    assert DEFAULT_FILES_DIR == os.path.join(
        os.path.expanduser("~"), "peter-files"
    )


def test_real_quiz_banks_index_cleanly() -> None:
    brain = SecondBrain(
        files_dir=str(REPO_ROOT),
        index_path=":memory:",
        project_root=REPO_ROOT,
    )
    # :memory: is not a file path — use a temp file instead.
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        brain.index_path = os.path.join(tmp, "sb.db")
        stats = brain.build()
        assert stats["chunks"] > 0
        hits = brain.search("what does DBMS stand for")
        assert hits and any(h["source"] == "quiz/dbms" for h in hits)


# ------------------------------------------------------------- phone (Android/Termux)

import sys as _sys

_sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "android"))

import peter_android as ja


class _AndroidCtx:
    """Minimal stand-in for AndroidAssistant (say/ask/_msg/llm/brain)."""

    lang = "en"

    def __init__(self, answers=None, brain=None, llm=None):
        self.answers = list(answers or [])
        self.asked = []
        self.said = []
        self.llm_enabled = True
        self._brain = brain
        self._llm = llm

    def _msg(self, key, **kwargs):
        return ja.msg(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0) if self.answers else ""

    def llm(self):
        return self._llm

    def second_brain(self):
        return self._brain


class _AndroidFakeLLM(_FakeLLM):
    def status(self):
        return {"model_name": "qwen2.5-1.5b-instruct-q4_k_m.gguf"}


def test_android_strings_have_v35a_keys() -> None:
    for key in V35A_KEYS:
        for lang in ("en", "hi", "bho"):
            assert key in ja.STRINGS[lang], f"{key} missing in {lang}"


def test_android_strings_match_laptop_strings() -> None:
    # Same keys, same placeholders — the two sides must not drift.
    import string

    for key in V35A_KEYS:
        for lang in ("en", "hi", "bho"):
            laptop_fields = {
                f
                for _, f, _, _ in string.Formatter().parse(STRINGS[lang][key])
                if f
            }
            phone_fields = {
                f
                for _, f, _, _ in string.Formatter().parse(ja.STRINGS[lang][key])
                if f
            }
            assert phone_fields == laptop_fields, f"{key} in {lang}"


def test_android_second_brain_routes() -> None:
    assert ja.find_handler("mere notes me dbms kya hai") is ja.search_second_brain
    assert ja.find_handler("rebuild my notes") is ja.rebuild_second_brain
    assert ja.find_handler("rebuild notes") is ja.rebuild_second_brain
    assert ja.find_handler("search my notes dbms") is ja.search_my_notes
    assert ja.find_handler("take a note buy milk") is ja.take_note
    assert ja.find_handler("llm on") is ja.llm_on
    assert ja.find_handler("llm off") is ja.llm_off
    assert ja.find_handler("llm status") is ja.llm_status


def test_android_second_brain_skill_answers(brain_dir) -> None:
    brain, _files, _root = brain_dir
    ctx = _AndroidCtx(brain=brain)
    ja.search_second_brain(ctx, "mere notes me dbms kya hai")
    joined = " ".join(ctx.said).lower()
    assert "database management system" in joined
    assert "dbms-notes.txt" in joined or "quiz/dbms" in joined


def test_android_second_brain_skill_empty(brain_dir) -> None:
    brain, _files, _root = brain_dir
    ctx = _AndroidCtx(brain=brain)
    ja.search_second_brain(ctx, "mere notes me quantum zebras kya hai")
    assert any("did not find" in s.lower() for s in ctx.said)


def test_android_rebuild_skill(brain_dir) -> None:
    brain, _files, _root = brain_dir
    ctx = _AndroidCtx(brain=brain)
    ja.rebuild_second_brain(ctx, "rebuild my notes")
    assert any("indexed" in s.lower() for s in ctx.said)


def test_android_llm_on_without_model() -> None:
    ctx = _AndroidCtx(llm=None)
    ja.llm_on(ctx, "llm on")
    assert any("needs its model" in s for s in ctx.said)


def test_android_llm_on_with_model() -> None:
    ctx = _AndroidCtx(llm=_AndroidFakeLLM())
    ctx.llm_enabled = False
    ja.llm_on(ctx, "llm on")
    assert any("On-device AI is on" in s for s in ctx.said)
    assert ctx.llm_enabled is True


def test_android_llm_off() -> None:
    ctx = _AndroidCtx()
    ja.llm_off(ctx, "llm off")
    assert ctx.llm_enabled is False


def test_android_llm_status_names_model() -> None:
    ctx = _AndroidCtx(llm=_AndroidFakeLLM())
    ja.llm_status(ctx, "llm status")
    assert any("qwen2.5-1.5b-instruct-q4_k_m.gguf" in s for s in ctx.said)


def test_android_assistant_ask_llm(tmp_path, monkeypatch) -> None:
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant._llm = _FakeLLM(answer="Phone on-device answer.")
    said = []
    assistant.say = said.append
    assert assistant._ask_llm("what is the capital of france?") is True
    assert said and said[0].startswith("From on-device AI: ")


def test_android_ask_web_prefers_llm(tmp_path, monkeypatch) -> None:
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant._llm = _FakeLLM(answer="Phone on-device answer.")
    said = []
    assistant.say = said.append

    def _boom(request, timeout=None):
        raise OSError("no network")

    monkeypatch.setattr("peter_android.urllib.request.urlopen", _boom)
    assert assistant._ask_web("some obscure question") is True
    assert said == ["From on-device AI: Phone on-device answer."]


def test_android_ask_web_no_llm_no_gemini(tmp_path, monkeypatch) -> None:
    # The real model is downloaded in this VM now, so "no LLM"
    # is simulated by pointing the model search at this empty dir.
    monkeypatch.setattr("peter.llm.MODEL_BASE", str(tmp_path))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    said = []
    assistant.say = said.append

    def _boom(request, timeout=None):
        raise OSError("no network")

    monkeypatch.setattr("peter_android.urllib.request.urlopen", _boom)
    assert assistant._ask_web("some obscure question") is False
    assert said == []


def test_android_parser_llm_flags() -> None:
    parser = ja.build_parser()
    assert parser.parse_args(["--llm"]).llm is True
    assert parser.parse_args(["--no-llm"]).no_llm is True
    assert parser.parse_args([]).no_llm is False


def test_android_llm_imports_shared_module(tmp_path, monkeypatch) -> None:
    """The phone reuses peter/llm.py from the repo root (whole-repo copy)."""
    # The real model is downloaded in this VM now, so "no model"
    # is simulated by pointing the model search at this empty dir;
    # the import itself must work and report unavailable — never
    # crash, never fake.
    monkeypatch.setattr("peter.llm.MODEL_BASE", str(tmp_path))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant._llm = None
    llm = assistant.llm()
    assert llm is None
    assert assistant._repo_root() == os.path.abspath(REPO_ROOT)
