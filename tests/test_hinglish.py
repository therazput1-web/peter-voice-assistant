"""Hinglish / code-mixing understanding (Phase 2, A2.10)."""

from peter.assistant import Assistant
from peter.config import Config
from peter.hinglish import detect, mixed_intent, normalize


def test_normalize_mixed_verb_phrases() -> None:
    assert normalize("time batao") == "time"
    assert normalize("joke sunao") == "tell me a joke"
    assert normalize("mausam kaisa hai") == "weather"
    assert normalize("mera naam kya hai") == "what is my name"
    assert normalize("mera kharcha kitna hua") == "how much have i spent"
    assert normalize("alarm lagao 7 baje") == "set alarm 7 o'clock"


def test_normalize_number_words() -> None:
    assert normalize("paanch minute ka timer lagao") == "5 minute ka set timer"
    assert normalize("timer paanch minute") == "timer 5 minute"
    assert normalize("saat baje alarm") == "7 o'clock alarm"


def test_normalize_pure_english_unchanged() -> None:
    assert normalize("what is the time") == "what is the time"
    assert normalize("tell me a joke") == "tell me a joke"


def test_normalize_empty() -> None:
    assert normalize("") == ""
    assert normalize("   ") == ""


def test_detect_mixed() -> None:
    assert detect("time batao") == "mixed"
    assert detect("weather kaisa hai Delhi ka") == "mixed"
    assert detect("mera expense kitna hua") == "mixed"
    assert detect("timer paanch minute") == "mixed"
    # Pure Roman Hindi (no English word in it) is "hi", not mixed.
    assert detect("mera kharcha kitna hua") == "hi"


def test_detect_english_and_hindi() -> None:
    assert detect("what is the time") == "en"
    assert detect("samay kya hai") == "hi"
    assert detect("ka haal ba") == "bho"


def test_mixed_intent_only_for_mixed() -> None:
    assert mixed_intent("time batao") == "time"
    assert mixed_intent("what is the time") is None
    assert mixed_intent("samay kya hai") is None  # pure Hindi, not mixed


def test_normalize_joke_and_date_regression() -> None:
    # 30 Nov 2026 regression (b24/b25): "mujhe" mapped to "me" while
    # "hasao" and "tareekh" had no mapping at all, so the hybrids
    # ("me hasao", "today ki tareekh tell") matched no tool and fell
    # through to the LLM / a wrong suggestion. The intent words need
    # their own mappings, like "joke sunao" already had.
    assert normalize("mujhe hasao") == "tell me a joke"
    assert normalize("hasao") == "tell me a joke"
    assert normalize("mujhe hansao") == "tell me a joke"
    assert normalize("aaj ki tareekh batao") == "today ki date tell"
    assert normalize("tareekh kya hai") == "date what"
    assert normalize("paanch plus teen kitna hai") == "5 plus 3 how much"


def test_regression_mujhe_hasao_tells_joke_locally(tmp_path, capsys) -> None:
    """b25: "mujhe hasao" must tell a joke locally — no suggestion,
    no LLM fallback, no "did not understand"."""
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    assistant.handle("mujhe hasao")
    out = capsys.readouterr().out.lower()
    assert assistant._last_route.tool is not None
    assert assistant._last_route.tool.name == "joke"
    assert "did you mean" not in out
    assert "from on-device ai" not in out
    assert "did not understand" not in out


def test_regression_aaj_ki_tareekh_batao_gives_date(tmp_path, capsys) -> None:
    """b24: "aaj ki tareekh batao" must give the date locally."""
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    assistant.handle("aaj ki tareekh batao")
    out = capsys.readouterr().out.lower()
    assert assistant._last_route.tool is not None
    assert assistant._last_route.tool.name == "date"
    assert "did you mean" not in out
    assert "from on-device ai" not in out


def test_regression_paanch_plus_teen_is_eight(tmp_path, capsys) -> None:
    """b26: the spoken sum must reach the calculator (8), not a
    "did you mean" suggestion."""
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    assistant.handle("paanch plus teen kitna hai")
    out = capsys.readouterr().out.lower()
    assert "did you mean" not in out
    assert "8" in out


def test_is_arithmetic_tolerates_question_tail(tmp_path) -> None:
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    assert assistant._is_arithmetic("5 plus 3 how much") is True
    assert assistant._is_arithmetic("5 plus 3") is True
    # Trailing-only strip: these must NOT become arithmetic.
    assert assistant._is_arithmetic("how much have i spent") is False
    assert assistant._is_arithmetic("how many words") is False


def test_do_is_not_a_number_in_english() -> None:
    # "do" is the Hindi 2 AND the English auxiliary: only the Hindi
    # reading maps it. A regression here broke every "do" question.
    assert normalize("what do you remember") == "what do you remember"
    assert normalize("what can you do") == "what can you do"
    assert normalize("do minute ka timer lagao") == "2 minute ka set timer"


def test_normalize_devanagari_commands() -> None:
    # Phase 4 (V3.6): on-device STT transcribes Hindi in Devanagari.
    # These must route exactly like their Roman forms.
    assert normalize("समय क्या है") == "time"
    assert normalize("आज का मौसम कैसा है") == "today weather"
    assert normalize("मुझे एक टाइमर लगाना है") == "me 1 set timer"
    assert normalize("मेरा होमवर्क याद दिलाना") == "my homework remember"
    assert normalize("कल मेरी परीक्षा है") == "tomorrow my exam"


def test_normalize_devanagari_words() -> None:
    assert normalize("समय बताओ") == "time"
    assert normalize("मौसम बताओ") == "weather"
    assert normalize("मुझे हंसाओ") == "tell me a joke"
    assert normalize("पाँच मिनट का टाइमर लगाओ") == "5 minute set timer"


def test_detect_devanagari() -> None:
    assert detect("समय क्या है") == "hi"
    assert detect("रउरा कइसे बानी") == "bho"
    assert detect("आज का मौसम कैसा है") == "hi"


def test_devanagari_time_question_is_answered(tmp_path) -> None:
    # The Phase 4 integration gap: a Devanagari "what time is it"
    # used to fall through to the LLM, which answered nonsense.
    # The legacy handler must answer it like the English form.
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    said: list[str] = []
    assistant.say = said.append  # type: ignore[method-assign]
    assistant.handle("समय क्या है")
    assert said, "no reply at all"
    # Answered as a time (Hindi "बजे" or the English clock reading),
    # not punted to the LLM.
    assert "बजे" in said[0] or "PM" in said[0] or "AM" in said[0]
    assert "ऑन-डिवाइस AI" not in said[0]
