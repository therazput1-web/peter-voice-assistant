"""PETER 6.0 Phase 7, benchmark workstream — weak-category expansion.

Baseline (fresh measurement, 9 Dec 2026, stdin EOF, ``--runs 1
--skip-llm-fallback``): multi_step 80/80 and real_world_workflows
42/42 — every non-leftover prompt in both weak categories already
passed. The 8 failures in the earlier Phase 6-era full runs were
the leftover prompts (ms67/ms68/ms75/ms76, rw11/rw38/rw39/rw40,
owned by the parallel leftovers workstream) plus ask-path prompts
timing out on a blocking stdin (a harness artifact: with stdin at
EOF they answer at once). So this phase expands coverage instead
of chasing those failures:

- ms81-ms92: new 3-clause combinations of already passing single
  steps (time / date / greeting / joke / quote / convert /
  calculate / coin / motivate / news / timezone). They run through
  the AgentLoop like ms01-ms80.
- rw43-rw54: new phrasings of already working handlers (habit
  add/list, reminders, notes, expenses, pomodoro, exam countdown,
  diary, city time).
- rw43 ("add a habit reading") exercises the one genuine
  deterministic gap found while probing: phrase keywords only
  matched contiguously, so "add a habit" never routed to
  habit_add ("add habit" did) and the query fell through to the
  legacy dispatch, where "din" inside "reading" answered with
  the date. :func:`peter.router._keyword_matches` now ignores
  articles on both sides of a phrase keyword — "add a habit",
  "add habit" and "add the habit" all match "add habit", and
  "add goal" matches "add a goal" — while any other word between
  the phrase's words still breaks the match. 45 of the 79 tools
  are phrase-only, so the fix generalises ("record the task",
  "close the browser", "run the tests", "show the history").

No microphone, speaker, model or internet is needed except the
morning-briefing headlines in ms91 (which degrade gracefully):
the assistant runs in text mode on temp dirs.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import score_reply  # noqa: E402
from peter.agent import AgentLoop  # noqa: E402
from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.knowledge import PROFILE_ENV_VAR  # noqa: E402
from peter.router import _keyword_matches, route  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")

#: Tuning-only prompts added in PETER 6.0 Phase 7 (mirrors
#: tests/test_benchmark_prompts.py NEW_PHASE7_IDS).
NEW_PHASE7_IDS = (
    {f"ms{i}" for i in range(81, 93)}
    | {f"rw{i}" for i in range(43, 55)}
)


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _assistant(tmp_path, monkeypatch):
    """Text-mode Assistant on the fictional Alex profile.

    Loads the benchmark config (``user_name`` "Alex") and seeds
    the benchmark's fictional profile (``evals/benchmarks/
    profile/``) like :func:`evals.benchmarks.run_benchmark.
    make_assistant` does, so greeting prompts answer with "Alex"
    — a default config greets "friend" instead and ms83/ms89
    (which expect "alex") would fail for fixture reasons, not
    product ones.
    """
    profile_dir = tmp_path / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    seed = os.path.join(ROOT, "evals", "benchmarks", "profile")
    for name in os.listdir(seed):
        dest = "knowledge.json" if name == "fictional-profile.json" else name
        shutil.copy2(os.path.join(seed, name), str(profile_dir / dest))
    monkeypatch.setenv(PROFILE_ENV_VAR, str(profile_dir))
    config_path = os.path.join(
        ROOT, "evals", "benchmarks", "benchmark_config.json")
    made = Assistant(Config.load(config_path),
                     project_root=str(tmp_path), text_mode=True)
    said: list[str] = []
    made.say = said.append  # type: ignore[method-assign]
    return made, said


# ----------------------------------------------------------------------
# Article-tolerant phrase matching (peter/router.py)
# ----------------------------------------------------------------------

def test_article_between_phrase_words_routes() -> None:
    # "add a habit ..." used to route nowhere (and fell through to
    # the legacy dispatch, which answered with the date because
    # "din" sits inside "reading").
    for query in ("add a habit reading", "add the habit yoga",
                  "add a habit exercise", "add habit meditation"):
        result = route(query)
        assert result.tool is not None, query
        assert result.tool.name == "habit_add", query
        assert not result.ambiguous, query


def test_article_in_keyword_and_query_are_both_ignored() -> None:
    # The keyword itself carries the article ("add a goal"): the
    # query may keep it, drop it, or swap it.
    for query in ("add a goal", "add goal", "add the goal read books"):
        result = route(query)
        assert result.tool is not None, query
        assert result.tool.name == "goal_track", query


def test_other_words_still_break_a_phrase() -> None:
    # Only articles are glue: "new" is a topic word, so "add habit"
    # must not match "add a new habit" (it matches "new habit"
    # instead, which is the same tool here — assert the keyword
    # level, not just the tool).
    assert _keyword_matches("add a new habit", "add habit") is False
    assert _keyword_matches("add a new habit", "new habit") is True
    assert _keyword_matches("add a habit reading", "add habit") is True
    assert _keyword_matches("add goal", "add a goal") is True
    assert _keyword_matches("what is the time?", "what is the time") is True


def test_article_tolerance_generalises_to_other_tools() -> None:
    assert route("record the task").tool.name == "automation"
    assert route("close the browser").tool.name == "browser_automation"
    assert route("run the tests").tool.name == "coding_agent"
    assert route("show the history").tool.name == "history"
    assert route("set a reminder").tool.name == "smart_reminder"
    assert route("set reminder").tool.name == "smart_reminder"


def test_single_content_word_phrase_does_not_degenerate() -> None:
    # "remember the" is the only registry phrase that filters down
    # to one content word: matching it as bare "remember" tied
    # recall 0.9 with remember 0.9 on "what do you remember", so
    # the router abstained. Such phrases match by substring only.
    assert _keyword_matches("what do you remember", "remember the") is False
    assert route("what do you remember").tool.name == "recall"
    assert _keyword_matches("remember the meeting", "remember the") is True
    assert route("remember the meeting").tool.name == "remember"


def test_article_tolerance_does_not_change_plain_routing() -> None:
    # Spot-checks for the paths the change must not disturb.
    assert route("tell me the time").tool.name == "time"
    assert route("what is the time in delhi").tool.name == "time"
    assert route("generate file hello.py").tool.name == "coding_agent"
    assert route("what should i do next").tool.name == "suggestions"
    # Plural spill-over is historical substring behaviour, not
    # article tolerance: "meri habit" still matches "meri habits
    # dikhao" (a token-only matcher broke this — the substring
    # check in _keyword_matches keeps it).
    assert _keyword_matches("meri habits dikhao", "meri habit") is True
    assert route("meri habits dikhao").tool.name == "habits_list"


# ----------------------------------------------------------------------
# +24 tuning prompts (ms81-ms92, rw43-rw54)
# ----------------------------------------------------------------------

def test_new_prompts_present_and_unique() -> None:
    prompts = _load_prompts()
    # 1201 at Phase 6; Phase 7 added 24 more (ms81-ms92, rw43-rw54);
    # Phase 8 added 41 more (rs121-rs135, td01-td06, hi01-hi04,
    # gf01-gf02, hg01-hg06, ar21-ar24, cv17-cv20).
    # Phase 9 added 26 more (fa01-fa04, gc01-gc04, np01-np02,
    # dg01-dg04, rm01-rm02, cv21-cv30).
    # Phase 10 added 28 more (cr01-cr02, sq01-sq02, cb01-cb02,
    # pc01-pc02, md01-md02, ft01-ft02, pf01-pf02, pd01-pd02,
    # sn01-sn02, pp01-pp02, rv01-rv02, gc05-gc06, df01-df02,
    # mm01-mm02).
    # Phase 11 added 42 more (sp01-sp02, tt01-tt02, ds01-ds02,
    # ra01-ra02, rp01-rp02, sa01-sa02, qp01-qp02, ta01-ta02,
    # ca01-ca02, cf01-cf02, vc01-vc02, vb01-vb02, mo01-mo02,
    # rg01-rg02, db01-db02, ps01-ps02, cu01-cu02, pb01-pb02,
    # ci01-ci02, em01-em02, pw01-pw02).
    assert len(prompts) == 1469
    by_id = {p["id"]: p for p in prompts}
    assert NEW_PHASE7_IDS <= set(by_id), NEW_PHASE7_IDS - set(by_id)
    texts = [" ".join(p["prompt"].split()).lower() for p in prompts]
    for pid in NEW_PHASE7_IDS:
        text = " ".join(by_id[pid]["prompt"].split()).lower()
        assert texts.count(text) == 1, pid
    for pid in NEW_PHASE7_IDS:
        assert not by_id[pid].get("llm_fallback"), pid


def test_new_prompts_all_pass_end_to_end(tmp_path, monkeypatch) -> None:
    """Every new prompt passes through the real Assistant (no LLM).

    Agent-loop prompts run through AgentLoop like the runner does.
    The ask-path prompts reach a handler that asks a follow-up
    question: stdin is EOF here, as in the benchmark runs, so the
    handler says "went wrong" after asking — the asked question
    itself is the reply that scores. rw51 runs after an exam is
    set (as in the benchmark file order, where rw08 precedes it),
    so the real countdown path is exercised.
    """
    prompts = _load_prompts()
    new = [p for p in prompts if p["id"] in NEW_PHASE7_IDS]
    assert len(new) == 24
    made, said = _assistant(tmp_path, monkeypatch)
    monkeypatch.setattr(webbrowser, "open", lambda url: True)
    monkeypatch.setattr("builtins.input", _raise_eof)
    failures = []
    for p in new:
        if p["id"] == "rw51":
            made.handle("exam on 15 january")
        before = len(said)
        if p.get("agent_loop"):
            loop = AgentLoop(ctx=made, store=made.store,
                             pin_session=getattr(
                                 made, "pin_session", None),
                             pin_configured=getattr(
                                 made, "pin_configured", False))
            run = loop.run(p["prompt"])
            reply = "\n".join(run.replies)
            passed, detail = score_reply(p, reply)
            if run.status != "done":
                passed = False
                detail = f"agent_loop status={run.status} | {detail}"
        else:
            made.handle(p["prompt"])
            reply = "\n".join(said[before:])
            passed, detail = score_reply(p, reply)
        if not passed:
            failures.append((p["id"], p["prompt"], reply, detail))
    assert not failures, failures


def _raise_eof(prompt: str = "") -> str:
    """stdin is EOF (benchmark runs redirect stdin from /dev/null)."""
    raise EOFError("EOF when reading a line")
