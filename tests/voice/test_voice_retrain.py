"""Tests for the wake-word retrain harness (PETER 4.0, Phase 4 prep).

Run:  python -m pytest tests/voice/test_voice_retrain.py -q
No microphone, model file, or internet needed: all clips are synthetic
WAV fixtures written with the stdlib, and the scorer is a stub that
keys off the clip's dominant tone. The point is to prove the harness
measures TPR / FAR / "peter pan" rate correctly and enforces the ship
thresholds — not to prove anything about a real voice.
"""

import math
import struct
import wave

import numpy as np
import pytest

from peter.voice.retrain import (
    SHIP_FAR_MAX,
    SHIP_PETER_PAN_FAR_MAX,
    SHIP_TPR_MIN,
    EvalResult,
    evaluate,
    format_report,
    is_confusable,
    load_wav_mono_16k,
    passes_thresholds,
)

SR = 16000


def _tone_wav(path, freq_hz: float, seconds: float = 1.0) -> None:
    """Write a mono 16-bit 16 kHz WAV of a pure sine tone."""
    n = int(SR * seconds)
    frames = b"".join(
        struct.pack(
            "<h",
            int(12000 * math.sin(2 * math.pi * freq_hz * i / SR)),
        )
        for i in range(n)
    )
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SR)
        wav.writeframes(frames)


def _write_clips(folder, names, freq_hz: float) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        _tone_wav(folder / name, freq_hz)


def _dominant_freq(pcm: np.ndarray) -> float:
    """Rough dominant frequency of a synthetic tone clip."""
    spectrum = np.abs(np.fft.rfft(pcm * np.hanning(len(pcm))))
    freqs = np.fft.rfftfreq(len(pcm), 1 / SR)
    return float(freqs[int(np.argmax(spectrum))])


def _stub_scorer(pcm: np.ndarray) -> float:
    """Fake wake-word model: 440 Hz tones score high, others low.

    440 Hz stands in for "Hey Peter", 880 Hz for confusable/other
    speech. Scores are deliberately not 0/1 so threshold behaviour
    is exercised.
    """
    freq = _dominant_freq(pcm)
    if abs(freq - 440) < 30:
        return 0.95
    if abs(freq - 880) < 30:
        return 0.30
    return 0.05


def _good_dataset(tmp_path):
    """A dataset a perfect scorer passes: 10 positives, 10 negatives,
    5 of them confusable "peter pan" clips."""
    pos = tmp_path / "positives"
    neg = tmp_path / "negatives"
    _write_clips(pos, [f"hey-peter-{i:02d}.wav" for i in range(10)], 440)
    _write_clips(
        neg,
        [f"peter-pan-{i:02d}.wav" for i in range(5)]
        + [f"other-{i:02d}.wav" for i in range(5)],
        880,
    )
    return pos, neg


def test_tpr_far_and_peter_pan_rate(tmp_path) -> None:
    pos, neg = _good_dataset(tmp_path)
    result = evaluate(str(pos), str(neg), _stub_scorer, threshold=0.7)
    assert result.tpr == 1.0
    assert result.far == 0.0
    assert result.peter_pan_far == 0.0
    assert len(result.confusables) == 5
    assert len(result.positives) == 10
    assert len(result.negatives) == 10


def test_ship_thresholds_pass_on_good_dataset(tmp_path) -> None:
    pos, neg = _good_dataset(tmp_path)
    result = evaluate(str(pos), str(neg), _stub_scorer, threshold=0.7)
    ok, failures = passes_thresholds(result)
    assert ok
    assert failures == []


def test_failing_tpr_blocks_ship(tmp_path) -> None:
    # Half the positives are the wrong tone: the stub misses them.
    pos = tmp_path / "positives"
    neg = tmp_path / "negatives"
    _write_clips(pos, [f"hey-peter-{i:02d}.wav" for i in range(5)], 440)
    _write_clips(pos, [f"hey-peter-{i:02d}.wav" for i in range(5, 10)], 880)
    _write_clips(
        neg,
        [f"peter-pan-{i:02d}.wav" for i in range(5)]
        + [f"other-{i:02d}.wav" for i in range(5)],
        880,
    )
    result = evaluate(str(pos), str(neg), _stub_scorer, threshold=0.7)
    assert result.tpr == pytest.approx(0.5)
    ok, failures = passes_thresholds(result)
    assert not ok
    assert any("TPR" in f for f in failures)


def test_failing_far_blocks_ship(tmp_path):
    # Negatives score high: everything false-triggers.
    def trigger_happy(pcm: np.ndarray) -> float:
        return 0.99

    pos, neg = _good_dataset(tmp_path)
    result = evaluate(str(pos), str(neg), trigger_happy, threshold=0.7)
    assert result.far == 1.0
    assert result.peter_pan_far == 1.0
    ok, failures = passes_thresholds(result)
    assert not ok
    assert any("FAR" in f for f in failures)
    assert any("peter pan" in f for f in failures)


