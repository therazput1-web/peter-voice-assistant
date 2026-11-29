"""Train a real "Hey Peter" hotword model for OpenWakeWord.

Usage (on the laptop, needs internet for the first run):

    pip install openwakeword onnx onnxruntime scikit-learn gtts numpy
    python scripts/train_hotword.py [--samples-dir DIR] [--out PATH]

Two ways to get positive samples:

1. YOUR OWN VOICE (best): on the phone, record ~10 "Hey Peter"
   samples with ``android/scripts/record_hotword_samples.sh``, copy the
   WAV files to this laptop, and pass ``--samples-dir`` with that
   folder. A model trained on your voice is far better than one trained
   on synthetic speech.
2. SYNTHETIC (fallback): with no ``--samples-dir`` the script uses
   gTTS voices saying "Hey Peter". This works, but be honest with
   yourself: a TTS-trained model will miss your real voice more often
   and may false-trigger on other speech. Retrain with your own voice
   when you can.

The model is saved to ``~/.peter/hey-peter.onnx`` by default (outside
the repo — never push a voice model). The script prints an honest
validation: how many held-out samples it caught (TPR) and how often it
fired on other speech (FAR). Ship it only if both numbers look good.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile

import numpy as np

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from peter.hotword import HotwordDetector, save_hotword_onnx, train_hotword_model

SR = 16000
DEFAULT_OUT = os.path.join(os.path.expanduser("~"), ".peter", "hey-peter.onnx")

NEGATIVE_PHRASES = (
    "hello there", "good morning", "what time is it", "open youtube",
    "play some music", "how are you", "thank you", "call mom",
    "hey there", "good evening", "what is the weather", "set a timer",
)


def _decode_to_pcm(path: str) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-f", "s16le",
         "-ac", "1", "-ar", str(SR), "-"],
        capture_output=True, check=True,
    ).stdout
    pcm = np.frombuffer(raw, dtype=np.int16)
    loud = np.where(np.abs(pcm) > 500)[0]
    if len(loud):
        pcm = pcm[max(0, loud[0] - 800): loud[-1] + 1600]
    return pcm


def _gtts_pcm(text: str, tld: str = "com") -> np.ndarray:
    from gtts import gTTS

    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        mp3 = tmp.name
    try:
        gTTS(text=text, lang="en", tld=tld).save(mp3)
        return _decode_to_pcm(mp3)
    finally:
        os.remove(mp3)


def _speed(pcm: np.ndarray, factor: float) -> np.ndarray:
    if factor == 1.0:
        return pcm
    idx = np.arange(0, len(pcm), factor)
    return np.interp(idx, np.arange(len(pcm)), pcm.astype(np.float64)).astype(np.int16)


def _load_samples_dir(folder: str) -> list[np.ndarray]:
    clips = []
    for name in sorted(os.listdir(folder)):
        if name.lower().endswith((".wav", ".mp3", ".m4a", ".ogg")):
            try:
                clips.append(_decode_to_pcm(os.path.join(folder, name)))
            except subprocess.CalledProcessError:
                print(f"  skipping unreadable file: {name}")
    return clips


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples-dir", default=None,
                        help="Folder of your own recorded 'Hey Peter' WAVs")
    parser.add_argument("--out", default=DEFAULT_OUT,
                        help=f"Where to save the model (default: {DEFAULT_OUT})")
    args = parser.parse_args()

    positives: list[np.ndarray] = []
    if args.samples_dir:
        positives = _load_samples_dir(args.samples_dir)
        print(f"Using {len(positives)} of your own recorded samples.")
        if len(positives) < 4:
            print("Need at least 4 recorded samples — record more first.")
            return 2
    else:
        print("No --samples-dir: training on synthetic gTTS voices.")
        print("A model trained on your own voice works much better —")
        print("record samples on your phone when you can (see README).")
        for tld in ("com", "co.uk", "co.in", "com.au"):
            base = _gtts_pcm("Hey Peter", tld=tld)
            for factor in (0.9, 1.0, 1.1):
                positives.append(_speed(base, factor))

    # Hold out 2 positives for an honest check.
    held_out = positives[-2:]
    train_pos = positives[:-2]

    negatives = [_gtts_pcm(phrase) for phrase in NEGATIVE_PHRASES]
    rng = np.random.default_rng(1)
    negatives.append(rng.normal(0, 800, SR).astype(np.int16))
    negatives.append(np.zeros(SR, dtype=np.int16))

    print(f"Training on {len(train_pos)} positives + {len(negatives)} negatives...")
    weights = train_hotword_model(train_pos, negatives)
    if weights is None:
        print("Training failed (too few clips or openwakeword missing).")
        return 1
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    if not save_hotword_onnx(weights, args.out):
        print("Could not write the model file.")
        return 1
    print(f"Saved {args.out}")

    detector = HotwordDetector(model_path=args.out)
    if not detector.available():
        print("The saved model did not load — do not use it.")
        return 1
    pos_scores = [detector.score(p.tobytes()) for p in held_out]
    neg_scores = [detector.score(n.tobytes()) for n in negatives]
    tpr = sum(s >= 0.5 for s in pos_scores) / max(1, len(pos_scores))
    far = sum(s >= 0.5 for s in neg_scores) / max(1, len(neg_scores))
    print(f"Held-out 'Hey Peter' scores: {[round(s, 2) for s in pos_scores]}")
    print(f"Other-speech scores: {[round(s, 2) for s in neg_scores]}")
    print(f"TPR={tpr:.2f} (higher is better)  FAR={far:.2f} (lower is better)")
    if tpr >= 0.75 and far <= 0.25:
        print("Looks good. Copy the model to ~/.peter/hey-peter.onnx on")
        print("your phone too, then try: python peter_android.py --wake-word")
    else:
        print("Not good enough yet — record more of your own samples and")
        print("retrain. Until then Peter falls back to the simple spotter.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
