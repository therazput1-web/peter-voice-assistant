"""Wake-word retrain evaluation harness (PETER 4.0, Phase 4 prep).

Scores a candidate "Hey Peter" wake-word model on recorded WAV clips and
decides whether it is shippable. It does NOT train a model and does NOT
claim a retrained model exists: the actual retrain needs the user's own
voice recordings (see ``docs/voice/retrain-harness.md``).

What it does
------------
* Loads 16 kHz mono WAV clips from a positives folder ("Hey Peter",
  quiet + noisy) and a negatives folder (ordinary speech, silence, fan
  noise — and, crucially, confusable phrases such as "peter pan").
* Scores every clip with a scorer (default: the project's
  :class:`peter.hotword.HotwordDetector` wrapping an OpenWakeWord ONNX
  model; any ``score(pcm) -> float`` callable can be injected, which is
  how the tests drive it without a model file).
* Reports true-positive rate (TPR), false-alarm rate (FAR), the
  "peter pan" confusable false-trigger rate, and the worst offenders.
* Enforces the ship thresholds — TPR >= 0.90, FAR <= 0.05,
  "peter pan" false-trigger rate < 0.50 — and exits non-zero when a
  candidate fails them. Raising the score threshold to game the FAR is
  not a fix: if "peter pan" still triggers, record more "peter pan"
  negatives and retrain.

Clip format: 16 kHz, mono, 16-bit PCM WAV, 0.5–3.0 s long. Anything else
is reported as a dataset error instead of being silently resampled.

Usage:
    python -m peter.voice.retrain --positives DIR --negatives DIR
    python -m peter.voice.retrain --positives DIR --negatives DIR \\
        --model ~/.peter/hey-peter.onnx --threshold 0.7 --out report.json

Exit codes: 0 = ship thresholds met, 1 = thresholds failed,
2 = usage / dataset / scorer error.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import wave
from dataclasses import dataclass, field

import numpy as np

# Ship thresholds for a retrained wake-word model. These are the bar a
# candidate must clear before it replaces the shipped model; they are
# deliberately stricter than the v3.6.0 TTS-trained baseline
# (TPR 1.00, FAR 0.33, "peter pan" ~0.97 at threshold 0.7), which fails
# on FAR and on "peter pan" by a wide margin.
SHIP_TPR_MIN = 0.90
SHIP_FAR_MAX = 0.05
SHIP_PETER_PAN_FAR_MAX = 0.50

#: Minimum recommended dataset sizes. These are warnings, not hard
#: failures — a small honest dataset beats a large invented one — but a
#: model evaluated on 3 positives proves nothing.
RECOMMENDED_MIN_POSITIVES = 20
RECOMMENDED_MIN_NEGATIVES = 20
RECOMMENDED_MIN_PETER_PAN = 5

EXPECTED_SAMPLE_RATE = 16000
MIN_CLIP_SECONDS = 0.5
MAX_CLIP_SECONDS = 3.0

#: Filename markers (lowercased) that identify a confusable clip, i.e.
#: a negative that sounds like the wake word. Recordings should be
#: named e.g. ``peter-pan-01.wav`` or ``hey-peter-pan-02.wav``.
CONFUSABLE_MARKERS = ("peter-pan", "peterpan", "peter-pan-", "peter_pan")


@dataclass
class ClipScore:
    """One clip and the score the model gave it."""

    path: str
    score: float
    triggered: bool
    duration_s: float


@dataclass
class EvalResult:
    """Everything measured about one candidate model."""

    threshold: float
    positives: list[ClipScore] = field(default_factory=list)
    negatives: list[ClipScore] = field(default_factory=list)
    confusables: list[ClipScore] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def tpr(self) -> float:
        """Fraction of positives that triggered."""
        if not self.positives:
            return 0.0
        return sum(c.triggered for c in self.positives) / len(self.positives)

    @property
    def far(self) -> float:
        """Fraction of negatives that triggered."""
        if not self.negatives:
            return 0.0
        return sum(c.triggered for c in self.negatives) / len(self.negatives)

    @property
    def peter_pan_far(self) -> float:
        """Fraction of confusable ("peter pan") negatives that triggered."""
        if not self.confusables:
            return 0.0
        return sum(c.triggered for c in self.confusables) / len(self.confusables)

    @property
    def worst_negatives(self) -> list[ClipScore]:
        """Negatives sorted by score, worst first."""
        return sorted(self.negatives, key=lambda c: c.score, reverse=True)

    @property
    def missed_positives(self) -> list[ClipScore]:
        """Positives the model failed to detect."""
        return [c for c in self.positives if not c.triggered]

    def to_dict(self) -> dict:
        return {
            "threshold": self.threshold,
            "ship_thresholds": {
                "tpr_min": SHIP_TPR_MIN,
                "far_max": SHIP_FAR_MAX,
                "peter_pan_far_max": SHIP_PETER_PAN_FAR_MAX,
            },
            "positives": len(self.positives),
            "negatives": len(self.negatives),
            "confusables": len(self.confusables),
            "tpr": round(self.tpr, 4),
            "far": round(self.far, 4),
            "peter_pan_far": round(self.peter_pan_far, 4),
            "ship": passes_thresholds(self)[0],
            "failures": passes_thresholds(self)[1],
            "warnings": self.warnings,
            "missed_positives": [c.path for c in self.missed_positives],
            "worst_negatives": [
                {"path": c.path, "score": round(c.score, 4)}
                for c in self.worst_negatives[:10]
            ],
            "scores": {
                "positives": [
                    {"path": c.path, "score": round(c.score, 4)}
                    for c in self.positives
                ],
                "negatives": [
                    {"path": c.path, "score": round(c.score, 4)}
                    for c in self.negatives
                ],
            },
        }


def passes_thresholds(result: EvalResult) -> tuple[bool, list[str]]:
    """Check a result against the ship thresholds.

    Returns ``(ok, failures)`` where ``failures`` names every threshold
    that was missed. A candidate with no confusable clips cannot pass:
    "peter pan" behaviour is unmeasured, not good.
    """
    failures: list[str] = []
    if result.tpr < SHIP_TPR_MIN:
        failures.append(
            f"TPR {result.tpr:.2f} < {SHIP_TPR_MIN:.2f} "
            "(too many real 'Hey Peter' clips missed)"
        )
    if result.far > SHIP_FAR_MAX:
        failures.append(
            f"FAR {result.far:.2f} > {SHIP_FAR_MAX:.2f} "
            "(too many non-wake clips trigger)"
        )
    if not result.confusables:
        failures.append(
            "no confusable ('peter pan') negatives in the dataset — "
            "false-trigger behaviour is unmeasured"
        )
    elif result.peter_pan_far >= SHIP_PETER_PAN_FAR_MAX:
        failures.append(
            f"'peter pan' false-trigger rate {result.peter_pan_far:.2f} "
            f">= {SHIP_PETER_PAN_FAR_MAX:.2f}"
        )
    return (not failures, failures)


def load_wav_mono_16k(path: str) -> tuple[np.ndarray, float]:
    """Load a WAV file as float32 mono PCM in [-1, 1].

    Raises :class:`ValueError` for anything that is not 16 kHz mono
    16-bit PCM WAV, or for clips outside 0.5–3.0 s. The harness refuses
    to guess (no silent resampling, no stereo downmix) because a
    retrain evaluated on wrong-format audio proves nothing.
    """
    try:
        with wave.open(path, "rb") as wav:
            channels = wav.getnchannels()
            width = wav.getsampwidth()
            rate = wav.getframerate()
            frames = wav.readframes(wav.getnframes())
    except wave.Error as exc:
        raise ValueError(f"{path}: not a readable WAV file ({exc})") from exc
    if channels != 1:
        raise ValueError(f"{path}: expected mono audio, got {channels} channels")
    if width != 2:
        raise ValueError(f"{path}: expected 16-bit samples, got {width * 8}-bit")
    if rate != EXPECTED_SAMPLE_RATE:
        raise ValueError(
            f"{path}: expected {EXPECTED_SAMPLE_RATE} Hz, got {rate} Hz"
        )
    pcm = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    duration_s = len(pcm) / rate
    if duration_s < MIN_CLIP_SECONDS or duration_s > MAX_CLIP_SECONDS:
        raise ValueError(
            f"{path}: clip is {duration_s:.2f}s, "
            f"expected {MIN_CLIP_SECONDS}-{MAX_CLIP_SECONDS}s"
        )
    return pcm, duration_s


def list_wavs(folder: str) -> list[str]:
    """Sorted ``.wav`` files in a folder (non-recursive)."""
    if not os.path.isdir(folder):
        raise ValueError(f"not a directory: {folder}")
    return sorted(
        os.path.join(folder, name)
        for name in os.listdir(folder)
        if name.lower().endswith(".wav")
    )


def is_confusable(path: str) -> bool:
    """True when a negative clip is a "peter pan"-style confusable."""
    name = os.path.basename(path).lower()
    return any(marker in name for marker in CONFUSABLE_MARKERS)


def evaluate(
    positives_dir: str,
    negatives_dir: str,
    scorer,
    threshold: float = 0.7,
) -> EvalResult:
    """Score every clip in two folders and measure TPR / FAR.

    ``scorer`` is any callable taking float32 mono 16 kHz PCM
    (``np.ndarray``) and returning a float in [0, 1]; a clip triggers
    when ``score >= threshold``. Scores outside [0, 1] raise
    :class:`ValueError` — a scorer that returns nonsense must fail
    loudly instead of producing a plausible-looking report.
    """
    if not 0.0 <= threshold <= 1.0:
        raise ValueError(f"threshold must be in [0, 1], got {threshold}")
    pos_files = list_wavs(positives_dir)
    neg_files = list_wavs(negatives_dir)
    if not pos_files:
        raise ValueError(f"no .wav files in positives folder: {positives_dir}")
    if not neg_files:
        raise ValueError(f"no .wav files in negatives folder: {negatives_dir}")

    result = EvalResult(threshold=threshold)
    if len(pos_files) < RECOMMENDED_MIN_POSITIVES:
        result.warnings.append(
            f"only {len(pos_files)} positive clips "
            f"(recommended >= {RECOMMENDED_MIN_POSITIVES})"
        )
    if len(neg_files) < RECOMMENDED_MIN_NEGATIVES:
        result.warnings.append(
            f"only {len(neg_files)} negative clips "
            f"(recommended >= {RECOMMENDED_MIN_NEGATIVES})"
        )

    def _score_all(files: list[str]) -> list[ClipScore]:
        scored: list[ClipScore] = []
        for path in files:
            pcm, duration_s = load_wav_mono_16k(path)
            score = float(scorer(pcm))
            if not math.isfinite(score) or not 0.0 <= score <= 1.0:
                raise ValueError(
                    f"scorer returned invalid score {score!r} for {path} "
                    "(expected a float in [0, 1])"
                )
            scored.append(
                ClipScore(
                    path=os.path.basename(path),
                    score=score,
                    triggered=score >= threshold,
                    duration_s=duration_s,
                )
            )
        return scored

    result.positives = _score_all(pos_files)
    result.negatives = _score_all(neg_files)
    result.confusables = [
        c for c in result.negatives if is_confusable(c.path)
    ]
    if len(result.confusables) < RECOMMENDED_MIN_PETER_PAN:
        result.warnings.append(
            f"only {len(result.confusables)} confusable ('peter pan') "
            f"negatives (recommended >= {RECOMMENDED_MIN_PETER_PAN})"
        )
    return result


class OpenWakeWordScorer:
    """Adapter: score clips with the project's HotwordDetector.

    Wraps :class:`peter.hotword.HotwordDetector` so ``evaluate()`` can
    run against a real ONNX model file. Importing ``peter.hotword``
    (and openwakeword) is deferred to construction so the pure
    evaluation logic stays usable — and testable — without them.
    """

    def __init__(self, model_path: str | None = None) -> None:
        try:
            from peter.hotword import HotwordDetector
        except ImportError as exc:  # pragma: no cover - env-dependent
            raise RuntimeError(
                "peter.hotword (and the openwakeword package) is required "
                "to score with a real model; pass a custom scorer instead"
            ) from exc
        self._detector = HotwordDetector(model_path=model_path)
        if not self._detector.available():
            raise RuntimeError(
                "no usable wake-word model found "
                f"(looked for {model_path or 'the default model paths'}); "
                "train one first or pass a custom scorer"
            )

    def __call__(self, pcm: np.ndarray) -> float:
        # HotwordDetector.score takes int16 PCM bytes, not float32.
        pcm16 = np.clip(pcm, -1.0, 1.0)
        pcm16 = (pcm16 * 32767.0).astype("<i2")
        return float(self._detector.score(pcm16.tobytes()))


def format_report(result: EvalResult) -> str:
    """Human-readable one-page report for an evaluation result."""
    ok, failures = passes_thresholds(result)
    lines = [
        "Wake-word retrain evaluation",
        f"  threshold:        {result.threshold}",
        f"  positives:        {len(result.positives)} clips, "
        f"TPR {result.tpr:.2f} (ship bar >= {SHIP_TPR_MIN:.2f})",
        f"  negatives:        {len(result.negatives)} clips, "
        f"FAR {result.far:.2f} (ship bar <= {SHIP_FAR_MAX:.2f})",
        f"  confusables:      {len(result.confusables)} 'peter pan' clips, "
        f"false-trigger {result.peter_pan_far:.2f} "
        f"(ship bar < {SHIP_PETER_PAN_FAR_MAX:.2f})",
        f"  verdict:          {'SHIP' if ok else 'DO NOT SHIP'}",
    ]
    for warning in result.warnings:
        lines.append(f"  warning:          {warning}")
    for failure in failures:
        lines.append(f"  failure:          {failure}")
    if result.missed_positives:
        lines.append(
            "  missed positives: "
            + ", ".join(c.path for c in result.missed_positives)
        )
    if result.worst_negatives:
        lines.append("  worst negatives (highest scores first):")
        for clip in result.worst_negatives[:5]:
            lines.append(f"    {clip.score:.2f}  {clip.path}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. See the module docstring for usage."""
    parser = argparse.ArgumentParser(
        description="Evaluate a 'Hey Peter' wake-word model on recorded clips."
    )
    parser.add_argument("--positives", required=True,
                        help="folder of 'Hey Peter' WAV clips")
    parser.add_argument("--negatives", required=True,
                        help="folder of non-wake WAV clips")
    parser.add_argument("--model", default=None,
                        help="ONNX model file (default: HotwordDetector search)")
    parser.add_argument("--threshold", type=float, default=0.7,
                        help="score at/above which a clip counts as triggered")
    parser.add_argument("--out", default=None,
                        help="write the JSON report to this file")
    args = parser.parse_args(argv)

    try:
        scorer = OpenWakeWordScorer(model_path=args.model)
        result = evaluate(
            args.positives, args.negatives, scorer, threshold=args.threshold
        )
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(format_report(result))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(result.to_dict(), handle, indent=2)
        print(f"report written to {args.out}")
    ok, _ = passes_thresholds(result)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
