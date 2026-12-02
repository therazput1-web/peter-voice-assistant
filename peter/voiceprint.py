"""Speaker verification for sensitive actions (v3.3.0, EXPERIMENTAL).

UPI payments, calls, SMS sending and expense deletion are sensitive:
today they are guarded by the optional PIN lock only. This module adds
a voice check — "is the person speaking actually the user?" — using a
real on-device speaker-embedding model (WeSpeaker ResNet34 trained on
VoxCeleb, ONNX, free, no key, no cloud):

* :class:`Voiceprint` loads the model from ``PETER_VOICEPRINT_MODEL``,
  ``~/.peter/voxceleb_resnet34_LM.onnx`` or ``models/`` in the project.
  The model file (~26 MB) is downloaded once by the user (see README)
  and is never in the repo.
* Enrollment ("meri awaaz seekho") records ~3 short samples, averages
  their embeddings and stores ONLY the 256-number embedding in a
  local-only ``voiceprint.json`` (gitignored, never pushed). No audio
  is kept.
* Verification compares a fresh sample's embedding with the stored one
  (cosine similarity, threshold 0.55). It FAILS CLOSED: when the model
  is missing, or no voiceprint is enrolled, the caller falls back to
  the existing PIN gate — it never pretends a voice check passed.
* Honest limits: this was validated on synthetic voices in this VM
  only — real accuracy on the user's voice needs his enrollment on his
  own phone. Noisy rooms and colds lower accuracy; the PIN gate stays
  as the backup. The embedding backend is injectable for tests.
"""

from __future__ import annotations

import json
import logging
import math
import os

import numpy as np

log = logging.getLogger(__name__)

VOICEPRINT_FILE = "voiceprint.json"
MODEL_FILE_NAMES = ("voxceleb_resnet34_LM.onnx", "wespeaker_resnet34_LM.onnx")
MODEL_BASE = os.path.join(os.path.expanduser("~"), ".peter")
EMBEDDING_DIM = 256
# Cosine similarity at/above this counts as "the same speaker".
# Cosine similarity at or above this counts as the same speaker.
# Standard ECAPA operating point. EXPERIMENTAL: on synthetic Google
# TTS voices (all one engine family) a different locale still scored
# 0.82, so treat the voice check as an extra layer, NOT strong
# security — the PIN gate remains the real protection, and the check
# fails closed (refuses) whenever it cannot verify.
VERIFY_THRESHOLD = 0.70
ENROLL_SAMPLES = 3


def find_model(model_path: str | None = None, project_root: str | None = None) -> str | None:
    """Path of a WeSpeaker ONNX model, or None."""
    candidates: list[str] = []
    if model_path:
        candidates.append(model_path)
    env_path = os.environ.get("PETER_VOICEPRINT_MODEL", "").strip()
    if env_path:
        candidates.append(env_path)
    candidates.extend(os.path.join(MODEL_BASE, name) for name in MODEL_FILE_NAMES)
    if project_root:
        for name in MODEL_FILE_NAMES:
            candidates.append(os.path.join(project_root, "models", name))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


# --------------------------------------------------------------------------
# 80-dim log-Mel filterbank (Kaldi-style, numpy only) — the exact features
# the WeSpeaker model was trained on. Consistent between enrollment and
# verification matters more than the last decimal of the recipe.
# --------------------------------------------------------------------------

def _mel_filterbank(n_mels: int = 80, n_fft: int = 512, sample_rate: int = 16000,
                    low_hz: float = 20.0, high_hz: float = 8000.0) -> np.ndarray:
    """(n_mels, n_fft//2+1) triangular mel filter weights."""
    def hz_to_mel(hz: float) -> float:
        return 2595.0 * math.log10(1.0 + hz / 700.0)

    def mel_to_hz(mel: float | np.ndarray) -> float | np.ndarray:
        # Also applied element-wise to the ndarray of mel points
        # below (numpy overloads **), hence the wider signature.
        return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)

    mel_points = np.linspace(hz_to_mel(low_hz), hz_to_mel(high_hz), n_mels + 2)
    hz_points = mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz_points / sample_rate).astype(int)
    filters = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, centre, right = bins[m - 1], bins[m], bins[m + 1]
        for k in range(left, centre):
            filters[m - 1, k] = (k - left) / max(1, centre - left)
        for k in range(centre, right):
            filters[m - 1, k] = (right - k) / max(1, right - centre)
    return filters


