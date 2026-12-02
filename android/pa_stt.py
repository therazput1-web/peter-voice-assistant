"""Moved verbatim from android/peter_android.py (Phase 7.1).

Module-level constants/tables, extracted by AST source
segment. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations



_VAD_INSTANCE = None


_VAD_BACKEND = "energy"
import math
import struct
from pa_config import SPEECH_RMS_THRESHOLD
from pa_utils import _mel_filterbank



def rms_int16(data: bytes) -> float:
    """RMS level of little-endian 16-bit PCM bytes. 0.0 for empty data."""
    if not data or len(data) < 2:
        return 0.0
    count = len(data) // 2
    samples = struct.unpack(f"<{count}h", data[: count * 2])
    return math.sqrt(sum(s * s for s in samples) / count)


def rms_of_pcm(data: bytes, sample_width: int = 2) -> float:
    """RMS level of raw PCM bytes (8- or 16-bit samples)."""
    if sample_width == 1:
        if not data:
            return 0.0
        return math.sqrt(sum((b - 128) ** 2 for b in data) / len(data))
    return rms_int16(data)


def wav_pcm_params(data: bytes) -> tuple[int, int] | None:
    """(bytes per sample, channels) from a WAV header, or None.

    Only the canonical 44-byte header is read; anything else returns None
    and the caller falls back to 16-bit mono.
    """
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    audio_format = struct.unpack_from("<H", data, 20)[0]
    channels = struct.unpack_from("<H", data, 22)[0]
    bits = struct.unpack_from("<H", data, 34)[0]
    if audio_format != 1 or channels < 1 or bits not in (8, 16):
        return None
    return (bits // 8, channels)


def wav_header_info(data: bytes) -> tuple[int, int, int] | None:
    """(sample_rate, bytes_per_sample, channels) from a WAV header, or None."""
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    audio_format = struct.unpack_from("<H", data, 20)[0]
    channels = struct.unpack_from("<H", data, 22)[0]
    sample_rate = struct.unpack_from("<I", data, 24)[0]
    bits = struct.unpack_from("<H", data, 34)[0]
    if audio_format != 1 or channels < 1 or bits not in (8, 16):
        return None
    return (sample_rate, bits // 8, channels)


def resample_pcm_16k(pcm: bytes, src_rate: int, channels: int = 1, sample_width: int = 2) -> bytes:
    """Resample raw PCM to 16 kHz mono 16-bit (linear interpolation).

    Input may be 8- or 16-bit, mono or multi-channel (channels are
    averaged). Returns b"" for empty input or an unsupported rate.
    """
    if not pcm or src_rate <= 0:
        return b""
    if sample_width == 1:
        samples = [(b - 128) * 256 for b in pcm]
    else:
        count = len(pcm) // 2
        raw = struct.unpack(f"<{count}h", pcm[: count * 2])
        samples = list(raw)
    if channels > 1 and samples:
        samples = [
            sum(samples[i : i + channels]) // channels
            for i in range(0, len(samples) - channels + 1, channels)
        ]
    if src_rate == 16000:
        return struct.pack(f"<{len(samples)}h", *samples)
    out_count = int(len(samples) * 16000 / src_rate)
    if out_count <= 0:
        return b""
    out = []
    for i in range(out_count):
        pos = i * (len(samples) - 1) / max(out_count - 1, 1)
        lo = int(pos)
        hi = min(lo + 1, len(samples) - 1)
        frac = pos - lo
        out.append(int(samples[lo] * (1 - frac) + samples[hi] * frac))
    return struct.pack(f"<{len(out)}h", *out)


def vad_backend() -> str:
    """'webrtcvad' when the real detector loaded, else 'energy' (RMS fallback)."""
    _ensure_vad()
    return _VAD_BACKEND


def _ensure_vad():
    """Load webrtcvad once (or record that it is missing)."""
    global _VAD_INSTANCE, _VAD_BACKEND
    if _VAD_INSTANCE is not None or _VAD_BACKEND == "missing":
        return
    try:
        import webrtcvad

        _VAD_INSTANCE = webrtcvad.Vad(2)
        _VAD_BACKEND = "webrtcvad"
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError, TypeError):
        _VAD_BACKEND = "missing"


def reset_vad() -> None:
    """Drop the cached VAD detector so the next call builds a fresh one.

    The WebRTC detector carries filter state between frames: after a
    loud frame, the next few silence frames still classify as speech
    (about 100 ms of hangover). That is what continuous listening
    wants — a live stream is one unbroken sequence — but it makes
    ``vad_is_speech`` order-dependent across unrelated uses, so a
    fresh listening session (and the VAD tests) reset first. The live
    monitor keeps using the shared instance between resets.
    """
    global _VAD_INSTANCE, _VAD_BACKEND
    _VAD_INSTANCE = None
    _VAD_BACKEND = "energy"


def vad_is_speech(frame_16k: bytes) -> bool:
    """True when a 20 ms frame of 16 kHz mono 16-bit PCM contains speech.

    Falls back to the RMS loudness check when webrtcvad is not installed.
    """
    _ensure_vad()
    if _VAD_INSTANCE is not None:
        try:
            return bool(_VAD_INSTANCE.is_speech(frame_16k, 16000))
        except Exception:  # noqa: BLE001 - is_speech raises webrtcvad.Error, which the public webrtcvad package does not export
            pass
    return rms_int16(frame_16k) >= SPEECH_RMS_THRESHOLD


def compute_fbank(pcm: bytes, sample_rate: int = 16000, n_mels: int = 80):
    """Log-Mel filterbank features for 16-bit mono PCM. Shape (T, 80)."""
    import numpy as np

    samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32)
    if len(samples) == 0:
        return np.zeros((0, n_mels), dtype=np.float32)
    samples = np.append(samples[0], samples[1:] - 0.97 * samples[:-1])
    frame_length, frame_step = 400, 160
    n_fft = 512
    if len(samples) < frame_length:
        samples = np.pad(samples, (0, frame_length - len(samples)))
    num_frames = 1 + (len(samples) - frame_length) // frame_step
    frames = np.lib.stride_tricks.sliding_window_view(samples, frame_length)[::frame_step][:num_frames]
    window = np.hamming(frame_length).astype(np.float32)
    frames = frames * window
    spectrum = np.abs(np.fft.rfft(frames, n=n_fft, axis=1)) ** 2
    filters = _mel_filterbank(n_mels, n_fft, sample_rate)
    mel_energy = np.maximum(spectrum @ filters.T, 1e-10)
    return np.log(mel_energy).astype(np.float32)


def cosine_similarity(a, b) -> float:
    """Cosine similarity of two embedding vectors (0..1 for same direction)."""
    import numpy as np

    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)
