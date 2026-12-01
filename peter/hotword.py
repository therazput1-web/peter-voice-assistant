"""Real hotword detection for "Hey Peter" (v3.3.0).

The v3.2.0 phone wake word was an energy-gated spotter: it recorded
2-second bursts and recognised the loud ones, so a loud TV could wake
Peter. This module replaces it with a real on-device wake-word model
using OpenWakeWord (free, on-device, no key, no cloud):

* :class:`HotwordDetector` wraps ``openwakeword.model.Model`` when the
  package is installed AND a ``hey-peter`` ONNX model file exists.
  Model search order: ``PETER_HOTWORD_MODEL`` env var, then
  ``~/.peter/hey-peter.onnx``, then ``models/hey-peter.onnx`` next to
  the project. ``backend`` is ``"openwakeword"`` when the model is
  loaded, ``"none"`` otherwise.
* When no model is present the detector reports ``available() == False``
  and the caller falls back to the old energy spotter (v3.2.0) — the
  wake word is never faked as "listening for a model" when none exists.
* :func:`train_hotword_model` (used by ``scripts/train_hotword.py``)
  trains a small model from folders of WAV clips: positives are
  "Hey Peter" clips, negatives are anything else. It extracts the same
  mel-spectrogram features OpenWakeWord's own preprocessor produces
  and fits a small MLP, then writes an ONNX model with the exact input
  shape OpenWakeWord's ``Model`` expects — ``(1, 16, 96)`` float32 —
  and a single sigmoid score output. A model trained on synthetic TTS
  voices is NOT the same as one trained on the user's voice; the training
  script validates on held-out clips and prints the true-positive /
  false-positive rates instead of hiding them.

The model file itself is small (~200 KB) and lives in the repo under
``models/`` when one ships; the user's own recordings never leave his
device.
"""

from __future__ import annotations

import logging
import os

import numpy as np

log = logging.getLogger(__name__)

# Where the user keeps a downloaded / trained model (outside the repo).
MODEL_DIR_NAMES = ("hey-peter.onnx", "hey_peter.onnx")
MODEL_BASE = os.path.join(os.path.expanduser("~"), ".peter")

# OpenWakeWord models take 16 frames of 96 mel+embedding features.
MODEL_FRAMES = 16
MODEL_FEATURES = 96
# Score above this counts as "Hey Peter" (same scale as OWW, 0..1).
# Tuned on the held-out validation of the shipped TTS-trained model
# (see README): at 0.7 the held-out TPR was 1.00 and FAR 0.08, while
# at 0.5 the FAR was 0.25. Override with PETER_HOTWORD_THRESHOLD.
DEFAULT_THRESHOLD = 0.7


def find_model(model_path: str | None = None, project_root: str | None = None) -> str | None:
    """Path of a usable "hey peter" ONNX model, or None.

    Checks the explicit path first, then ``PETER_HOTWORD_MODEL``, then
    ``~/.peter/hey-peter.onnx``, then ``models/hey-peter.onnx`` in the
    project.
    """
    candidates: list[str] = []
    if model_path:
        candidates.append(model_path)
    env_path = os.environ.get("PETER_HOTWORD_MODEL", "").strip()
    if env_path:
        candidates.append(env_path)
    candidates.extend(os.path.join(MODEL_BASE, name) for name in MODEL_DIR_NAMES)
    if project_root:
        candidates.append(os.path.join(project_root, "models", "hey-peter.onnx"))
        candidates.append(os.path.join(project_root, "models", "hey_peter.onnx"))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


