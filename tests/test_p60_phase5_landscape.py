"""PETER 6.0 Phase 5, landscape workstream: spoken-reply shaping,
slow-turn acknowledgements, and the 2026 small-model catalog.

All three modules are new, stdlib-only, and offline. No registry,
PIN, or confirmation behaviour is touched.
"""

from __future__ import annotations

from peter.model_catalog_2026 import (
    VERIFIED_DATE,
    catalog,
    estimated_size_gb,
    fits_phone,
    recommend,
)
from peter.voice import acknowledge as ack
from peter.voice import spoken_reply as sr
from peter.voice.pipeline import VoicePipeline
from peter.voice.spoken_reply import shape_for_speech
from peter.voice.tts import TTSChunk


# --- strip_for_speech -------------------------------------------------

def test_strip_removes_markdown_and_keeps_words():
    assert sr.strip_for_speech("**Hello** *world*") == "Hello world"


def test_strip_drops_code_fence_keeps_inline_code_words():
    text = "Run this:\n```python\nprint(1)\n```\nthen `ls`."
    assert sr.strip_for_speech(text) == "Run this: then ls."


def test_strip_markdown_link_keeps_label_drops_url():
    assert sr.strip_for_speech("See [the docs](https://example.com/x).") == "See the docs."


def test_strip_drops_bare_url():
    assert sr.strip_for_speech("Open https://example.com now.") == "Open now."


def test_strip_removes_headings_list_markers_and_emoji():
    text = "# Title\n- one\n- two \U0001F600"
    assert sr.strip_for_speech(text) == "Title one two"


def test_strip_empty_stays_empty():
    assert sr.strip_for_speech("") == ""
    assert sr.strip_for_speech("   ") == ""


# --- shape_for_speech -------------------------------------------------

def test_short_reply_unchanged_not_truncated():
    shaped = sr.shape_for_speech("The time is 3 pm.", max_words=60)
    assert shaped.spoken == "The time is 3 pm."
    assert shaped.truncated is False
    assert shaped.words_spoken == shaped.words_full == 5


def test_long_reply_keeps_whole_sentences_and_flags_truncation():
    text = "First sentence here. Second sentence here. " + "Filler words. " * 20
    shaped = sr.shape_for_speech(text, max_words=7, lang="en")
    assert shaped.truncated is True
    assert shaped.spoken.startswith("First sentence here. Second sentence here.")
    assert shaped.spoken.endswith("Details are on screen.")
    assert "Filler" not in shaped.spoken
    assert shaped.full == sr.strip_for_speech(text)
    assert shaped.words_full > shaped.words_spoken


def test_truncation_note_is_hindi_by_default():
    text = "Pehla vakya. Doosra vakya. " + "Bharav shabd. " * 20
    shaped = sr.shape_for_speech(text, max_words=6)
    assert shaped.spoken.endswith("विवरण स्क्रीन पर है।")


def test_truncation_note_bhojpuri():
    text = "Pehla vakya. Doosra vakya. " + "Bharav shabd. " * 20
    shaped = sr.shape_for_speech(text, max_words=6, lang="bho")
    assert shaped.spoken.endswith("Details screen par ba.")


def test_devanagari_danda_is_a_sentence_boundary():
    text = "पहला वाक्य है। दूसरा वाक्य है। " + "भराव शब्द। " * 20
    shaped = sr.shape_for_speech(text, max_words=6, lang="hi")
    assert shaped.truncated is True
    assert shaped.spoken.startswith("पहला वाक्य है। दूसरा वाक्य है।")
    assert "भराव" not in shaped.spoken


def test_single_overlong_sentence_is_spoken_whole_not_garbled():
    text = " ".join(["word"] * 30) + "."
    shaped = sr.shape_for_speech(text, max_words=10, lang="en")
    assert shaped.truncated is True
    assert shaped.spoken.startswith("word word")
    assert shaped.spoken.endswith("Details are on screen.")