def test_peter_pan_only_failure_blocks_ship(tmp_path):
    # Everything is fine except the confusables trigger: positives
    # (440 Hz) and confusables (880 Hz) score high, ordinary
    # negatives (660 Hz) score low. FAR also fails here (6 of 10
    # negatives trigger) — the point is the "peter pan" failure is
    # reported on its own, not hidden inside the overall FAR.
    def pan_trigger(pcm: np.ndarray) -> float:
        freq = _dominant_freq(pcm)
        if abs(freq - 440) < 30 or abs(freq - 880) < 30:
            return 0.95
        return 0.05

    pos = tmp_path / "positives"
    neg = tmp_path / "negatives"
    _write_clips(pos, [f"hey-peter-{i:02d}.wav" for i in range(10)], 440)
    _write_clips(neg, [f"peter-pan-{i:02d}.wav" for i in range(6)], 880)
    _write_clips(neg, [f"other-{i:02d}.wav" for i in range(4)], 660)
    result = evaluate(str(pos), str(neg), pan_trigger, threshold=0.7)
    assert result.tpr == 1.0
    assert result.peter_pan_far == 1.0
    ok, failures = passes_thresholds(result)
    assert not ok
    assert any("peter pan" in f for f in failures)


def test_no_confusables_cannot_pass(tmp_path) -> None:
    # No "peter pan" clips at all: unmeasured is not good.
    pos = tmp_path / "positives"
    neg = tmp_path / "negatives"
    _write_clips(pos, [f"hey-peter-{i:02d}.wav" for i in range(10)], 440)
    _write_clips(neg, [f"other-{i:02d}.wav" for i in range(10)], 880)
    result = evaluate(str(pos), str(neg), _stub_scorer, threshold=0.7)
    ok, failures = passes_thresholds(result)
    assert not ok
    assert any("confusable" in f for f in failures)


def test_small_dataset_warns_but_still_measures(tmp_path) -> None:
    pos = tmp_path / "positives"
    neg = tmp_path / "negatives"
    _write_clips(pos, ["hey-peter-00.wav"], 440)
    _write_clips(neg, ["peter-pan-00.wav"], 880)
    result = evaluate(str(pos), str(neg), _stub_scorer, threshold=0.7)
    assert result.tpr == 1.0
    assert result.warnings  # too few clips to trust, but measured honestly


def test_wrong_sample_rate_rejected(tmp_path) -> None:
    folder = tmp_path / "positives"
    folder.mkdir()
    path = folder / "hey-peter-00.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\x00\x00" * 8000)
    with pytest.raises(ValueError, match="8000 Hz"):
        load_wav_mono_16k(str(path))


def test_stereo_and_short_clips_rejected(tmp_path) -> None:
    folder = tmp_path / "clips"
    folder.mkdir()
    stereo = folder / "stereo.wav"
    with wave.open(str(stereo), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SR)
        wav.writeframes(b"\x00\x00\x00\x00" * SR)
    with pytest.raises(ValueError, match="mono"):
        load_wav_mono_16k(str(stereo))

    short = folder / "short.wav"
    _tone_wav(short, 440, seconds=0.2)
    with pytest.raises(ValueError, match="0.20s"):
        load_wav_mono_16k(str(short))


def test_empty_folders_rejected(tmp_path) -> None:
    pos = tmp_path / "positives"
    neg = tmp_path / "negatives"
    pos.mkdir()
    neg.mkdir()
    with pytest.raises(ValueError, match="no .wav files"):
        evaluate(str(pos), str(neg), _stub_scorer)


def test_invalid_scorer_score_rejected(tmp_path):
    pos, neg = _good_dataset(tmp_path)

    def bad_scorer(pcm: np.ndarray) -> float:
        return 1.5  # outside [0, 1]

    with pytest.raises(ValueError, match="invalid score"):
        evaluate(str(pos), str(neg), bad_scorer)


def test_threshold_bounds_checked(tmp_path) -> None:
    pos, neg = _good_dataset(tmp_path)
    with pytest.raises(ValueError, match="threshold"):
        evaluate(str(pos), str(neg), _stub_scorer, threshold=1.5)


def test_is_confusable_markers() -> None:
    assert is_confusable("peter-pan-01.wav")
    assert is_confusable("hey-peter-pan-02.wav")
    assert is_confusable("peter_pan_03.wav")
    assert not is_confusable("hey-peter-01.wav")
    assert not is_confusable("set-a-timer.wav")


def test_report_names_verdict(tmp_path) -> None:
    pos, neg = _good_dataset(tmp_path)
    result = evaluate(str(pos), str(neg), _stub_scorer, threshold=0.7)
    report = format_report(result)
    assert "SHIP" in report
    assert "TPR 1.00" in report
    assert "FAR 0.00" in report
    data = result.to_dict()
    assert data["ship"] is True
    assert data["tpr"] == 1.0
    assert data["ship_thresholds"]["tpr_min"] == SHIP_TPR_MIN
    assert data["ship_thresholds"]["far_max"] == SHIP_FAR_MAX
    assert data["ship_thresholds"]["peter_pan_far_max"] == SHIP_PETER_PAN_FAR_MAX


def test_result_worst_negatives_sorted(tmp_path) -> None:
    pos, neg = _good_dataset(tmp_path)
    result = evaluate(str(pos), str(neg), _stub_scorer, threshold=0.7)
    scores = [c.score for c in result.worst_negatives]
    assert scores == sorted(scores, reverse=True)
    assert result.missed_positives == []


def test_eval_result_empty_rates_are_zero() -> None:
    result = EvalResult(threshold=0.7)
    assert result.tpr == 0.0
    assert result.far == 0.0
    assert result.peter_pan_far == 0.0
    ok, failures = passes_thresholds(result)
    assert not ok  # nothing measured: must not pass
