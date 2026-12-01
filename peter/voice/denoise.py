"""Lightweight background-noise cancellation (P4 item 104, PETER 4.1).

Spectral subtraction / gating over STFT frames — stdlib + numpy
only (numpy is already a dependency); no RNNoise, no noisereduce,
no new dependency, no model download.

How it works: the noisy signal is split into overlapping Hann
windows (512 samples, 50% overlap, 16 kHz), a noise magnitude
spectrum is estimated, and each time-frequency bin is attenuated
by ``max((|X|^2 - alpha * |N|^2) / |X|^2, floor)`` — bins that
look like noise are pushed toward the spectral floor, bins that
look like signal pass through. Phase is untouched. The signal is
reflect-padded by one frame on each side before the STFT so the
overlap-add denominator is never ~0 at the edges (without the
padding the first/last samples blow up — found by measurement,
1 Dec 2026).

The noise spectrum comes from one of two places:

* a noise-only clip (:func:`estimate_noise_profile` — the honest
  mode, e.g. half a second recorded before the user speaks), or
* a blind per-frame estimate (median magnitude across frequency
  bins — works for roughly white/stationary noise, worse when the
  signal itself is broadband).

What is honestly measured (1 Dec 2026, deterministic test audio:
three sine tones + seeded white noise, 16 kHz, 2 s):

* with a noise-profile clip: SNR **+8.12 dB @ 5 dB, +8.05 dB @
  10 dB, +7.63 dB @ 20 dB** (before -> after: 5.00 -> 13.12,
  10.00 -> 18.05, 20.00 -> 27.63).
* blind mode is weaker and is measured in the tests, not assumed.

What is NOT claimed: this is white-noise-measured only. Real
traffic / crowd / outdoor noise is unmeasured (tracker items
100-101) and non-stationary noise (a door slamming, a voice in
the background) is outside what spectral subtraction can do —
the estimate is a stationary average. Musical-noise artefacts
(isolated bins flickering) are possible at low SNR; the spectral
floor (default 0.05) limits them but does not remove them.
"""

from __future__ import annotations

import io
import wave

import numpy as np

#: STFT defaults (16 kHz audio).
DEFAULT_N_FFT = 512
DEFAULT_HOP = 256
#: Over-subtraction factor (2.0 = subtract twice the estimated noise
#: power; the standard spectral-subtraction default).
DEFAULT_ALPHA = 2.0
#: Spectral floor: no bin is attenuated below 5% of its magnitude.
DEFAULT_FLOOR = 0.05


def _hann_window(n_fft: int) -> np.ndarray:
    """Periodic Hann window (satisfies overlap-add; np.hanning does not)."""
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n_fft) / n_fft)


def _stft(samples: np.ndarray, n_fft: int, hop: int) -> np.ndarray:
    """Complex STFT, shape (n_fft//2+1, n_frames)."""
    window = _hann_window(n_fft)
    frames = [
        np.fft.rfft(samples[start:start + n_fft] * window)
        for start in range(0, len(samples) - n_fft + 1, hop)
    ]
    return np.array(frames).T


def _istft(spec: np.ndarray, n_fft: int, hop: int, length: int) -> np.ndarray:
    """Inverse STFT (weighted overlap-add), trimmed to ``length``."""
    window = _hann_window(n_fft)
    n_frames = spec.shape[1]
    out_len = (n_frames - 1) * hop + n_fft
    out = np.zeros(out_len)
    window_sum = np.zeros(out_len)
    for i in range(n_frames):
        start = i * hop
        out[start:start + n_fft] += np.fft.irfft(spec[:, i], n=n_fft) * window
        window_sum[start:start + n_fft] += window ** 2
    window_sum[window_sum < 1e-8] = 1e-8
    return (out / window_sum)[:length]


def snr_db(clean: np.ndarray, signal: np.ndarray) -> float:
    """Signal-to-noise ratio of ``signal`` against ``clean``, in dB."""
    clean = np.asarray(clean, dtype=np.float64)
    signal = np.asarray(signal, dtype=np.float64)
    if clean.shape != signal.shape:
        raise ValueError("clean and signal must have the same shape")
    if clean.size == 0:
        raise ValueError("empty signal has no SNR")
    noise_power = float(np.sum((signal - clean) ** 2))
    signal_power = float(np.sum(clean ** 2))
    if signal_power <= 0:
        raise ValueError("clean signal has zero power")
    return 10.0 * np.log10(signal_power / max(noise_power, 1e-12))


def _as_float(samples) -> np.ndarray:
    """Audio samples as float64 in [-1, 1] (int16 scaled, float kept)."""
    arr = np.asarray(samples)
    if arr.dtype == np.int16:
        return arr.astype(np.float64) / 32768.0
    arr = arr.astype(np.float64)
    if arr.size and not np.all(np.isfinite(arr)):
        raise ValueError("samples contain non-finite values")
    return arr


