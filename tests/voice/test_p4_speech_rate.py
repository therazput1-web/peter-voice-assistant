"""P4.1 P4 close-out: speech_rate wiring into the main Speaker path.

Worker B (P4) added the Piper speaking-rate control but it was not
wired into ``peter.speech.Speaker._speak_piper`` — the main Speaker
path still spoke at default rate. These tests prove the wiring:
``config.speech_rate`` flows into the PiperSpeaker the Speaker builds.
The PiperSpeaker itself is faked here (no voice model needed).
"""

from types import SimpleNamespace

import pytest

from peter.config import Config
from peter.errors import ConfigError
from peter.speech import Speaker


class _FakePiper:
    instances = []

    def __init__(self, lang="hi", speech_rate=1.0, **_kw):
        self.lang = lang
        self.speech_rate = speech_rate
        _FakePiper.instances.append(self)

    def available(self):
        return True


@pytest.fixture(autouse=True)
def _reset_fake(monkeypatch):
    _FakePiper.instances.clear()
    monkeypatch.setattr("peter.piper_tts.PiperSpeaker", _FakePiper)
    yield


def test_config_default_speech_rate_is_1() -> None:
    assert Config().speech_rate == 1.0


def test_config_rejects_out_of_range_speech_rate() -> None:
    with pytest.raises(ConfigError):
        Config(speech_rate=3.0).validate()
    with pytest.raises(ConfigError):
        Config(speech_rate=0.1).validate()


def test_speaker_passes_config_rate_to_piper() -> None:
    cfg = SimpleNamespace(language="hi-IN", speech_rate=1.5)
    speaker = Speaker(cfg)
    piper = speaker._piper_speaker()
    assert piper is not None
    assert piper.speech_rate == 1.5


def test_speaker_defaults_to_rate_1_without_config_value() -> None:
    cfg = SimpleNamespace(language="en-IN")
    speaker = Speaker(cfg)
    piper = speaker._piper_speaker()
    assert piper is not None
    assert piper.speech_rate == 1.0
