"""P4 (4.1) voice tests: speaking rate, accent/voice selection, SSML.

Item 106 (rate + accents) and item 96 (SSML/prosody) plus the item 95
research record. Real-Piper tests are skipped honestly when the
piper-tts package or the Hindi voice file is absent; unit tests for
parsing, clamping and profiles need no model at all.
"""

from __future__ import annotations

import io
import os
import wave

import pytest

from peter.piper_tts import (
    DEFAULT_SPEECH_RATE,
    SPEECH_RATE_MAX,
    SPEECH_RATE_MIN,
    clamp_speech_rate,
    contains_ssml,
    list_available_voices,
    parse_ssml,
    speech_rate_to_length_scale,
    strip_ssml,
)
from peter.voice import profiles as vprof

HI_VOICE = "/home/hatch/.peter/piper/hi_IN-pratham-medium.onnx"
TEXT = "Namaste, aap kaise hain"


def _needs_piper():
    if not os.path.isfile(HI_VOICE):
        pytest.skip("Piper Hindi voice not present")
    pytest.importorskip(
        "piper_tts", reason="piper-tts not installed; cannot synthesise")


def _wav_frames(wav_bytes: bytes | None) -> tuple[int, int]:
    """(frame count, sample rate) of 16-bit mono WAV bytes."""
    assert wav_bytes is not None, "synthesis returned no audio"
    with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
        return wav.getnframes(), wav.getframerate()


# -- speaking rate: pure mapping --------------------------------------------

def test_clamp_speech_rate_bounds() -> None:
    assert clamp_speech_rate(1.0) == 1.0
    assert clamp_speech_rate(3.0) == SPEECH_RATE_MAX
    assert clamp_speech_rate(0.1) == SPEECH_RATE_MIN
    assert clamp_speech_rate(0.5) == 0.5
    assert clamp_speech_rate(2.0) == 2.0
    assert clamp_speech_rate(float("nan")) == DEFAULT_SPEECH_RATE
    assert clamp_speech_rate("fast") == DEFAULT_SPEECH_RATE  # type: ignore[arg-type]  # deliberate invalid input: must fall back to default


def test_speech_rate_to_length_scale_is_inverse() -> None:
    assert speech_rate_to_length_scale(1.0) == 1.0
    assert speech_rate_to_length_scale(2.0) == 0.5  # faster -> shorter
    assert speech_rate_to_length_scale(0.5) == 2.0  # slower -> longer
    assert speech_rate_to_length_scale(99.0) == 0.5  # clamped


# -- voice inventory: only installed files exist -----------------------------

def test_list_available_voices_from_a_tmp_dir(tmp_path) -> None:
    for name in ("hi_IN-pratham-medium.onnx",
                 "en_US-lessac-medium.onnx",
                 "en_GB-alan-medium.onnx",
                 "notes.txt",
                 "weird-name.onnx"):
        (tmp_path / name).write_bytes(b"fake")
    voices = list_available_voices(voice_dir=str(tmp_path))
    by_id = {v["voice_id"]: v for v in voices}
    assert set(by_id) == {"hi_IN-pratham-medium", "en_US-lessac-medium",
                          "en_GB-alan-medium"}
    assert by_id["hi_IN-pratham-medium"]["accent"] == "Hindi (India)"
    assert by_id["en_US-lessac-medium"]["accent"] == "American English"
    assert by_id["en_GB-alan-medium"]["accent"] == "British English"
    assert by_id["hi_IN-pratham-medium"]["lang"] == "hi"
    assert by_id["en_GB-alan-medium"]["quality"] == "medium"


def test_list_available_voices_empty_dir(tmp_path) -> None:
    assert list_available_voices(voice_dir=str(tmp_path)) == []


def test_only_the_hindi_voice_is_actually_installed() -> None:
    """The honest inventory: en_US/en_GB are download candidates,
    not installed voices — no English accent exists to select."""
    _needs_piper()
    voices = list_available_voices()
    ids = [v["voice_id"] for v in voices]
    assert "hi_IN-pratham-medium" in ids
    assert "en_US-lessac-medium" not in ids
    assert "en_GB-alan-medium" not in ids
    assert [v["accent"] for v in voices if v["voice_id"]
            == "hi_IN-pratham-medium"] == ["Hindi (India)"]


# -- SSML parsing (no model needed) ------------------------------------------

def test_parse_ssml_plain_text_is_one_segment() -> None:
    segments, notes = parse_ssml("Namaste aap kaise hain")
    assert segments == [{"kind": "speech", "text": "Namaste aap kaise hain",
                         "length_scale": 1.0}]
    assert notes == []


