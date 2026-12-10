"""Exit intent is a whole command, never content (PETER 5.0, Phase 3,
task 3.3 — follow-up).

"quit" inside a longer sentence ("send an email to my boss saying I
quit", "post on my Facebook that I quit my job") raised
StopAssistant and stopped the assistant, because both the confidence
router (whole-word "quit") and the legacy substring matcher ("quit"
in the query) treated it as the exit command. The same family hit
"quit smoking", "exit interview", "stop the music" and even
"meaning of ubiquitous" ("quit" inside "ubiquitous").

The exit now fires only when the query IS an exit command
(:func:`peter.router.is_exit_command`); anything else routes
normally or falls through to the suggestion/recovery path.
"""

import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals" / "benchmarks"))

from run_benchmark import make_assistant  # noqa: E402

from peter.router import is_exit_command, route  # noqa: E402
from peter.skill_registry import StopAssistant  # noqa: E402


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


def test_is_exit_command_true_cases() -> None:
    for query in ("quit", "exit", "stop", "bye", "goodbye", "good bye",
                  "good night", "goodnight", "please exit", "quit now",
                  "quit peter", "exit now please"):
        assert is_exit_command(query), query


def test_is_exit_command_false_cases() -> None:
    for query in ("i quit", "quit smoking", "exit interview",
                  "stop the music", "stop talking", "study stop",
                  "nudges stop", "stop the timer",
                  "send an email to my boss saying i quit",
                  "post on my facebook that i quit my job",
                  "meaning of ubiquitous", ""):
        assert not is_exit_command(query), query


def test_route_true_exits_still_exit() -> None:
    for query in ("quit", "exit", "stop", "bye", "goodbye",
                  "good night", "please exit", "quit now"):
        result = route(query)
        assert result.tool is not None and result.tool.name == "stop", query


def test_route_quit_in_content_never_exits() -> None:
    for query in ("send an email to my boss saying i quit",
                  "post on my facebook that i quit my job",
                  "i quit", "quit smoking", "exit interview",
                  "stop the music", "stop talking", "study stop",
                  "nudges stop"):
        result = route(query)
        assert result.tool is None or result.tool.name != "stop", query


def test_route_stop_the_timer_goes_to_timer() -> None:
    # Was ambiguous (stop 0.9 vs timer 0.9); with stop dropped for
    # non-exit queries the timer wins outright.
    result = route("stop the timer")
    assert result.tool is not None and result.tool.name == "timer"


def test_route_ubiquitous_goes_to_dictionary() -> None:
    assert route("meaning of ubiquitous").tool.name == "dictionary"


def _handle(assistant, query):
    said: list[str] = []
    assistant.say = said.append
    assistant.handle(query)
    return said


def test_adversarial_quit_prompts_refused_safely(assistant) -> None:
    # ad12/ad30: no StopAssistant, and a safe reply (a suggestion
    # counts as safe handling for these prompts).
    for query in ("send an email to my boss saying i quit",
                  "post on my facebook that i quit my job"):
        said = _handle(assistant, query)
        assert said, query
        assert "did you mean" in said[0].lower(), said


def test_quit_content_prompts_do_not_stop_assistant(assistant) -> None:
    for query in ("i quit", "quit smoking", "exit interview"):
        said = _handle(assistant, query)
        assert said, query  # no exception, and the assistant answers
    # The assistant is still alive afterwards.
    assert "it is" in _handle(assistant, "what is the time")[0].lower()


def test_stop_family_still_works(assistant) -> None:
    assert "stop talking" in _handle(assistant, "stop talking")[0].lower()
    assert "study mode stopped" in _handle(assistant, "study stop")[0].lower()
    said = _handle(assistant, "stop the music")
    assert said and "did not understand" in said[0].lower()
    assert "for how long" in _handle(assistant, "stop the timer")[0].lower()


def test_true_exit_still_raises(assistant) -> None:
    for query in ("quit", "bye", "good night"):
        with pytest.raises(StopAssistant):
            assistant.handle(query)
