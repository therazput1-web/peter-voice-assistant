"""Tests for offline recognition (v3.2.0).

Run:  python -m pytest tests/test_offline.py -q
The real Vosk model is NOT downloaded here: a fake ``vosk`` module is
injected through ``sys.modules``. A test that needs the real model would
be dishonest — the README marks the model download as a first-run step
on his phone/laptop.
"""

import json
import struct
import sys
import types
import wave


from peter.offline import OfflineRecognizer, find_model


class _FakeKaldiRecognizer:
    def __init__(self, model, sample_rate):
        self._text = "good morning"

    def AcceptWaveform(self, data):
        return True

    def FinalResult(self):
        return json.dumps({"text": self._text})


class _FakeModel:
    def __init__(self, path):
        self.path = path


def _install_fake_vosk(monkeypatch, tmp_path):
    """A fake vosk module + a fake model directory."""
    model_dir = tmp_path / "vosk-model-small-hi-0.22"
    (model_dir / "conf").mkdir(parents=True)
    fake = types.ModuleType("vosk")
    fake.Model = _FakeModel
    fake.KaldiRecognizer = _FakeKaldiRecognizer
    monkeypatch.setitem(sys.modules, "vosk", fake)
    return str(model_dir)


def _write_wav(path, seconds: float = 0.5, sample_rate: int = 16000):
    frames = int(seconds * sample_rate)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(struct.pack(f"<{frames}h", *([0] * frames)))


def test_find_model_finds_a_model_dir(monkeypatch, tmp_path) -> None:
    # Hermetic: the fallback searches ~/.peter, where real models now
    # live (Phase 4 staged Vosk there). Point the base at a nonexistent
    # subdir — NOT tmp_path itself, because this test creates a valid
    # model dir directly under tmp_path that the fallback would find.
    monkeypatch.setattr(
        "peter.offline.MODEL_BASE", str(tmp_path / "empty-base"))
    model_dir = tmp_path / "vosk-model-small-hi-0.22"
    (model_dir / "conf").mkdir(parents=True)
    assert find_model(str(model_dir)) == str(model_dir)
    assert find_model(str(tmp_path / "nope")) is None


def test_offline_recognizer_with_fake_vosk(monkeypatch, tmp_path) -> None:
    model_dir = _install_fake_vosk(monkeypatch, tmp_path)
    recognizer = OfflineRecognizer(model_dir=model_dir)
    assert recognizer.available()
    wav_path = tmp_path / "test.wav"
    _write_wav(wav_path)
    assert recognizer.recognize_wav(str(wav_path)) == "good morning"
    assert recognizer.recognize_bytes(b"\x00\x00" * 800) == "good morning"


def test_offline_recognizer_unavailable_without_model(monkeypatch, tmp_path) -> None:
    # Hermetic: see test_find_model_finds_a_model_dir — the ~/.peter
    # fallback now finds a real model, so point it at a nonexistent
    # subdir.
    monkeypatch.setattr(
        "peter.offline.MODEL_BASE", str(tmp_path / "empty-base"))
    recognizer = OfflineRecognizer(model_dir=str(tmp_path / "nope"))
    assert not recognizer.available()
    assert recognizer.error == "no-model"
    assert recognizer.recognize_wav(str(tmp_path / "x.wav")) == ""


def test_offline_recognizer_unavailable_without_vosk(monkeypatch, tmp_path) -> None:
    model_dir = tmp_path / "vosk-model-small-hi-0.22"
    (model_dir / "conf").mkdir(parents=True)
    monkeypatch.setitem(sys.modules, "vosk", None)
    recognizer = OfflineRecognizer(model_dir=str(model_dir))
    assert not recognizer.available()
    assert recognizer.error == "no-vosk"