def test_parse_ssml_prosody_rates() -> None:
    segments, _ = parse_ssml(
        '<prosody rate="slow">Namaste</prosody> aap')
    assert segments[0]["length_scale"] == 1.3
    assert segments[0]["text"] == "Namaste"
    assert segments[1]["length_scale"] == 1.0
    segments, _ = parse_ssml('<prosody rate="150%">Namaste</prosody>')
    assert segments[0]["length_scale"] == pytest.approx(100.0 / 150.0)
    segments, _ = parse_ssml('<prosody rate="x-fast">Namaste</prosody>')
    assert segments[0]["length_scale"] == 0.65


def test_parse_ssml_break_inserts_silence() -> None:
    segments, notes = parse_ssml(
        'Namaste <break time="500ms"/> aap <break time="2s"/> kaise')
    assert [s["kind"] for s in segments] == [
        "speech", "silence", "speech", "silence", "speech"]
    assert segments[1]["ms"] == 500
    assert segments[3]["ms"] == 2000
    assert notes == []


def test_parse_ssml_break_capped_and_bad_values_noted() -> None:
    segments, notes = parse_ssml('Namaste <break time="30s"/> aap')
    assert segments[1]["ms"] == 5000
    assert any("capped" in n for n in notes)
    _, notes = parse_ssml('Namaste <break time="soon"/> aap')
    assert any("not understood" in n for n in notes)
    _, notes = parse_ssml('<prosody rate="warp">Namaste</prosody>')
    assert any("not understood" in n for n in notes)


def test_parse_ssml_emphasis_stripped_and_noted_not_honoured() -> None:
    segments, notes = parse_ssml(
        '<emphasis level="strong">Namaste</emphasis> aap')
    assert strip_ssml(
        '<emphasis level="strong">Namaste</emphasis> aap') == "Namaste aap"
    assert segments[0]["text"] == "Namaste aap"
    assert any("emphasis is not honoured" in n for n in notes)


def test_parse_ssml_unknown_tag_stripped_and_noted() -> None:
    segments, notes = parse_ssml('Namaste <voice name="x">aap</voice>')
    assert segments[0]["text"] == "Namaste aap"
    assert any("unknown SSML tag" in n for n in notes)


def test_contains_ssml_and_strip() -> None:
    assert contains_ssml('<speak>Namaste</speak>')
    assert contains_ssml('Namaste <break time="1s"/> aap')
    assert not contains_ssml("Namaste, aap kaise hain")
    assert not contains_ssml("2 < 3 and 5 > 4")
    assert strip_ssml("<speak>Namaste</speak>") == "Namaste"


# -- voice profiles: rate + voice selection -----------------------------------

def test_profile_defaults_to_normal_rate_and_no_voice(tmp_path) -> None:
    entry = vprof.add_profile("Alex", path=tmp_path / "p.json")
    assert entry["speech_rate"] == 1.0
    assert entry["preferred_voice"] is None


def test_profile_speech_rate_is_clamped(tmp_path) -> None:
    fast = vprof.add_profile("Fast", speech_rate=9.0, path=tmp_path / "p.json")
    assert fast["speech_rate"] == SPEECH_RATE_MAX
    slow = vprof.add_profile("Slow", speech_rate=0.01, path=tmp_path / "p.json")
    assert slow["speech_rate"] == SPEECH_RATE_MIN


def test_profile_preferred_voice_must_be_installed(tmp_path) -> None:
    _needs_piper()
    entry = vprof.add_profile("Hindi", preferred_voice="hi_IN-pratham-medium",
                              path=tmp_path / "p.json")
    assert entry["preferred_voice"] == "hi_IN-pratham-medium"
    with pytest.raises(ValueError, match="not installed"):
        vprof.add_profile("British", preferred_voice="en_GB-alan-medium",
                          path=tmp_path / "p.json")


def test_set_and_get_speech_rate(tmp_path) -> None:
    path = tmp_path / "p.json"
    vprof.add_profile("Alex", path=path)
    assert vprof.get_speech_rate("Alex", path=path) == 1.0
    assert vprof.get_speech_rate("Nobody", path=path) == 1.0
    updated = vprof.set_speech_rate("Alex", 1.5, path=path)
    assert updated["speech_rate"] == 1.5
    assert vprof.get_speech_rate("Alex", path=path) == 1.5
    with pytest.raises(ValueError, match="does not exist"):
        vprof.set_speech_rate("Nobody", 1.5, path=path)


def test_set_preferred_voice_rejects_uninstalled(tmp_path) -> None:
    path = tmp_path / "p.json"
    vprof.add_profile("Alex", path=path)
    with pytest.raises(ValueError, match="not installed"):
        vprof.set_preferred_voice("Alex", "en_US-lessac-medium", path=path)


# -- real Piper: rate changes the audio ----------------------------------------

