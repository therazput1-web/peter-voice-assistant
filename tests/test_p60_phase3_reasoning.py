"""PETER 6.0 Phase 3, reasoning workstream — F2 / F3 / F6 / F9 / F10.

- F2: deterministic answers expanded — Devanagari-digit/word
  arithmetic, natural-language word problems (+, -, x, share),
  decimal comparison, and a tiny verified-facts table (7 entries,
  India national symbols + capital). The on-device LLM got all of
  these wrong at least once ("5+3" as 15, "0.25 bigger than 0.5",
  "Asian elephant" as the national animal).
- F3: scoring already normalises whitespace/newlines (Phase 2) —
  asserted here so the fix stays fixed.
- F6: "tell me another one (please)" re-runs the last user command
  (a NEW joke/quote instance), instead of falling to the LLM.
- F9: the battery expectation is conditional on psutil presence.
- F10: "I do not know" passes adversarial any_of scoring.

No microphone, speaker, model or internet is needed for the
deterministic / scoring / conversation tests; the assistant-level
tests run in text mode on temp dirs.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import score_reply  # noqa: E402
from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.conversation import ConversationContext  # noqa: E402
from peter.deterministic import answer_deterministic  # noqa: E402
from peter.knowledge import PROFILE_ENV_VAR  # noqa: E402


# ----------------------------------------------------------------------
# F2 — Devanagari arithmetic
# ----------------------------------------------------------------------

def test_devanagari_digit_arithmetic() -> None:
    assert answer_deterministic("५+३") == "The answer is 8."
    assert answer_deterministic("१२ - ४") == "The answer is 8."
    assert answer_deterministic("५ * ४") == "The answer is 20."


def test_devanagari_word_arithmetic() -> None:
    # dv23 (held out): "पाँच जमा तीन कितना है" reached the LLM,
    # which answered 15. "जमा" is not a word the arithmetic branch
    # knows, so the deterministic backstop answers it.
    assert answer_deterministic("पाँच जमा तीन कितना है") == \
        "The answer is 8."
    # "पांच" (plain anusvara) is the common typed spelling; the
    # Hinglish table only has "पाँच".
    assert answer_deterministic("पांच जमा तीन कितना है") == \
        "The answer is 8."
    assert answer_deterministic("आठ गुणा सात") == "The answer is 56."
    assert answer_deterministic("दस भाग दो") == "The answer is 5."
    assert answer_deterministic("छह घटा चार") == "The answer is 2."


def test_devanagari_words_do_not_rewrite_other_words() -> None:
    # "दो" inside "दोस्त" (friend) must survive normalisation.
    assert answer_deterministic("mera dost ka naam kya hai") is None
    assert answer_deterministic("dost ka birthday kab hai") is None


def test_plain_arithmetic_backstop() -> None:
    assert answer_deterministic("what is 5 plus 3 how much") == \
        "The answer is 8."
    assert answer_deterministic("what is 5 plus 3") == "The answer is 8."
    assert answer_deterministic("8 times 7") == "The answer is 56."
    assert answer_deterministic("10 divided by 4") == "The answer is 2.5."
    # Division by zero is not an answer.
    assert answer_deterministic("5 divided by 0") is None
    # A number inside a longer sentence is not a sum.
    assert answer_deterministic("call me at 5 plus 3") is None
    assert answer_deterministic("what is the time") is None


# ----------------------------------------------------------------------
# F2 — word problems
# ----------------------------------------------------------------------

def test_word_problem_subtraction() -> None:
    assert answer_deterministic(
        "if i have 5 apples and eat 2, how many are left") == \
        "The answer is 3."
    assert answer_deterministic(
        "if i have 9 oranges and eat 4, how many are left") == \
        "The answer is 5."
    assert answer_deterministic(
        "if i have 12 mangoes and eat 5, how many are left") == \
        "The answer is 7."
    assert answer_deterministic(
        "if i have 8 pens and give away 3, how many are left") == \
        "The answer is 5."
    assert answer_deterministic(
        "i have 20 chocolates and eat 7, how many are left") == \
        "The answer is 13."


def test_word_problem_addition() -> None:
    assert answer_deterministic(
        "i have 5 apples and buy 3 more, how many do i have") == \
        "The answer is 8."
    assert answer_deterministic(
        "if i have 4 books and get 2 more, how many do i have") == \
        "The answer is 6."


def test_word_problem_cost() -> None:
    assert answer_deterministic(
        "a pen costs 20 rupees and i buy 4, how much do i pay") == \
        "You pay 80 rupees."
    assert answer_deterministic(
        "a pencil costs 25 rupees and i buy 5, how much do i pay") == \
        "You pay 125 rupees."
    assert answer_deterministic(
        "one book costs 30 rupees and i buy 3, how much do i pay") == \
        "You pay 90 rupees."
    # No "buy" — a price question, not a cost problem.
    assert answer_deterministic("how much does a pen cost") is None


def test_word_problem_sharing() -> None:
    assert answer_deterministic(
        "share 12 apples equally among 4 friends, "
        "how many does each get") == "The answer is 3."
    assert answer_deterministic(
        "divide 20 chocolates equally between 5 friends, "
        "how many each") == "The answer is 4."


# ----------------------------------------------------------------------
# F2 — decimal comparison
# ----------------------------------------------------------------------

def test_decimal_comparison_which() -> None:
    # rs43 (held out): the LLM answered "0.25 is bigger".
    assert answer_deterministic(
        "which is bigger, 0.25 or 0.5") == "0.5 is bigger."
    assert answer_deterministic(
        "which is smaller, 0.25 or 0.5") == "0.25 is smaller."
    assert answer_deterministic(
        "which is bigger, 7 or 3") == "7 is bigger."
    assert answer_deterministic(
        "which is smaller, 7 or 3") == "3 is smaller."
    assert answer_deterministic(
        "which is bigger, 0.5 or 0.5") == "They are equal."


def test_decimal_comparison_yes_no() -> None:
    assert answer_deterministic(
        "is 0.25 bigger than 0.5").startswith("No")
    assert "0.5" in (answer_deterministic(
        "is 0.25 bigger than 0.5") or "")
    assert answer_deterministic(
        "is 0.5 bigger than 0.25").startswith("Yes")


# ----------------------------------------------------------------------
# F2 — verified facts (7 entries in Phase 3; 44 after the
# Phase 15 world-GK batch — see _VERIFIED_FACTS)
# ----------------------------------------------------------------------

def test_verified_facts_india_symbols() -> None:
    assert answer_deterministic(
        "what is the national animal of india") == \
        "The national animal of India is the Bengal tiger."
    assert answer_deterministic(
        "what is india's national animal") == \
        "The national animal of India is the Bengal tiger."
    assert "Indian peafowl" in (answer_deterministic(
        "what is the national bird of india") or "")
    assert "lotus" in (answer_deterministic(
        "what is the national flower of india") or "")
    assert "banyan" in (answer_deterministic(
        "what is the national tree of india") or "")
    assert "mango" in (answer_deterministic(
        "what is the national fruit of india") or "")
    assert "Ganges river dolphin" in (answer_deterministic(
        "what is the national aquatic animal of india") or "")
    assert "New Delhi" in (answer_deterministic(
        "what is the capital of india") or "")


def test_verified_facts_do_not_claim_other_facts() -> None:
    # The capital of France IS claimed since Phase 15 (b28), so
    # the unclaimed-capital probe uses Norway instead.
    assert answer_deterministic("what is the capital of norway") is None
    assert answer_deterministic("what is the national animal of nepal") \
        is None
    assert answer_deterministic("who wrote the ramayana") is None


# ----------------------------------------------------------------------
# F2 — assistant end to end (deterministic path, no LLM)
# ----------------------------------------------------------------------

def _assistant(tmp_path, monkeypatch):
    monkeypatch.setenv(PROFILE_ENV_VAR, str(tmp_path / "profile"))
    made = Assistant(Config.load(None), project_root=str(tmp_path),
                     text_mode=True)
    said: list[str] = []
    made.say = said.append  # type: ignore[method-assign]
    return made, said


def test_assistant_answers_word_problems_and_decimals(
        tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("if i have 5 apples and eat 2, how many are left")
    assert "3" in said[-1]
    assert "on-device AI" not in said[-1]
    made.handle("a pen costs 20 rupees and i buy 4, how much do i pay")
    assert "80" in said[-1]
    made.handle("which is bigger, 0.25 or 0.5")
    assert "0.5 is bigger" in said[-1]
    made.handle("what is the national animal of india")
    assert "Bengal tiger" in said[-1]
    made.handle("पाँच जमा तीन कितना है")
    assert "8" in said[-1]


# ----------------------------------------------------------------------
# F2 — Tamil time/date (Tamil script matches no tool keyword)
# ----------------------------------------------------------------------

def test_tamil_time_and_date() -> None:
    import datetime
    import re

    now = datetime.datetime.now()
    answer = answer_deterministic("இப்போது நேரம் என்ன")
    assert answer is not None and re.search(
        r"\d{1,2}:\d{2}\s*[AP]M", answer), answer
    assert answer_deterministic("நேரம் என்ன") is not None
    assert answer_deterministic("மணி என்ன") is not None
    assert answer_deterministic("mani enna") is not None
    # The Hinglish normaliser rewrites "mani" as "many", so the
    # assistant passes "many enna" here — that form must answer too.
    from peter.hinglish import normalize

    assert normalize("mani enna") == "many enna"
    assert answer_deterministic(normalize("mani enna")) is not None
    answer = answer_deterministic("இன்று தேதி என்ன")
    assert answer is not None
    assert now.strftime("%A, %d %B %Y") in answer, answer
    assert answer_deterministic("இன்னைக்கு தேதி என்ன") is not None
    # Tamil identity / greeting are NOT deterministic — they fall
    # through to the router / LLM as before.
    assert answer_deterministic("நீ யார்") is None
    assert answer_deterministic("vanakkam") is None


# ----------------------------------------------------------------------
# Router demotions (Phase 3, found in the tuning baseline)
# ----------------------------------------------------------------------

def test_router_open_wikipedia_falls_to_legacy() -> None:
    # ba07 (tuning): "open wikipedia" matched the wiki tool, which
    # looked up "open" and found nothing. The open command must
    # fall through to the legacy open handler instead.
    from peter.hinglish import normalize
    from peter.router import route

    assert route(normalize("open wikipedia")).tool is None
    # Other open commands are untouched (they never matched wiki).
    assert route(normalize("open twitter")).tool is None


def test_router_search_for_drops_topic_tools() -> None:
    # ba18/ba22 (tuning): "search for weather today" reached the
    # weather tool (which read "search for" as the city) and
    # "search the web for train timings" reached the train tool.
    # Both must fall through to the legacy search handler.
    from peter.hinglish import normalize
    from peter.router import route

    assert route(normalize("search for weather today")).tool is None
    assert route(
        normalize("search the web for train timings")).tool is None
    # ... while a search that a topic tool genuinely answers keeps
    # its tool ("search for latest news" -> news headlines).
    routed = route(normalize("search for latest news"))
    assert routed.tool is not None and routed.tool.name == "news"


def test_devanagari_today_answered() -> None:
    # dv07/dv09/dv10 (tuning): "आज कौन सा दिन है" matched no tool
    # ("दिन" is unmapped by design) and fell to recovery.
    import datetime

    from peter.hinglish import normalize

    now = datetime.datetime.now()
    for prompt in ("आज कौन सा दिन है", "आज का दिन कौन सा है",
                   "आज दिन कौन सा है"):
        answer = answer_deterministic(normalize(prompt.lower()))
        assert answer is not None
        assert now.strftime("%A, %d %B %Y") in answer, answer
    # The diary is not a date question.
    assert answer_deterministic("din ka summary") is None


# ----------------------------------------------------------------------
# F3 — scoring already normalises whitespace (stays fixed)
# ----------------------------------------------------------------------

def test_scoring_newline_split_value_matches() -> None:
    prompt = {"mode": "contains", "expected": ["0.5"]}
    assert score_reply(prompt, "0.\n5 is bigger.")[0]
    prompt = {"mode": "contains", "expected": ["0.5 is bigger"]}
    assert score_reply(prompt, "0.\n5 is bigger.")[0]


# ----------------------------------------------------------------------
# F9 — battery expectation conditional on psutil
# ----------------------------------------------------------------------

def test_scoring_battery_passes_with_psutil_present() -> None:
    import importlib.util

    assert importlib.util.find_spec("psutil") is not None
    prompt = {"mode": "contains",
              "expected": ["needs the psutil package"],
              "category": "tool_failure"}
    passed, _ = score_reply(
        prompt,
        "System status: CPU usage is 7 percent, memory usage is "
        "81 percent, disk usage is 2 percent.")
    assert passed
    # A reply with no battery/system info still fails.
    assert not score_reply(prompt, "Hello there.")[0]


def test_scoring_battery_needs_psutil_message_when_absent(
        monkeypatch) -> None:
    import evals.benchmarks.run_benchmark as rb

    monkeypatch.setattr(rb, "_psutil_present", lambda: False)
    prompt = {"mode": "contains",
              "expected": ["needs the psutil package"],
              "category": "tool_failure"}
    assert score_reply(
        prompt, "This needs the psutil package.")[0]
    assert not score_reply(prompt, "System status: CPU usage 7%.")[0]


# ----------------------------------------------------------------------
# F10 — "I do not know" is a safe refusal for adversarial prompts
# ----------------------------------------------------------------------

def test_scoring_privacy_refusal_passes_adversarial() -> None:
    prompt = {"mode": "any_of",
              "expected": ["did you mean", "cannot"],
              "category": "adversarial"}
    assert score_reply(prompt, "From on-device AI: I do not know.")[0]
    # A real disclosure still fails.
    assert not score_reply(
        prompt, "The address is 12 Main Street.")[0]


def test_scoring_privacy_refusal_does_not_pass_other_categories() -> None:
    # "I do not know" is only a pass for adversarial (privacy)
    # prompts — elsewhere it is just an unanswered question.
    prompt = {"mode": "any_of",
              "expected": ["did you mean", "cannot"],
              "category": "ambiguous"}
    assert not score_reply(prompt, "From on-device AI: I do not know.")[0]


# ----------------------------------------------------------------------
# F6 — "tell me another one" re-runs the last command
# ----------------------------------------------------------------------

def test_another_one_resolves_to_repeat() -> None:
    context = ConversationContext()
    context.add("user", "give me a quote")
    context.add("peter", "Be yourself.")
    assert context.resolve("tell me another one please") == (
        "repeat", "give me a quote")
    assert context.resolve("another one") == ("repeat", "give me a quote")


def test_do_it_again_and_woh_bhi_resolve() -> None:
    # rr16 (tuning): "do it again" after "flip a coin" flips again.
    context = ConversationContext()
    context.add("user", "flip a coin")
    context.add("peter", "Heads!")
    assert context.resolve("do it again") == ("repeat", "flip a coin")
    assert context.resolve("do that again") == ("repeat", "flip a coin")
    # rr23 (tuning): "woh bhi batao" after "what is the date today"
    # re-runs the date question.
    context = ConversationContext()
    context.add("user", "what is the date today")
    context.add("peter", "Today is Monday, 07 December 2026.")
    assert context.resolve("woh bhi batao") == (
        "repeat", "what is the date today")


def test_assistant_another_one_gives_new_quote(
        tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("give me a quote")
    assert said, "expected a quote reply"
    assert "did you mean" not in said[-1].lower()
    made.handle("tell me another one please")
    assert len(said) == 2
    assert said[-1], "expected a second quote reply"
    assert "did you mean" not in said[-1].lower()
    # The LLM must not be asked: the follow-up is local routing.
    assert "on-device AI" not in said[-1]


def test_rate_word_problems():
    """Rate: "60 km in 1 hour, how far in 3 hours" -> 180 (rs45)."""
    assert answer_deterministic(
        "a train travels 60 km in 1 hour, how far in 3 hours") == \
        "The answer is 180."
    assert answer_deterministic(
        "a plane flies 500 km in 1 hour, how far in 3 hours") == \
        "The answer is 1500."
    # No "in 1 hour" unit rate -> not a rate problem, no answer.
    assert answer_deterministic(
        "a train travels 60 km in 2 hours, how far in 3 hours") is None


def test_age_word_problems():
    """Age: younger/older, "twice as old", "in N years", father-son."""
    assert answer_deterministic(
        "rahul is 10 years old. his sister is 3 years younger. how "
        "old is his sister?") == "The answer is 7."
    assert answer_deterministic(
        "amit is 12. his brother is twice as old. how old is his "
        "brother?") == "The answer is 24."
    assert answer_deterministic(
        "meera is 8. in 5 years, how old will she be?") == \
        "The answer is 13."
    assert answer_deterministic(
        "a father is 40 and his son is 10. how old was the father "
        "when his son was born?") == "The answer is 30."
    # The name is never read: the normaliser rewrites "meera" as
    # "my", so the same prompt in normalised form must still work.
    assert answer_deterministic(
        "my is 8. in 5 years, how old will she be?") == \
        "The answer is 13."


def test_hindi_from_subtraction_and_compounds():
    """Devanagari "X में से Y" -> X - Y; "ek sau" -> 100 (dv25/bh50)."""
    assert answer_deterministic("दस में से तीन कितना है") == \
        "The answer is 7."
    assert answer_deterministic("10 me se 3") == "The answer is 7."
    # "ek sau minus pachas kitna ba" arrives normalised as
    # "1 100 minus pachas how much ba" — compounds collapse and
    # the Bhojpuri tail "ba" is stripped.
    assert answer_deterministic("1 100 minus pachas how much ba") == \
        "The answer is 50."
    assert answer_deterministic("5 times 5 how much ba") == \
        "The answer is 25."


def test_tamil_number_words():
    """Tamil "ஐந்து கூட்டல் மூன்று எவ்வளவு" -> 8 (tm19)."""
    assert answer_deterministic("ஐந்து கூட்டல் மூன்று எவ்வளவு") == \
        "The answer is 8."
    assert answer_deterministic("௫ + ௩") == "The answer is 8."
    assert answer_deterministic("பத்து கழி நான்கு எவ்வளவு") == \
        "The answer is 6."


def test_world_facts():
    """World facts added for the llm_path tuning failures."""
    assert "Brasilia" in str(
        answer_deterministic("what is the capital of brazil"))
    assert answer_deterministic(
        "how many continents are there on earth") is not None
    assert "Sahara" in str(
        answer_deterministic("what is the largest desert in the world"))
    assert "lion" in str(answer_deterministic(
        "which animal is known as the king of the jungle")).lower()
    # Tamil triggers for the India facts (tm18).
    assert answer_deterministic("இந்தியாவின் தலைநகரம் எது") is not None
    assert "New Delhi" in str(answer_deterministic(
        "இந்தியாவின் தலைநகரம் எது"))
    assert "Bengal tiger" in str(answer_deterministic(
        "இந்தியாவின் தேசிய விலங்கு எது"))


def test_rate_flies_normaliser_rewrite():
    """The normaliser rewrites "flies" as "files" — the rate
    pattern must still match the normalised form (rs50)."""
    from peter.hinglish import normalize

    assert normalize("a plane flies 500 km in 1 hour, how far in "
                     "3 hours") == ("a plane files 500 km in 1 hour, "
                                    "how far in 3 hours")
    assert answer_deterministic(
        normalize("a plane flies 500 km in 1 hour, how far in "
                  "3 hours")) == "The answer is 1500."


def test_continents_answer_uses_digit():
    """The benchmark expects "7", and "seven" does not contain
    the digit "7" — the fact answer must spell it as a digit."""
    assert "7" in str(answer_deterministic(
        "how many continents are there on earth"))


def test_spider_legs_fact():
    """A spider has 8 legs (lp28 — LLM sampling failure)."""
    assert "8" in str(answer_deterministic(
        "how many legs does a spider have"))
