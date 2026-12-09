"""PETER 6.0 Phase 17 (rw14) — regression tests for the rw14 finding.

DRAFT — lives in ~/workspace/peter-phase60-17/rw14/ until the parent
approves the patch; copy to tests/test_p60_phase17_rw14.py to run it
for real. It is written against the rw14-llm-ms-attribution.patch
(next to this file): the tests FAIL on unpatched code (the
``_last_llm_ms`` assertions) and PASS with the patch.

What they pin:
  1. A notes question the on-device LLM answers reports its model
     time on the context (``ctx._last_llm_ms``) — the benchmark's
     ``llm_ms`` metric previously read 0.0 for rw14 because it is
     only set inside ``Assistant._ask_llm``.
  2. The extractive path (no LLM) reports 0.0 — no phantom LLM time.
  3. ``build()`` is NOT called when the index already exists
     (rw14's 5.4 s was never a build cost; a rebuild on every notes
     question would be the regression to catch).
  4. Parallel builds on one store do not corrupt the index, and a
     cold build of the full 900-question quiz corpus stays fast.

Conventions follow tests/test_v35a.py (same _Ctx/_FakeLLM shapes,
tmp_path fixtures, fictional content only). No model, microphone,
speaker or internet needed: the LLM is a fake with a short sleep so
its time is measurable. Run:
  python -m pytest tests/test_p60_phase17_rw14.py -q
"""

import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor

from peter import skills
from peter.assistant import Assistant  # noqa: F401  (parity with test_v35a)
from peter.config import Config
from peter.conversation import ConversationContext
from peter.secondbrain import SecondBrain
from peter.strings import get

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")


class _FakeLLM:
    """A LocalLLM-shaped fake whose ask() takes measurable time."""

    def __init__(self, answer="Fake brain answer.", available=True, delay=0.05):
        self._answer = answer
        self._available = available
        self._delay = delay
        self.asked = []

    def available(self):
        return self._available

    def ask(self, prompt, system=None, **kwargs):
        self.asked.append(prompt)
        time.sleep(self._delay)
        return self._answer


class _Ctx:
    """Minimal handler context (mirrors tests/test_v35a.py::_Ctx)."""

    lang = "en"

    def __init__(self, project_root=".", answers=None, brain=None, llm=None):
        self.project_root = project_root
        self.config = Config.load(None)
        self.said = []
        self.asked = []
        self.answers = list(answers or [])
        self.context = ConversationContext()
        self.llm_enabled = True
        # Mirrors Assistant.handle(), which resets this per turn.
        self._last_llm_ms = 0.0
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


def _make_brain(tmp_path):
    """Indexed brain whose quiz bank contains the rw14 'SHOW' chunk."""
    files_dir = tmp_path / "peter-files"
    files_dir.mkdir()
    (files_dir / "dbms-notes.txt").write_text(
        "DBMS stands for Database Management System.",
        encoding="utf-8",
    )
    project_root = tmp_path / "project"
    project_root.mkdir()
    quiz_dir = project_root / "quiz"
    quiz_dir.mkdir()
    (quiz_dir / "dbms.json").write_text(
        json.dumps(
            [
                {
                    "q": "Which SQL command is used to fetch data from a table?",
                    "options": ["GET", "FETCH", "SELECT", "SHOW"],
                    "answer": 2,
                    "explain": "SELECT fetches data from a table.",
                }
            ]
        ),
        encoding="utf-8",
    )
    brain = SecondBrain(
        files_dir=str(files_dir),
        index_path=str(tmp_path / "secondbrain.db"),
        project_root=str(project_root),
    )
    brain.build()
    return brain, project_root


def test_answer_with_llm_records_llm_ms(tmp_path):
    """SecondBrain.answer() records the model call's time."""
    brain, _root = _make_brain(tmp_path)
    fake = _FakeLLM(answer="SELECT is the SQL command.", delay=0.05)
    reply, sources = brain.answer("show", llm=fake)
    assert reply == "SELECT is the SQL command."
    assert sources == ["quiz/dbms"]
    # The fake slept 50 ms inside ask(): the recorded time must show it.
    assert brain.last_llm_ms >= 30.0, brain.last_llm_ms