def test_piper_slow_normal_fast_produce_different_audio() -> None:
    """Measured, not asserted blindly: frame counts must order
    fast < normal < slow (length_scale 0.7 / 1.0 / 1.5)."""
    _needs_piper()
    from peter.piper_tts import PiperSpeaker

    speaker = PiperSpeaker(lang="hi")
    assert speaker.available()
    counts = {}
    for label, rate in (("fast", 1.5), ("normal", 1.0), ("slow", 0.67)):
        wav = speaker.synthesize_wav(TEXT, speech_rate=rate)
        assert wav, f"no audio at rate {rate}"
        counts[label], _ = _wav_frames(wav)
    assert counts["fast"] < counts["normal"] < counts["slow"]
    assert counts["fast"] / counts["normal"] < 0.9
    assert counts["slow"] / counts["normal"] > 1.2


def test_piper_constructor_rate_is_honoured() -> None:
    _needs_piper()
    from peter.piper_tts import PiperSpeaker

    slow = PiperSpeaker(lang="hi", speech_rate=0.67)
    normal = PiperSpeaker(lang="hi")
    slow_frames, _ = _wav_frames(slow.synthesize_wav(TEXT))
    normal_frames, _ = _wav_frames(normal.synthesize_wav(TEXT))
    assert slow_frames > normal_frames * 1.2


def test_piper_voice_id_selection_and_rejection() -> None:
    _needs_piper()
    from peter.piper_tts import PiperSpeaker

    speaker = PiperSpeaker(voice_id="hi_IN-pratham-medium")
    assert speaker.available()
    assert speaker.voice_id == "hi_IN-pratham-medium"
    with pytest.raises(ValueError, match="not installed"):
        PiperSpeaker(voice_id="en_GB-alan-medium")


# -- real Piper: SSML behaviour -------------------------------------------------

def test_piper_ssml_break_adds_real_silence() -> None:
    """<break time="2s"/> must add ~2 s of frames vs the plain text."""
    _needs_piper()
    from peter.piper_tts import PiperSpeaker

    speaker = PiperSpeaker(lang="hi")
    plain_frames, rate = _wav_frames(speaker.synthesize_wav("Namaste aap"))
    ssml_frames, _ = _wav_frames(speaker.synthesize_wav(
        'Namaste <break time="2s"/> aap'))
    added_ms = (ssml_frames - plain_frames) / rate * 1000
    # ~2000 ms nominal, but the neural TTS renders the pause at
    # ~2.2 s with run-to-run variance: 2162-2418 ms over 5 runs
    # (mean ~2337 ms, 2 Dec 2026), so +/-15% (1700-2300) fails
    # ~80% of the time. +/-30% (1500-2600) still catches a real
    # failure (break ignored -> ~0-300 ms; break doubled -> ~4000 ms).
    assert 1500 <= added_ms <= 2600


def test_piper_ssml_prosody_slow_is_longer_than_fast() -> None:
    _needs_piper()
    from peter.piper_tts import PiperSpeaker

    speaker = PiperSpeaker(lang="hi")
    slow_frames, _ = _wav_frames(speaker.synthesize_wav(
        '<prosody rate="slow">Namaste aap kaise hain</prosody>'))
    fast_frames, _ = _wav_frames(speaker.synthesize_wav(
        '<prosody rate="fast">Namaste aap kaise hain</prosody>'))
    assert slow_frames > fast_frames * 1.3


def test_piper_ssml_tags_are_not_spoken_aloud() -> None:
    """Without handling, Piper speaks the tag names ("break time",
    "prosody rate slow", ...). With it, the SSML audio is close in
    length to the plain words — the tags add no spoken words."""
    _needs_piper()
    from peter.piper_tts import PiperSpeaker

    speaker = PiperSpeaker(lang="hi")
    plain_frames, _ = _wav_frames(speaker.synthesize_wav("Namaste"))
    ssml_frames, _ = _wav_frames(speaker.synthesize_wav(
        '<emphasis level="strong">Namaste</emphasis>'))
    assert abs(ssml_frames - plain_frames) / plain_frames < 0.25


def test_streaming_speaker_honours_speech_rate() -> None:
    _needs_piper()
    from peter.voice.tts import StreamingSpeaker

    fast = StreamingSpeaker(lang="hi", speech_rate=1.5)
    slow = StreamingSpeaker(lang="hi", speech_rate=0.67)
    fast_frames = sum(
        _wav_frames(c.wav)[0] for c in fast.speak_streaming("Namaste.")
        if c.wav)
    slow_frames = sum(
        _wav_frames(c.wav)[0] for c in slow.speak_streaming("Namaste.")
        if c.wav)
    assert 0 < fast_frames < slow_frames


# -- item 95: Bhojpuri research record -----------------------------------------

def test_bhojpuri_status_still_missing_but_records_new_leads() -> None:
    from peter.voice import bhojpuri as vbho

    status = vbho.bhojpuri_tts_status()
    assert status["real_bhojpuri_voice"] is False
    assert status["piper_bhojpuri_voice"] is False
    assert "Harshil748" in status["research_2026_12_01"]
    assert "mms-tts-bho" in status["mms_bho_unblock"]
    assert "401" in status["mms_tts_bho"]
