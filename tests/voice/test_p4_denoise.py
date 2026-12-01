"""P4 (4.1) denoiser tests: item 104 (background noise cancellation).

All measurements use deterministic test audio — three sine tones as
the "clean" signal plus seeded white noise at 5/10/20 dB SNR — the
same white-noise-only basis the repo's other noise tests use. No
real traffic/crowd audio exists in this VM, so nothing here claims
real-world performance (tracker items 100-101 stay BLOCKED).
"""

from __future__ import annotations

import io
import wave

import numpy as np
import pytest

from peter.voice import denoise as vd

SR = 16000
DUR = 2.0


def _tones(sr: int = SR, dur: float = DUR) -> np.ndarray:
    t = np.arange(int(sr * dur)) / sr
    return (0.5 * np.sin(2 * np.pi * 440 * t)
            + 0.3 * np.sin(2 * np.pi * 880 * t)
            + 0.2 * np.sin(2 * np.pi * 1320 * t))


def _noisy(clean: np.ndarray, target_snr_db: float,
           seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """(noisy signal, pure noise clip) at ``target_snr_db``.

    The noise clip is a separate draw from the same seeded RNG —
    the noise-only sample a real denoiser profiles before speech.
    """
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(len(clean))
    scale = np.sqrt(np.sum(clean ** 2)
                    / (10 ** (target_snr_db / 10) * np.sum(noise ** 2)))
    noise_clip = rng.standard_normal(SR // 2) * scale
    return clean + noise * scale, noise_clip


def _wav_bytes(samples: np.ndarray, sr: int = SR) -> bytes:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sr)
        wav.writeframes(pcm.tobytes())
    return buffer.getvalue()


def _wav_samples(wav_bytes: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
        return np.frombuffer(
            wav.readframes(wav.getnframes()), dtype=np.int16
        ).astype(np.float64) / 32768.0


# -- helpers -------------------------------------------------------------------

def test_snr_db_known_values() -> None:
    clean = _tones()
    noisy, _ = _noisy(clean, 10.0)
    assert vd.snr_db(clean, noisy) == pytest.approx(10.0, abs=0.05)
    assert vd.snr_db(clean, clean) > 100.0  # identical -> ~infinite
    with pytest.raises(ValueError):
        vd.snr_db(clean, clean[:100])  # shape mismatch
    with pytest.raises(ValueError):
        vd.snr_db(np.array([]), np.array([]))


def test_denoise_with_no_gain_is_identity() -> None:
    """alpha=0 + floor=1.0 means gain 1 everywhere: the STFT round
    trip itself must be lossless (guards the edge-padding fix)."""
    clean = _tones()
    out = vd.denoise(clean, alpha=0.0, spectral_floor=1.0)
    assert out.shape == clean.shape
    assert np.max(np.abs(out - clean)) < 1e-6


def test_estimate_noise_profile_shape() -> None:
    rng = np.random.default_rng(7)
    profile = vd.estimate_noise_profile(rng.standard_normal(SR))
    assert profile.shape == (257,)  # 512-point FFT -> 257 bins
    assert np.all(profile > 0)
    with pytest.raises(ValueError):
        vd.estimate_noise_profile(np.array([]))


# -- measured improvement: noise-profile mode -----------------------------------

@pytest.mark.parametrize("target_snr", [5, 10, 20])
def test_denoise_improves_snr_with_noise_profile(target_snr) -> None:
    clean = _tones()
    noisy, noise_clip = _noisy(clean, target_snr)
    result = vd.measure_denoise(clean, noisy, noise_clip=noise_clip)
    assert result["mode"] == "noise-profile"
    assert result["snr_before_db"] == pytest.approx(target_snr, abs=0.05)
    # Measured 1 Dec 2026: +8.12 / +8.05 / +7.63 dB. The bar is
    # +5 dB, well below the measured gain, so a regression shows.
    assert result["improvement_db"] > 5.0
    assert result["snr_after_db"] > result["snr_before_db"]


# -- measured improvement: blind mode --------------------------------------------

@pytest.mark.parametrize("target_snr", [5, 10, 20])
def test_denoise_improves_snr_blind(target_snr) -> None:
    clean = _tones()
    noisy, _ = _noisy(clean, target_snr)
    result = vd.measure_denoise(clean, noisy)
    assert result["mode"] == "blind"
    assert result["improvement_db"] > 0.0


# -- WAV path + edge cases ---------------------------------------------------------

def test_denoise_wav_bytes_round_trip_and_improvement() -> None:
    clean = _tones()
    noisy, noise_clip = _noisy(clean, 10.0)
    profile = vd.estimate_noise_profile(noise_clip)
    out_bytes = vd.denoise_wav_bytes(_wav_bytes(noisy),
                                     noise_profile=profile)
    out = _wav_samples(out_bytes)
    assert out.shape == clean.shape
    assert vd.snr_db(clean, out) > vd.snr_db(clean, noisy) + 5.0


def test_denoise_wav_bytes_rejects_stereo() -> None:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SR)
        wav.writeframes(b"\x00\x00" * 2 * SR)
    with pytest.raises(ValueError, match="16-bit mono"):
        vd.denoise_wav_bytes(buffer.getvalue())


def test_denoise_edge_cases() -> None:
    assert vd.denoise(np.array([])).size == 0
    short = np.array([0.1, -0.2, 0.3])
    assert np.array_equal(vd.denoise(short), np.clip(short, -1.0, 1.0))
    with pytest.raises(ValueError, match="non-finite"):
        vd.denoise(np.array([0.1, float("nan")]))
    clean = _tones()
    noisy, _ = _noisy(clean, 10.0)
    with pytest.raises(ValueError, match="noise profile has"):
        vd.denoise(noisy, noise_profile=np.zeros(10))
