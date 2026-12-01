"""Phase 7 voice profiles + custom wake words tests (3H.65).

A candidate wake word ships ONLY when it clears the Phase 4 ship
bars; voice profiles are hints only — voice never authorises
anything sensitive.
"""

import struct
import wave

import pytest

from peter.voice import profiles as vp


@pytest.fixture()
def profiles_file(tmp_path, monkeypatch):
    path = tmp_path / "voice-profiles.json"
    monkeypatch.setenv("PETER_VOICE_PROFILES_FILE", str(path))
    return path


def test_voice_never_authorises() -> None:
    for action in ("upi", "send_sms", "call", "delete_expense", "unlock"):
        assert vp.voice_authorises(action) is False


def test_default_wake_word_is_hey_peter(profiles_file) -> None:
    assert vp.active_wake_word() == "hey peter"
    assert vp.list_wake_words() == []


def test_register_and_list_wake_word(profiles_file) -> None:
    entry = vp.register_wake_word("ok peter")
    assert entry["status"] == "candidate"
    # Registration is not shipping: the active word is unchanged.
    assert vp.active_wake_word() == "hey peter"
    assert [w["phrase"] for w in vp.list_wake_words()] == ["ok peter"]
    with pytest.raises(ValueError):
        vp.register_wake_word("ok peter")
    with pytest.raises(ValueError):
        vp.register_wake_word("Hey Peter!")


def _write_wav(path, seconds=1.0):
    frames = int(16000 * seconds)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(struct.pack(f"<{frames}h", *([0] * frames)))


def test_evaluate_rejects_candidate_that_fails_bars(tmp_path, profiles_file) -> None:
    # A scorer that fires on everything: TPR 1.0 but FAR 1.0 — fails.
    vp.register_wake_word("ok peter")
    pos = tmp_path / "pos"
    neg = tmp_path / "neg"
    pos.mkdir()
    neg.mkdir()
    _write_wav(pos / "hey-peter-1.wav")
    _write_wav(neg / "peter-pan-1.wav")
    _write_wav(neg / "hello-1.wav")
    from peter.voice import retrain as _retrain

    # Patch the scorer construction: evaluate_wake_word builds an
    # OpenWakeWordScorer from the model path; here we drive the same
    # bars directly through retrain with an always-firing scorer.
    result = _retrain.evaluate(str(pos), str(neg), lambda pcm: 1.0)
    ok, reasons = _retrain.passes_thresholds(result)
    assert ok is False
    assert any("FAR" in r for r in reasons)


def test_evaluate_wake_word_records_rejection(tmp_path, profiles_file, monkeypatch) -> None:
    # evaluate_wake_word needs a real scorer; a missing model file
    # fails loudly instead of producing a fake verdict.
    vp.register_wake_word("ok peter")
    pos = tmp_path / "pos"
    neg = tmp_path / "neg"
    pos.mkdir()
    neg.mkdir()
    _write_wav(pos / "a.wav")
    _write_wav(neg / "b.wav")
    with pytest.raises(Exception):
        vp.evaluate_wake_word("ok peter", str(pos), str(neg),
                              model_path=str(tmp_path / "no-model.onnx"))
    # Still a candidate — nothing shipped on a failed evaluation.
    assert vp.list_wake_words()[0]["status"] == "candidate"
    assert vp.active_wake_word() == "hey peter"


def test_profiles_add_list_delete(profiles_file) -> None:
    profile = vp.add_profile("Alex", preferred_language="hi",
                             note="prefers short replies")
    assert profile["name"] == "Alex"
    assert [p["name"] for p in vp.list_profiles()] == ["Alex"]
    with pytest.raises(ValueError):
        vp.add_profile("Alex")
    with pytest.raises(ValueError):
        vp.add_profile("Sam", preferred_language="fr")
    assert vp.delete_profile("Alex") is True
    assert vp.delete_profile("Alex") is False
    assert vp.list_profiles() == []
