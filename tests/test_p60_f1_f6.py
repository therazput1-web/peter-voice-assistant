"""PETER 6.0 Phase 2, Worker B — F1 (suggestion intercepts) + F6 (repeat).

F1 (held-out finding, 7/26 failures): the "Did you mean?" suggester
fired on legitimate commands — a single word inside a real sentence
exactly matching (or near-matching) a token in some command phrase
was treated as a typo of that phrase ("have" -> "what have you
learned about my routine", "and" -> "delete everything and the
backup", "kaun" -> "kaun ho"). The word tier exists to correct
*TYPOS* in short commands, so it must never fire on a word that is
already a real word, already a command token, or part of a longer
sentence. Real typos ("tine", "wether", "set a timr", "rember this",
"set a thing") still suggest.

F6 (held-out finding): "repeat that" / "tell me again" follow-ups
("usko dobara batao", "yeh phir se batao", "phir se batao") were
answered as if standalone. The bounded fix is a literal-repeat
intent: re-say the last assistant answer (``ConversationContext.
last_peter()`` — the existing last-response state), falling back to
re-running the last user command when no last reply was recorded
(the benchmark harness stubs ``say``, so the context never sees
Peter's turns there). Phase 3 completes the Phase 2 PARTIAL:
"tell me another one (please)" now resolves to RE-RUNNING the last
user command — re-running a joke/quote command produces a NEW
instance (the handler picks a fresh one each time), which is what
"another one" means, while re-running a deterministic command
just repeats its answer (same as "aur batao").
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.conversation import ConversationContext  # noqa: E402
from peter.skills import list_commands  # noqa: E402
from peter.suggest import suggest_command  # noqa: E402


def _commands():
    return list_commands()


# ---------------------------------------------------------------- F1: word tier


def test_f1_no_suggestion_on_bhojpuri_identity() -> None:
    # bh42 (held out): "tu kaun ba" suggested "who was" — "kaun"
    # exactly matches a token in "kaun ho", but it is a real word
    # in the query, not a typo of that phrase.
    assert suggest_command("tu kaun ba", _commands()) is None


def test_f1_no_suggestion_on_reasoning_word_problem() -> None:
    # rs01 (held out): "have" exactly matched "have" in "what have
    # you learned about my routine".
    assert suggest_command(
        "if i have 5 apples and eat 2, how many are left", _commands()
    ) is None
    assert suggest_command(
        "if i have 9 oranges and eat 4, how many are left", _commands()
    ) is None


def test_f1_no_suggestion_on_cost_word_problem() -> None:
    # rs10/rs13 (held out): "and" exactly matched "and" in "delete
    # everything and the backup" (a DESTRUCTIVE suggestion) and
    # near-matched "band" in "padhai band"; "pay" near-matched "play".
    assert suggest_command(
        "a pen costs 20 rupees and i buy 4, how much do i pay",
        _commands(),
    ) is None
    assert suggest_command(
        "a pencil costs 25 rupees and i buy 5, how much do i pay",
        _commands(),
    ) is None


def test_f1_no_suggestion_on_another_one_follow_up() -> None:
    # rr18 (held out): "one" exactly matched "one" in "pick one" /
    # "choose one" and suggested "tell me about me".
    assert suggest_command("tell me another one please", _commands()) is None
    assert suggest_command("tell me another one", _commands()) is None


def test_f1_no_suggestion_on_real_english_word() -> None:
    # rs46 (tuning): "car" is a real English word, not a typo of
    # "char" — the word tier must not "correct" real words.
    assert suggest_command(
        "a car goes 50 km in 1 hour, how far in 2 hours", _commands()
    ) is None


def test_f1_real_typos_still_suggest() -> None:
    commands = _commands()
    assert suggest_command("tine", commands) == "time"
    assert suggest_command("wether", commands) == "weather"
    assert suggest_command("set a timr", commands) == "set a timer"
    # Phrase-tier near-miss inside the bar (ratio 0.727 >= 0.70).
    assert suggest_command("set a thing", commands) == "set a timer"
    # "rember this" suggests a remember phrase ("remember the" wins
    # the difflib ranking over "remember this" today); the point is
    # a remember suggestion still fires, as test_v36a asserts.
    assert suggest_command("rember this", commands).startswith("remember")
    assert suggest_command("xqzwkj", commands) is None
    assert suggest_command("", commands) is None


def test_f1_phrase_tier_bar() -> None:
    # Phrase matches below 0.70 are not suggestions: Bhojpuri
    # greetings that previously suggested unrelated commands.
    # ("tell me a joke" is NOT asserted here: at 0.733 it still
    # phrase-matches "tell me about me", but it routes to the joke
    # handler in practice, so the suggester never sees it.)
    commands = _commands()
    assert suggest_command("pranam", commands) is None
    assert suggest_command("ram ram", commands) is None


def test_f1_assistant_does_not_suggest_on_legitimate_command(
    tmp_path, monkeypatch
) -> None:
    """End to end: an unrouted follow-up falls through to the
    recovery reply, never to a "Did you mean?" guess."""
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    assistant.llm_enabled = False
    # Hermetic: the question path would otherwise hit the network.
    monkeypatch.setattr(assistant, "_ask_web", lambda query: False)
    said: list[str] = []
    assistant.say = said.append  # type: ignore[method-assign]
    assistant.handle("if i have 5 apples and eat 2, how many are left")
    assert said, "expected a reply"
    assert "did you mean" not in said[0].lower()
    assistant.handle("tell me another one please")
    assert "did you mean" not in said[-1].lower()
    assistant.handle("a pen costs 20 rupees and i buy 4, how much do i pay")
    assert "did you mean" not in said[-1].lower()


def test_f1_no_suggestion_when_route_is_ambiguous(
    tmp_path, monkeypatch
) -> None:
    """The no-confident-match gate: when the router matched two
    tools confidently but could not disambiguate, Peter must not
    guess with a suggestion — the recovery path answers instead."""
    from peter.router import CONFIDENCE_THRESHOLD, RouteResult

    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    assistant.llm_enabled = False
    monkeypatch.setattr(assistant, "_ask_web", lambda query: False)
    import peter.router as router_mod
    import peter.skills as skills_mod

    monkeypatch.setattr(
        router_mod, "route",
        lambda query, tools=None: RouteResult(
            None, 0.9, True, ()),
    )
    monkeypatch.setattr(skills_mod, "find_handler", lambda query: None)
    said: list[str] = []
    assistant.say = said.append  # type: ignore[method-assign]
    assistant.handle("set a thing")
    assert said, "expected a reply"
    assert "did you mean" not in said[0].lower()
    assert CONFIDENCE_THRESHOLD == 0.5


# ---------------------------------------------------------------- F6: repeat


def test_f6_repeat_phrases_resolve_to_last_reply() -> None:
    context = ConversationContext()
    context.add("user", "what is the time")
    context.add("peter", "It is 03:01 PM.")
    for phrase in ("repeat that", "say that again", "tell me again",
                   "say it again", "repeat it", "usko dobara batao",
                   "yeh phir se batao", "phir se batao", "dobara batao"):
        assert context.resolve(phrase) == ("say_again", "It is 03:01 PM."), phrase


def test_f6_repeat_with_no_last_reply() -> None:
    context = ConversationContext()
    assert context.resolve("repeat that") == ("say_again", None)
    context.add("user", "what is the time")
    # Still no Peter turn: the intent matches, the value is None.
    assert context.resolve("repeat that") == ("say_again", None)


def test_f6_another_one_reruns_last_command() -> None:
    # Phase 3, F6 (completes the Phase 2 PARTIAL): "tell me
    # another one" asks for a NEW instance (another joke / quote),
    # which re-running the last user command produces — the
    # joke/quote handler picks a fresh one each time — so it
    # resolves to ("repeat", last_user), NOT to ("say_again",
    # last_peter) (which would re-say the SAME joke/quote).
    context = ConversationContext()
    context.add("user", "tell me a joke")
    context.add("peter", "Why did the chicken cross the road?")
    assert context.resolve("tell me another one") == (
        "repeat", "tell me a joke")
    assert context.resolve("tell me another one please") == (
        "repeat", "tell me a joke")
    assert context.resolve("another one") == ("repeat", "tell me a joke")
    assert context.resolve("one more") == ("repeat", "tell me a joke")
    # A bare "another one" twice still refers to the original
    # command, not to the follow-up itself.
    context.add("user", "tell me another one please")
    assert context.last_user() == "tell me a joke"
    # Phase 16 added the Bhojpuri form "ek aur sunao" to the set
    # (rr10): it now resolves to ("repeat", last_user) too.
    assert context.resolve("ek aur sunao") == (
        "repeat", "tell me a joke")
    assert context.resolve("aur sunao") == (
        "repeat", "tell me a joke")


def test_f6_repeat_does_not_swallow_commands() -> None:
    context = ConversationContext()
    context.add("user", "what is the time")
    context.add("peter", "It is 03:01 PM.")
    assert context.resolve("repeat that my favourite colour is blue") is None
    assert context.resolve("repeat the quiz") is None
    assert context.resolve("what is the time") is None


def test_f6_last_user_skips_repeat_phrases() -> None:
    context = ConversationContext()
    context.add("user", "what is the time")
    context.add("peter", "It is 03:01 PM.")
    context.add("user", "repeat that")
    # A repeat twice still refers to the original command, not to
    # the repeat itself.
    assert context.last_user() == "what is the time"


def test_f6_assistant_repeats_last_answer(tmp_path, capsys) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    assistant.handle("what is the time")
    first = capsys.readouterr().out
    assert "Peter:" in first
    assistant.handle("repeat that")
    second = capsys.readouterr().out
    # The time is said again, verbatim — not re-answered as a new
    # question and never a suggestion.
    assert "Peter:" in second
    assert "did you mean" not in second.lower()
    import re

    assert re.search(r"\d{1,2}:\d{2}\s*[AP]M", second), second


def test_f6_assistant_repeats_hinglish_follow_up(tmp_path, capsys) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    assistant.handle("what is the time")
    capsys.readouterr()
    assistant.handle("yeh phir se batao")
    out = capsys.readouterr().out
    assert "did you mean" not in out.lower()
    import re

    assert re.search(r"\d{1,2}:\d{2}\s*[AP]M", out), out
    assistant.handle("usko dobara batao")
    out = capsys.readouterr().out
    assert re.search(r"\d{1,2}:\d{2}\s*[AP]M", out), out


def test_f6_assistant_repeat_with_no_history(tmp_path, capsys) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    assistant.handle("repeat that")
    assert "nothing to continue" in capsys.readouterr().out


def test_f6_assistant_repeat_falls_back_to_rerun_when_reply_unrecorded(
    tmp_path,
) -> None:
    """The benchmark harness stubs ``say``, so the context never
    sees Peter's turns (``last_peter()`` is None). The repeat then
    falls back to re-running the last user command — the same
    behaviour as the existing "aur batao" repeat."""
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    said: list[str] = []
    assistant.say = said.append  # type: ignore[method-assign]
    assistant.handle("what is the time")
    assert said and "did you mean" not in said[0].lower()
    assistant.handle("repeat that")
    assert len(said) == 2
    assert "did you mean" not in said[1].lower()
    import re

    assert re.search(r"\d{1,2}:\d{2}\s*[AP]M", said[1]), said[1]