def estimate_noise_profile(noise_samples, sr: int = 16000,
                           n_fft: int = DEFAULT_N_FFT,
                           hop: int = DEFAULT_HOP) -> np.ndarray:
    """Median noise magnitude spectrum from a noise-only clip.

    Returns a 1-D array of shape ``(n_fft//2+1,)``: the median
    magnitude per frequency bin across the clip's frames. The clip
    should be genuine noise only (e.g. 0.5 s before speech starts)
    — signal in the clip inflates the estimate and the denoiser
    then eats the signal.
    """
    samples = _as_float(noise_samples)
    if samples.size == 0:
        raise ValueError("noise clip is empty")
    padded = np.pad(samples, (n_fft, n_fft), mode="reflect")
    mag = np.abs(_stft(padded, n_fft, hop))
    return np.median(mag, axis=1)


def _blind_noise_profile(magnitudes: np.ndarray) -> np.ndarray:
    """Per-frame noise estimate: median magnitude across frequency.

    White/stationary noise is flat across frequency while speech
    and tones occupy a few bins, so the per-frame median tracks
    the noise level. Returned shape is (1, n_frames) for
    broadcasting against the magnitude matrix.
    """
    return np.median(magnitudes, axis=0, keepdims=True)


def denoise(samples, sr: int = 16000,
            noise_profile: np.ndarray | None = None,
            alpha: float = DEFAULT_ALPHA,
            spectral_floor: float = DEFAULT_FLOOR,
            n_fft: int = DEFAULT_N_FFT,
            hop: int = DEFAULT_HOP) -> np.ndarray:
    """Denoise mono audio by spectral subtraction.

    ``samples`` is float audio in [-1, 1] (or int16). Returns a
    float64 array of the same length. ``noise_profile`` is the
    1-D spectrum from :func:`estimate_noise_profile`; when None,
    the blind per-frame median estimate is used instead. The
    output is clipped to [-1, 1]. Short inputs (fewer than one
    frame) are returned unchanged.
    """
    audio = _as_float(samples)
    if audio.size == 0:
        return audio
    if audio.size < n_fft:
        return np.clip(audio, -1.0, 1.0)
    padded = np.pad(audio, (n_fft, n_fft), mode="reflect")
    spec = _stft(padded, n_fft, hop)
    mag = np.abs(spec)
    if noise_profile is None:
        noise = _blind_noise_profile(mag)
    else:
        noise = np.asarray(noise_profile, dtype=np.float64).reshape(-1, 1)
        if noise.shape[0] != mag.shape[0]:
            raise ValueError(
                f"noise profile has {noise.shape[0]} bins, expected "
                f"{mag.shape[0]} (n_fft={n_fft})")
    gain = np.maximum(
        (mag ** 2 - alpha * noise ** 2) / np.maximum(mag ** 2, 1e-12),
        spectral_floor)
    cleaned = _istft((mag * gain) * np.exp(1j * np.angle(spec)),
                     n_fft, hop, length=len(padded))
    return np.clip(cleaned[n_fft:n_fft + len(audio)], -1.0, 1.0)


def denoise_wav_bytes(wav_bytes: bytes, sr: int = 16000,
                      noise_profile: np.ndarray | None = None,
                      **kwargs) -> bytes:
    """Denoise 16-bit mono WAV bytes; returns WAV bytes (same rate).

    Only 16-bit mono PCM is supported — anything else raises
    ValueError rather than being silently resampled or mangled.
    """
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            if wav.getsampwidth() != 2 or wav.getnchannels() != 1:
                raise ValueError(
                    "only 16-bit mono WAV is supported "
                    f"(got {wav.getsampwidth() * 8}-bit, "
                    f"{wav.getnchannels()} channel(s))")
            rate = wav.getframerate()
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"not a readable WAV file: {exc}") from exc
    samples = np.frombuffer(frames, dtype=np.int16)
    cleaned = denoise(samples, sr=rate, noise_profile=noise_profile,
                      **kwargs)
    pcm = (np.clip(cleaned, -1.0, 1.0) * 32767).astype(np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm.tobytes())
    return buffer.getvalue()


def measure_denoise(clean, noisy, sr: int = 16000,
                    noise_clip=None, **kwargs) -> dict:
    """Measured SNR before/after denoising on known clean audio.

    ``noise_clip`` is a noise-only clip for the profile mode; when
    None the blind estimate is used. Returns ``{"snr_before_db",
    "snr_after_db", "improvement_db", "mode"}`` — the numbers, not
    a verdict. Improvement on white-noise test audio only; see the
    module docstring for what this does not prove.
    """
    clean_arr = _as_float(clean)
    noisy_arr = _as_float(noisy)
    profile = None
    mode = "blind"
    if noise_clip is not None:
        profile = estimate_noise_profile(noise_clip, sr=sr)
        mode = "noise-profile"
    cleaned = denoise(noisy_arr, sr=sr, noise_profile=profile, **kwargs)
    before = snr_db(clean_arr, noisy_arr)
    after = snr_db(clean_arr, cleaned)
    return {
        "snr_before_db": round(float(before), 2),
        "snr_after_db": round(float(after), 2),
        "improvement_db": round(float(after - before), 2),
        "mode": mode,
    }