def test_shape_never_invents_words():
    text = "Alpha beta. Gamma delta. " + "Extra words here. " * 20
    shaped = sr.shape_for_speech(text, max_words=5, lang="en")
    allowed = set(sr.strip_for_speech(text).replace(".", "").split())
    allowed |= {"Details", "are", "on", "screen"}
    spoken_words = set(shaped.spoken.replace(".", "").split())
    assert spoken_words <= allowed


def test_shape_to_dict_round_trip():
    shaped = sr.shape_for_speech("Short.", max_words=60)
    d = shaped.to_dict()
    assert d["spoken"] == "Short." and d["truncated"] is False
    assert d["words_spoken"] == 1 and d["words_full"] == 1


# --- acknowledge ------------------------------------------------------

def test_first_acknowledgement_returns_a_phrase():
    phrase = ack.pick_acknowledgement("hi", now=100.0)
    assert phrase in ack.acknowledgements("hi")


def test_acknowledgement_within_cooldown_is_none():
    assert ack.pick_acknowledgement("hi", last_ack_at=100.0, now=110.0) is None


def test_acknowledgement_after_cooldown_returns():
    assert ack.pick_acknowledgement("hi", last_ack_at=100.0, now=131.0) is not None


def test_consecutive_acknowledgements_do_not_repeat_verbatim():
    first = ack.pick_acknowledgement("en", now=100.0)
    second = ack.pick_acknowledgement("en", last_ack=first, last_ack_at=100.0,
                                      now=200.0)
    assert second is not None and second != first


def test_acknowledgement_unknown_language_falls_back_to_english():
    assert ack.pick_acknowledgement("xx", now=100.0) in ack.acknowledgements("en")


def test_acknowledgement_phrases_are_short():
    for lang in ("en", "hi", "bho"):
        for phrase in ack.acknowledgements(lang):
            assert len(phrase.split()) <= 4


# --- model catalog 2026 -----------------------------------------------

def test_catalog_is_nonempty_and_all_rows_have_sources():
    rows = catalog()
    assert len(rows) >= 10
    for row in rows:
        assert row["name"] and row["params_b"] > 0
        assert row["license"]
        assert row["source"].startswith("https://")
        assert row["note"]


def test_catalog_verified_date_is_phase5():
    assert VERIFIED_DATE == "2026-12-08"


def test_catalog_copies_do_not_mutate_the_table():
    rows = catalog()
    rows[0]["name"] = "MUTATED"
    assert catalog()[0]["name"] != "MUTATED"


def test_estimated_size_uses_reported_size_when_present():
    qwen06 = next(m for m in catalog() if m["name"] == "Qwen3-0.6B")
    assert estimated_size_gb(qwen06) == 0.4


def test_estimated_size_falls_back_to_rule_of_thumb():
    gemma4 = next(m for m in catalog() if m["name"] == "Gemma 4 E2B")
    assert gemma4["size_gb"] is None
    assert estimated_size_gb(gemma4) == round(2.0 * 0.6, 2)


def test_fits_phone_6gb_admits_small_models_rejects_big_ones():
    rows = {m["name"]: m for m in catalog()}
    assert fits_phone(rows["Qwen3-0.6B"], 6.0) is True
    assert fits_phone(rows["Qwen3-1.7B"], 6.0) is True
    assert fits_phone(rows["SmolLM3-3B"], 6.0) is True
    assert fits_phone(rows["Qwen3-4B"], 6.0) is True
    assert fits_phone(rows["Qwen3.5-4B"], 6.0) is True  # 3.4 + 1.0 = 4.4 <= 6
    # On a 3 GB phone the 4B models no longer fit (2.6 + 1.0 > 3.0).
    assert fits_phone(rows["Qwen3-4B"], 3.0) is False
    assert fits_phone(rows["Qwen3-0.6B"], 3.0) is True