class HotwordDetector:
    """Score 16 kHz mono PCM for "Hey Peter" with a real model.

    ``available()`` is True only when OpenWakeWord is installed AND a
    model file was found. ``score(pcm)`` takes int16 PCM bytes (any
    length, fed in 1280-sample / 80 ms chunks like the streaming loop)
    and returns the highest model score seen (0..1), or 0.0 when the
    model is unavailable.
    """

    def __init__(self, model_path: str | None = None, project_root: str | None = None,
                 threshold: float = DEFAULT_THRESHOLD):
        env_threshold = os.environ.get("PETER_HOTWORD_THRESHOLD", "").strip()
        if env_threshold:
            try:
                threshold = float(env_threshold)
            except ValueError:
                pass
        self.threshold = threshold
        self.model_path = find_model(model_path, project_root)
        self._model = None
        self.backend = "none"
        if self.model_path is None:
            log.info("No 'hey peter' hotword model found — hotword is unavailable.")
            return
        try:
            from openwakeword.model import Model as _OWWModel

            self._model = _OWWModel(wakeword_model_paths=[self.model_path])
            self.backend = "openwakeword"
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad (verified by probe): openwakeword wraps onnxruntime, whose load errors (NoSuchFile, ...) subclass Exception directly with no common base
            log.warning("Could not load the hotword model (%s).", exc)
            self._model = None
            self.backend = "none"

    def available(self) -> bool:
        """True when a real model is loaded and can score audio."""
        return self._model is not None

    def score(self, pcm: bytes) -> float:
        """Highest "Hey Peter" score in ``pcm`` (16-bit mono, 16 kHz).

        OpenWakeWord scores streaming audio: it needs ~1.3 s of audio
        before a full 16-frame window exists, so a short clip is padded
        with a second of silence on each side first. In the live loop
        the model's buffer fills up on its own across calls.
        """
        if self._model is None or not pcm:
            return 0.0
        samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16)
        if len(samples) < 1280:
            return 0.0
        pad = np.zeros(16000, dtype=np.int16)
        samples = np.concatenate([pad, samples, pad])
        best = 0.0
        try:
            for start in range(0, len(samples) - 1279, 1280):
                chunk = samples[start:start + 1280]
                result = self._model.predict(chunk)
                for value in result.values():
                    # Scores come back as numpy scalars, not plain
                    # floats — coerce instead of isinstance-checking.
                    try:
                        best = max(best, float(value))
                    except (TypeError, ValueError):
                        continue
        except Exception:  # noqa: BLE001 - DELIBERATE broad (verified by probe): openwakeword predict() runs an onnxruntime session, whose errors (RuntimeException, ...) have no common typed base
            log.exception("Hotword scoring failed.")
            return 0.0
        return best

    def is_wake_word(self, pcm: bytes) -> bool:
        """True when the audio scores at or above the threshold."""
        return self.score(pcm) >= self.threshold


def train_hotword_model(
    positive_clips: list[np.ndarray],
    negative_clips: list[np.ndarray],
    sample_rate: int = 16000,
    hidden_units: int = 32,
    random_state: int = 0,
) -> dict | None:
    """Train a small "hey peter" model from WAV clips.

    ``positive_clips`` are 16 kHz mono int16 arrays containing the wake
    phrase; ``negative_clips`` are anything else. Features come from
    OpenWakeWord's own preprocessor (16 frames x 96 features per
    window), a small MLP is fitted, and the function returns
    ``{"coefs": [...], "intercepts": [...]}`` — plain weight lists that
    :func:`save_hotword_onnx` turns into an ONNX file. Returns None when
    the clips are too few to train on, or OpenWakeWord is missing.
    """
    try:
        from openwakeword.utils import AudioFeatures
    except (ImportError, OSError, RuntimeError, AttributeError, ValueError):
        log.warning("openwakeword is not installed — cannot train a hotword model.")
        return None
    from sklearn.neural_network import MLPClassifier

    features = AudioFeatures()
    X: list[np.ndarray] = []
    y: list[int] = []
    for clip in positive_clips:
        windows = _windows_for_clip(features, clip, positive=True)
        X.extend(windows)
        y.extend([1] * len(windows))
    for clip in negative_clips:
        windows = _windows_for_clip(features, clip, positive=False)
        X.extend(windows)
        y.extend([0] * len(windows))
    if len(set(y)) < 2 or len(X) < 20:
        log.warning("Not enough clips to train a hotword model.")
        return None
    matrix = np.asarray(X, dtype=np.float32)
    labels = np.asarray(y, dtype=int)
    model = MLPClassifier(
        hidden_layer_sizes=(hidden_units,),
        activation="relu",
        max_iter=300,
        early_stopping=True,
        random_state=random_state,
    )
    model.fit(matrix, labels)
    return {
        "coefs": [c.tolist() for c in model.coefs_],
        "intercepts": [b.tolist() for b in model.intercepts_],
        "classes": [int(c) for c in model.classes_],
    }