def test_answer_extractive_records_zero_llm_ms(tmp_path):
    """Extractive answers (no LLM) record no LLM time."""
    brain, _root = _make_brain(tmp_path)
    reply, sources = brain.answer("show", llm=None)
    assert "SELECT" in reply
    assert brain.last_llm_ms == 0.0


def test_rw14_skill_reports_llm_ms_on_context(tmp_path):
    """'show my notes' with an LLM reports its model time (rw14)."""
    brain, root = _make_brain(tmp_path)
    fake = _FakeLLM(answer="SELECT is the SQL command.", delay=0.05)
    ctx = _Ctx(project_root=str(root), brain=brain, llm=fake)
    skills.search_second_brain(ctx, "show my notes")
    assert any("SELECT is the SQL command." in s for s in ctx.said)
    # This is the rw14 regression: before the patch the context kept
    # _last_llm_ms == 0.0 even though the model did the answering.
    assert ctx._last_llm_ms >= 30.0, ctx._last_llm_ms


def test_rw14_skill_without_llm_reports_zero(tmp_path):
    """'show my notes' without an LLM reports no LLM time."""
    brain, root = _make_brain(tmp_path)
    ctx = _Ctx(project_root=str(root), brain=brain, llm=None)
    skills.search_second_brain(ctx, "show my notes")
    assert any("SELECT" in s for s in ctx.said)
    assert ctx._last_llm_ms == 0.0


def test_build_not_called_when_indexed(tmp_path):
    """An indexed brain is not rebuilt on every notes question."""
    brain, root = _make_brain(tmp_path)
    calls = []
    orig_build = brain.build

    def _counting_build():
        calls.append(1)
        return orig_build()

    brain.build = _counting_build  # type: ignore[method-assign]
    ctx = _Ctx(project_root=str(root), brain=brain, llm=None)
    skills.search_second_brain(ctx, "show my notes")
    assert calls == [], "build() must not run when is_indexed() is True"
    assert ctx.said


def test_empty_corpus_build_is_fast_and_empty(tmp_path):
    """The benchmark-shaped build (empty project, no files dir) is ~ms."""
    brain = SecondBrain(
        files_dir=str(tmp_path / "missing-files"),
        index_path=str(tmp_path / "empty.db"),
        project_root=str(tmp_path / "empty-proj"),
    )
    os.makedirs(tmp_path / "empty-proj", exist_ok=True)
    t0 = time.perf_counter()
    stats = brain.build()
    dt = time.perf_counter() - t0
    assert stats["chunks"] == 0
    assert dt < 1.0, f"empty build took {dt:.3f}s"


def test_parallel_builds_keep_index_intact(tmp_path):
    """Three concurrent builds on one store: no error, 900 chunks."""
    quiz_src = os.path.join(REPO_ROOT, "quiz")
    project_root = tmp_path / "proj"
    shutil.copytree(quiz_src, project_root / "quiz")
    index_path = str(tmp_path / "shared.db")

    def _build_once():
        brain = SecondBrain(
            files_dir=str(tmp_path / "missing-files"),
            index_path=index_path,
            project_root=str(project_root),
        )
        return brain.build()

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: _build_once(), range(3)))
    assert all(r["chunks"] == 900 for r in results), results
    assert SecondBrain(index_path=index_path).count() == 900


def test_full_quiz_corpus_cold_build_is_fast(tmp_path):
    """Cold build of the full 900-question quiz corpus stays < 2 s."""
    quiz_src = os.path.join(REPO_ROOT, "quiz")
    project_root = tmp_path / "proj"
    shutil.copytree(quiz_src, project_root / "quiz")
    brain = SecondBrain(
        files_dir=str(tmp_path / "missing-files"),
        index_path=str(tmp_path / "quiz.db"),
        project_root=str(project_root),
    )
    t0 = time.perf_counter()
    stats = brain.build()
    dt = time.perf_counter() - t0
    assert stats["chunks"] == 900
    assert dt < 2.0, f"900-chunk cold build took {dt:.3f}s"