def test_recommend_6gb_balanced_picks_largest_fitting():
    best = recommend(6.0)
    assert best is not None
    assert fits_phone(best, 6.0) is True
    # The largest fitting model by size in this catalog.
    largest = max((m for m in catalog() if fits_phone(m, 6.0)),
                  key=estimated_size_gb)
    assert best["name"] == largest["name"]


def test_recommend_smallest_picks_qwen06_on_2gb_phone():
    assert recommend(2.0, prefer="smallest")["name"] == "Qwen3-0.6B"


def test_recommend_returns_none_when_nothing_fits():
    assert recommend(1.0) is None


# --- pipeline wiring (coordinator close-out, landscape §6.2 spoken half) ---

class _RecordingSpeaker:
    """Fake speaker that records the exact text passed to speak_streaming."""

    def __init__(self):
        self.texts: list[str] = []
        self.last_engine_used = "fake"

    def speak_streaming(self, text):
        self.texts.append(text)
        yield TTSChunk(text, b"RIFF", "fake", 1.0)


def _pipeline_with_answer(answer, lang="hi"):
    return VoicePipeline(answer=lambda q: answer, speaker=_RecordingSpeaker(),
                         lang=lang)


def test_pipeline_speaks_short_plain_reply_byte_identical():
    pipeline = _pipeline_with_answer("Samay subah ke nau baje hain.")
    turn = pipeline.handle_voice_text("समय क्या है")
    assert turn.reply == "Samay subah ke nau baje hain."
    assert pipeline.speaker.texts == ["Samay subah ke nau baje hain."]


def test_pipeline_speaks_lead_of_long_reply_text_reply_stays_full():
    sentences = [
        "Pehla vakya das shabdon ka ek udaharan hai yahan par diya.",
        "Dusra vakya bhi das shabdon ka ek udaharan hai yahan par.",
        "Teesra vakya bhi das shabdon ka ek udaharan hai yahan par.",
        "Chautha vakya bhi das shabdon ka ek udaharan hai yahan par.",
        "Paanchva vakya bhi das shabdon ka ek udaharan hai yahan par.",
        "Chhatha vakya bhi das shabdon ka ek udaharan hai yahan par.",
        "Saatva vakya bhi das shabdon ka ek udaharan hai yahan par.",
        "Aathva vakya bhi das shabdon ka ek udaharan hai yahan par.",
    ]
    full = " ".join(sentences)
    assert len(full.split()) == 88  # 8 sentences x 11 words
    pipeline = _pipeline_with_answer(full)
    turn = pipeline.handle_voice_text("समय क्या है")
    assert turn.reply == full
    spoken = " ".join(pipeline.speaker.texts)
    assert "विवरण स्क्रीन पर है।" in spoken
    assert "Chhatha vakya" not in spoken  # 6th sentence over the 60-word budget
    assert "Saatva vakya" not in spoken
    assert "Aathva vakya" not in spoken
    assert spoken.startswith("Pehla vakya")
    assert len(spoken.split()) <= 64  # 5 kept sentences (55) + 4-word note


def test_pipeline_strips_markdown_from_spoken_but_not_text_reply():
    reply = "See **this** at https://example.com/x for more."
    pipeline = _pipeline_with_answer(reply)
    turn = pipeline.handle_voice_text("समय क्या है")
    assert turn.reply == reply
    spoken = " ".join(pipeline.speaker.texts)
    assert "**" not in spoken
    assert "https://" not in spoken
    assert "this" in spoken


def test_pipeline_shaped_matches_shape_for_speech_directly():
    full = ("Samay subah ke nau baje hain. " * 12).strip()
    pipeline = _pipeline_with_answer(full)
    turn = pipeline.handle_voice_text("समय क्या है")
    assert turn.reply == full
    expected = shape_for_speech(full, lang="hi")
    assert expected.truncated is True
    assert " ".join(pipeline.speaker.texts) == expected.spoken