def _windows_for_clip(features, clip: np.ndarray, positive: bool) -> list[np.ndarray]:
    """Feature windows for one clip.

    Features come from ``AudioFeatures._get_embeddings`` (offline, no
    streaming state): each embedding row covers ~0.78 s of audio and
    steps ~0.08 s. A window is 16 consecutive rows (the exact shape
    OpenWakeWord's ``Model`` feeds a hotword network). The clip is
    padded with 1 second of silence on both sides, so for a positive
    clip the phrase sits in the middle: windows overlapping the phrase
    by >= 0.3 s are positive. For a negative clip a spread of windows
    is returned (all negative).
    """
    if clip is None or len(clip) == 0:
        return []
    pad = np.zeros(16000, dtype=np.int16)
    audio = np.concatenate([pad, np.asarray(clip, dtype=np.int16), pad])
    try:
        embeddings = np.asarray(features._get_embeddings(audio), dtype=np.float32)
    except Exception:  # noqa: BLE001 - DELIBERATE broad (verified by probe): openwakeword feature extraction runs onnxruntime, whose errors have no common typed base
        log.exception("Could not extract hotword features for a clip.")
        return []
    if embeddings.ndim != 2 or embeddings.shape[0] < MODEL_FRAMES:
        return []
    # Each embedding row steps ~0.08 s; row i covers [i*0.08, i*0.08+0.78].
    # The clip sits in the middle of 1 s of silence on each side, so a
    # window's audio span is known — and windows that are (near-)silent
    # must NOT be used as negatives, or the model just learns
    # "speech vs silence" and fires on every voice.
    phrase_start = 1.0
    phrase_end = 1.0 + max(0.5, len(clip) / 16000.0)
    audio = np.asarray(audio, dtype=np.float64)

    def _rms(start_s: float, end_s: float) -> float:
        lo = max(0, int(start_s * 16000))
        hi = min(len(audio), int(end_s * 16000))
        if hi <= lo:
            return 0.0
        return float(np.sqrt(np.mean(audio[lo:hi] ** 2)))

    windows = []
    for start in range(0, embeddings.shape[0] - MODEL_FRAMES + 1):
        window_start = start * 0.08
        window_end = window_start + 0.78
        if positive:
            overlap = min(window_end, phrase_end) - max(window_start, phrase_start)
            if overlap < 0.3:
                continue
            windows.append(embeddings[start:start + MODEL_FRAMES].reshape(-1))
            if len(windows) >= 6:
                break
        elif start % 3 == 0:
            if _rms(window_start, window_end) < 300:
                continue  # (near-)silence: not a useful negative
            windows.append(embeddings[start:start + MODEL_FRAMES].reshape(-1))
    return windows


def save_hotword_onnx(weights: dict, out_path: str) -> bool:
    """Write trained MLP weights as an OpenWakeWord-compatible ONNX file.

    Input ``(1, 16, 96)`` float32, output a single sigmoid score
    ``(1, 1)`` — the exact contract ``openwakeword.model.Model``
    expects. Returns True on success.
    """
    try:
        import onnx
        from onnx import helper, numpy_helper
    except (ImportError, AttributeError):
        # AttributeError: a half-broken `onnx` install (e.g. an
        # ml_dtypes wheel built for a newer numpy) raises on import
        # instead of ImportError — it degrades the same way as a
        # missing package: log honestly, never crash the caller.
        log.warning("The 'onnx' package is not installed or unusable — cannot write the model.")
        return False
    try:
        coefs = [np.asarray(c, dtype=np.float32) for c in weights["coefs"]]
        biases = [np.asarray(b, dtype=np.float32) for b in weights["intercepts"]]
        # Flatten (1,16,96) -> (1,1536), then MLP layers, then sigmoid.
        nodes = [
            helper.make_node("Reshape", ["input", "flat_shape"], ["flat"]),
            helper.make_node("MatMul", ["flat", "W0"], ["h0"]),
            helper.make_node("Add", ["h0", "b0"], ["h0b"]),
            helper.make_node("Relu", ["h0b"], ["h1"]),
            helper.make_node("MatMul", ["h1", "W1"], ["out0"]),
            helper.make_node("Add", ["out0", "b1"], ["out1"]),
            helper.make_node("Sigmoid", ["out1"], ["score"]),
        ]
        initializers = [
            numpy_helper.from_array(np.array([1, MODEL_FRAMES * MODEL_FEATURES], dtype=np.int64), "flat_shape"),
            numpy_helper.from_array(coefs[0], "W0"),
            numpy_helper.from_array(biases[0], "b0"),
            numpy_helper.from_array(coefs[1], "W1"),
            numpy_helper.from_array(biases[1], "b1"),
        ]
        graph = helper.make_graph(
            nodes,
            "hey_peter_hotword",
            [
                helper.make_tensor_value_info(
                    "input", onnx.TensorProto.FLOAT, [1, MODEL_FRAMES, MODEL_FEATURES]
                )
            ],
            [
                helper.make_tensor_value_info(
                    "score", onnx.TensorProto.FLOAT, [1, 1]
                )
            ],
            initializers,
        )
        model = helper.make_model(graph, producer_name="peter-hotword")
        model.opset_import[0].version = 13
        onnx.checker.check_model(model)
        onnx.save(model, out_path)
        return True
    except (OSError, RuntimeError, ValueError, AttributeError, TypeError, onnx.checker.ValidationError):
        log.exception("Could not write the hotword ONNX model.")
        return False
