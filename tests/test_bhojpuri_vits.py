"""Optional Bhojpuri VITS voice — wiring tests (PETER 6.0, Phase 3).

The VITS voice is OPT-IN and default OFF: it only speaks when
``PETER_BHOJPURI_VITS_MODEL`` + ``PETER_BHOJPURI_VITS_CONFIG``
point at real files (or ``PETER_BHOJPURI_VOICE`` at a ``.pth``)
AND the ``coqui_tts`` package is importable. Everything else —
missing files, missing config, missing package, synthesis error —
must fall back to the labelled Hindi voice, never to silence and
never to a fake "real" label.

These tests are hermetic about the model files: the Harshil748
checkpoints live in ``~/.peter/models/bhojpuri-vits/`` on the
dev VM, not in the repo. Any test that needs the real files
skips cleanly when they are absent. The live synthesis test
also skips when ``coqui_tts`` is not installed (it is not in
the test venv — the experiment venv has it).
"""

from __future__ import annotations

import builtins
import io
import os
import wave

import pytest

from peter.voice import bhojpuri as vbho

FEMALE_MODEL = os.path.join(
    os.path.expanduser("~"), ".peter", "models", "bhojpuri-vits",
    "bho_female_checkpoint_340000.pth")
FEMALE_CONFIG = os.path.join(
    os.path.expanduser("~"), ".peter", "models", "bhojpuri-vits",
    "bho_female_config.json")


def _clear_vits_env(monkeypatch) -> None:
    """No VITS configuration at all — the default-OFF state."""
    for var in (vbho.VITS_MODEL_ENV, vbho.VITS_CONFIG_ENV,
                "PETER_BHOJPURI_VOICE", "PETER_BHOJPURI_CLOUD",
                "PETER_BHOJPURI_CLOUD_KEY"):
        monkeypatch.delenv(var, raising=False)


def _fake_hindi_speaker():
    """Speaker whose Hindi fallback always produces bytes."""
    return vbho.BhojpuriSpeaker(
        synthesize_fn=lambda text: b"RIFF" + text.encode("utf-8"))


def test_vits_off_by_default(monkeypatch) -> None:
    _clear_vits_env(monkeypatch)
    assert vbho.resolve_vits_paths() is None
    status = vbho.bhojpuri_tts_status()
    assert status["vits_voice_configured"] is False
    assert status["vits_model"] is None
    assert status["real_bhojpuri_voice"] is False
    wav, label = _fake_hindi_speaker().speak("रउरा कइसे बानी")
    assert wav is not None
    assert label == "fallback-hindi-voice"


def test_vits_missing_files_fall_back(monkeypatch) -> None:
    """Env vars pointing at absent files: not configured, Hindi fallback."""
    _clear_vits_env(monkeypatch)
    monkeypatch.setenv(vbho.VITS_MODEL_ENV, "/nonexistent/bho.pth")
    monkeypatch.setenv(vbho.VITS_CONFIG_ENV, "/nonexistent/config.json")
    assert vbho.resolve_vits_paths() is None
    assert vbho.bhojpuri_tts_status()["vits_voice_configured"] is False
    wav, label = _fake_hindi_speaker().speak("समय का बा")
    assert wav is not None
    assert label == "fallback-hindi-voice"


def test_vits_missing_config_falls_back(monkeypatch) -> None:
    """Model file present but no config: not configured, Hindi fallback."""
    if not os.path.isfile(FEMALE_MODEL):
        pytest.skip("Bhojpuri VITS checkpoint not present on this machine")
    _clear_vits_env(monkeypatch)
    monkeypatch.setenv(vbho.VITS_MODEL_ENV, FEMALE_MODEL)
    monkeypatch.delenv(vbho.VITS_CONFIG_ENV, raising=False)
    assert vbho.resolve_vits_paths() is None
    wav, label = _fake_hindi_speaker().speak("समय का बा")
    assert wav is not None
    assert label == "fallback-hindi-voice"


def test_vits_missing_package_falls_back(monkeypatch) -> None:
    """Files configured but ``coqui_tts`` unimportable: Hindi fallback.

    The import is blocked deterministically, so this tests the
    missing-package path in any environment — including one where
    Coqui TTS happens to be installed.
    """
    if not (os.path.isfile(FEMALE_MODEL)
            and os.path.isfile(FEMALE_CONFIG)):
        pytest.skip("Bhojpuri VITS checkpoint/config not present")
    _clear_vits_env(monkeypatch)
    monkeypatch.setenv(vbho.VITS_MODEL_ENV, FEMALE_MODEL)
    monkeypatch.setenv(vbho.VITS_CONFIG_ENV, FEMALE_CONFIG)
    assert vbho.resolve_vits_paths() == (FEMALE_MODEL, FEMALE_CONFIG)

    real_import = builtins.__import__

    def _blocked_import(name, *args, **kwargs):
        if name == "TTS" or name.startswith("TTS."):
            raise ImportError("coqui_tts blocked for this test")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocked_import)
    wav, label = _fake_hindi_speaker().speak("समय का बा")
    assert wav is not None
    assert label == "fallback-hindi-voice"


def test_status_never_claims_real_voice_even_when_vits_configured(
        monkeypatch) -> None:
    """Listening verification is still open, so the status stays False.

    Pins the honesty rule: synthesis verified is not the same as
    listening verified, and no configuration may flip
    ``real_bhojpuri_voice`` to True.
    """
    if not (os.path.isfile(FEMALE_MODEL)
            and os.path.isfile(FEMALE_CONFIG)):
        pytest.skip("Bhojpuri VITS checkpoint/config not present")
    _clear_vits_env(monkeypatch)
    monkeypatch.setenv(vbho.VITS_MODEL_ENV, FEMALE_MODEL)
    monkeypatch.setenv(vbho.VITS_CONFIG_ENV, FEMALE_CONFIG)
    status = vbho.bhojpuri_tts_status()
    assert status["vits_voice_configured"] is True
    assert status["vits_model"] == FEMALE_MODEL
    assert status["vits_listening_verified"] is False
    assert status["real_bhojpuri_voice"] is False


def test_vits_real_synthesis_when_available(monkeypatch) -> None:
    """Live test: configured VITS voice synthesises real Bhojpuri audio.

    Skips cleanly without the checkpoint files or without Coqui
    TTS (both are absent from the test venv). Loads a ~1 GB
    checkpoint, so it is slow by design — it is the one test that
    proves the wiring end to end.
    """
    pytest.importorskip("TTS", reason="coqui_tts not installed")
    if not (os.path.isfile(FEMALE_MODEL)
            and os.path.isfile(FEMALE_CONFIG)):
        pytest.skip("Bhojpuri VITS checkpoint/config not present")
    _clear_vits_env(monkeypatch)
    monkeypatch.setenv(vbho.VITS_MODEL_ENV, FEMALE_MODEL)
    monkeypatch.setenv(vbho.VITS_CONFIG_ENV, FEMALE_CONFIG)
    speaker = vbho.BhojpuriSpeaker()
    wav, label = speaker.speak("समय का बा")
    assert label == "real-bhojpuri-vits"
    assert wav is not None and len(wav) > 1000
    with wave.open(io.BytesIO(wav), "rb") as handle:
        assert handle.getnchannels() == 1
        assert handle.getframerate() == 22050
        duration = handle.getnframes() / handle.getframerate()
    assert 0.5 < duration < 5.0