def compute_fbank(pcm: bytes, sample_rate: int = 16000, n_mels: int = 80) -> np.ndarray:
    """Log-Mel filterbank features for 16-bit mono PCM. Shape (T, 80)."""
    samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32)
    if len(samples) == 0:
        return np.zeros((0, n_mels), dtype=np.float32)
    # Pre-emphasis, then 25 ms frames every 10 ms (Hamming window).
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
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def load_voiceprint(path: str) -> dict | None:
    """Stored enrollment ({"embedding": [...], ...}) or None."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    embedding = data.get("embedding")
    if not isinstance(embedding, list) or len(embedding) != EMBEDDING_DIM:
        return None
    return data


def save_voiceprint(path: str, embedding, samples: int = ENROLL_SAMPLES) -> bool:
    """Store an enrollment embedding (numbers only, no audio).

    v3.6.0 (A13): the file is set to mode 0600 — an embedding is
    biometric data, even though it is only numbers.
    """
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {"embedding": [float(v) for v in embedding], "samples": int(samples)},
                f,
            )
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return True
    except OSError:
        return False


class Voiceprint:
    """Enroll + verify a speaker with a WeSpeaker ONNX embedding model.

    ``embed_fn`` is an injectable ``pcm-bytes -> embedding`` used by
    tests; when None the real ONNX model is used. ``available()`` is
    True only when an embedding backend exists.
    """

    def __init__(self, model_path: str | None = None, project_root: str | None = None,
                 embed_fn=None):
        self.model_path = find_model(model_path, project_root)
        self._session = None
        self._embed_fn = embed_fn
        self.backend = "none"
        if embed_fn is not None:
            self.backend = "stub"
            return
        if self.model_path is None:
            return
        try:
            import onnxruntime as ort

            self._session = ort.InferenceSession(
                self.model_path, providers=["CPUExecutionProvider"]
            )
            self.backend = "wespeaker"
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad (verified by probe): onnxruntime raises pybind11 errors (NoSuchFile, InvalidArgument, ...) that subclass Exception directly with no common base, and none is reachable as ort.<Name>
            log.warning("Could not load the speaker model (%s).", exc)
            self._session = None

    def available(self) -> bool:
        """True when an embedding backend is ready."""
        return self._session is not None or self._embed_fn is not None

    def embed(self, pcm: bytes) -> list[float] | None:
        """256-dim L2-normalised embedding for 16-bit mono PCM, or None."""
        if self._embed_fn is not None:
            try:
                result = self._embed_fn(pcm)
                return [float(v) for v in result] if result is not None else None
            except Exception:  # noqa: BLE001 - DELIBERATE broad: the embed fn is injected; ANY stub failure means "no embedding"
                log.exception("Stub embedding failed.")
                return None
        if self._session is None or not pcm:
            return None
        try:
            feats = compute_fbank(pcm)
            if feats.shape[0] == 0:
                return None
            outputs = self._session.run(
                None, {"feats": feats[np.newaxis, :, :].astype(np.float32)}
            )
            embedding = np.asarray(outputs[0][0], dtype=np.float64)
            norm = float(np.linalg.norm(embedding))
            if norm == 0:
                return None
            return (embedding / norm).tolist()
        except Exception:  # noqa: BLE001 - DELIBERATE broad (verified by probe): onnxruntime session.run raises pybind11 errors (RuntimeException, InvalidArgument, ...) with no common typed base
            log.exception("Speaker embedding failed.")
            return None

    def enroll(self, samples: list[bytes]) -> list[float] | None:
        """Average the embeddings of ``samples`` into one voiceprint."""
        embeddings = []
        for sample in samples:
            embedding = self.embed(sample)
            if embedding is not None:
                embeddings.append(np.asarray(embedding, dtype=np.float64))
        if not embeddings:
            return None
        mean = np.mean(embeddings, axis=0)
        norm = float(np.linalg.norm(mean))
        if norm == 0:
            return None
        return (mean / norm).tolist()

    def verify(self, pcm: bytes, stored_embedding, threshold: float = VERIFY_THRESHOLD) -> tuple[bool, float]:
        """(matched, score) for a fresh sample against the enrollment."""
        embedding = self.embed(pcm)
        if embedding is None or not stored_embedding:
            return False, 0.0
        score = cosine_similarity(embedding, stored_embedding)
        return score >= threshold, score
