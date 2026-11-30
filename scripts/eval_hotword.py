"""Hotword negative-mining harness (v3.6.0, A12).

Scores the shipped "Hey Peter" model on positive clips ("Hey Peter")
and a built-in negative set — "peter pan", "peter parker", "Peter,
can you…", other speech, TV-style audio, silence — and reports
TPR (true-positive rate) and FAR (false-accept rate). The point is
not to pass: the shipped model is TTS-trained and "peter pan" is
*expected* to still false-trigger. The point is a measured baseline
the retrain (B3, on the user's real voice) can be judged against.

Usage:
    python scripts/eval_hotword.py --generate   # build the sets with gTTS
    python scripts/eval_hotword.py --positives-dir DIR --negatives-dir DIR
    python scripts/eval_hotword.py --model models/hey-peter.onnx --generate

Clips are 16 kHz mono WAVs. The built-in sets are generated with
gTTS (internet) + ffmpeg into the scratch dir, never the repo.
Needs openwakeword installed (pip install openwakeword) — without
it the harness exits 2 and says so, instead of faking a score.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from peter.hotword import HotwordDetector  # noqa: E402

SR = 16000
DEFAULT_MODEL = os.path.join(REPO_ROOT, "models", "hey-peter.onnx")
DEFAULT_OUT_DIR = os.path.join(
    os.path.expanduser("~"), "workspace", "peter-v36-scratch"
)

#: The negative phrases that matter most: names that sound like the
#: wake word, plus ordinary speech that must never wake Peter.
NEGATIVE_PHRASES = (
    "peter pan",
    "peter parker",
    "Peter, can you help me?",
    "hey peter pan",
    "my friend Peter called",
    "Peter Piper picked a peck of pickled peppers",
    "hello there",
    "good morning",
    "what time is it",
    "open youtube",
    "play some music",
    "how are you",
    "thank you",
    "call mom",
    "hey there",
    "good evening",
    "what is the weather",
    "set a timer",
)
POSITIVE_PHRASES = ("Hey Peter", "Hey Peter", "Hey Peter", "Hey Peter")
POSITIVE_TLDS = ("com", "co.uk", "co.in", "com.au")
#: TV-style background speech: a minute of news-like sentences.
TV_SCRIPT = (
    "Good evening and welcome to the news. In cricket today India won "
    "the match by six wickets. The weather tomorrow will be cloudy with "
    "light rain in the morning. Markets closed higher today. In other "
    "news, the new metro line opens next month. Peter Pan is a story "
    "about a boy who never grows up. Back to the studio for sports."
)


def _decode_to_pcm(path: str) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-f", "s16le",
         "-ac", "1", "-ar", str(SR), "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.int16)


def _gtts_pcm(text: str, tld: str = "com") -> np.ndarray:
    from gtts import gTTS

    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        mp3 = tmp.name
    try:
        gTTS(text=text, lang="en", tld=tld).save(mp3)
        return _decode_to_pcm(mp3)
    finally:
        os.remove(mp3)


def _write_wav(path: str, pcm: np.ndarray) -> None:
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SR)
        wav.writeframes(np.asarray(pcm, dtype=np.int16).tobytes())


def generate_sets(out_dir: str) -> tuple[str, str]:
    """Build the positive/negative WAV sets with gTTS. Returns the dirs."""
    pos_dir = os.path.join(out_dir, "hotword-positives")
    neg_dir = os.path.join(out_dir, "hotword-negatives")
    os.makedirs(pos_dir, exist_ok=True)
    os.makedirs(neg_dir, exist_ok=True)
    for i, (phrase, tld) in enumerate(zip(POSITIVE_PHRASES, POSITIVE_TLDS)):
        _write_wav(
            os.path.join(pos_dir, f"hey-peter-{tld}.wav"),
            _gtts_pcm(phrase, tld=tld),
        )
    for i, phrase in enumerate(NEGATIVE_PHRASES):
        safe = "".join(c if c.isalnum() else "-" for c in phrase.lower())[:24]
        _write_wav(
            os.path.join(neg_dir, f"neg-{i:02d}-{safe}.wav"),
            _gtts_pcm(phrase),
        )
    _write_wav(os.path.join(neg_dir, "neg-tv-news.wav"), _gtts_pcm(TV_SCRIPT))
    rng = np.random.default_rng(1)
    _write_wav(
        os.path.join(neg_dir, "neg-noise.wav"),
        rng.normal(0, 800, SR).astype(np.int16),
    )
    _write_wav(
        os.path.join(neg_dir, "neg-silence.wav"),
        np.zeros(SR, dtype=np.int16),
    )
    return pos_dir, neg_dir


def _read_wav(path: str) -> bytes | None:
    """16 kHz mono PCM bytes from a WAV, or None when it is not one."""
    try:
        with wave.open(path, "rb") as wav:
            if wav.getframerate() != SR or wav.getnchannels() != 1:
                return None
            return wav.readframes(wav.getnframes())
    except (wave.Error, OSError):
        return None


def score_dir(detector: HotwordDetector, folder: str) -> list[dict]:
    """Score every WAV in ``folder``: [{"file": ..., "score": ...}]."""
    rows = []
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith(".wav"):
            continue
        pcm = _read_wav(os.path.join(folder, name))
        if pcm is None:
            rows.append({"file": name, "score": None, "note": "not 16kHz mono"})
            continue
        rows.append({"file": name, "score": round(detector.score(pcm), 4)})
    return rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Score the Hey Peter model.")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--positives-dir", default=None)
    parser.add_argument("--negatives-dir", default=None)
    parser.add_argument("--generate", action="store_true",
                        help="Generate the built-in gTTS sets first.")
    parser.add_argument("--threshold", type=float, default=0.7)
    parser.add_argument("--out", default=None, help="JSON report path.")
    args = parser.parse_args(argv)

    pos_dir = args.positives_dir
    neg_dir = args.negatives_dir
    if args.generate:
        pos_dir, neg_dir = generate_sets(
            os.path.join(DEFAULT_OUT_DIR, "hotword-sets")
        )
        print(f"Generated sets in {os.path.dirname(pos_dir)}")
    if not pos_dir or not neg_dir:
        print("ERROR: pass --generate, or --positives-dir + --negatives-dir.")
        return 2
    detector = HotwordDetector(model_path=args.model, threshold=args.threshold)
    if not detector.available():
        print("ERROR: hotword model did not load — is openwakeword "
              "installed (pip install openwakeword)? No score was faked.")
        return 2
    positives = score_dir(detector, pos_dir)
    negatives = score_dir(detector, neg_dir)
    pos_scored = [r for r in positives if r["score"] is not None]
    neg_scored = [r for r in negatives if r["score"] is not None]
    tpr = (
        sum(r["score"] >= args.threshold for r in pos_scored) / len(pos_scored)
        if pos_scored else 0.0
    )
    far = (
        sum(r["score"] >= args.threshold for r in neg_scored) / len(neg_scored)
        if neg_scored else 0.0
    )
    print(f"Model: {args.model}  threshold: {args.threshold}")
    print("Positives:")
    for row in positives:
        print(f"  {row['file']:28} {row['score']}")
    print("Negatives:")
    for row in negatives:
        flag = "  <-- FALSE TRIGGER" if (row["score"] or 0) >= args.threshold else ""
        print(f"  {row['file']:28} {row['score']}{flag}")
    print(f"TPR={tpr:.2f} (higher is better)  FAR={far:.2f} (lower is better)")
    pan = [r for r in negatives if "peter-pan" in r["file"]]
    if pan:
        print(f"'peter pan' score: {pan[0]['score']} "
              f"(baseline: expected to false-trigger on the TTS model)")
    report = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": args.model,
        "threshold": args.threshold,
        "positives": positives,
        "negatives": negatives,
        "tpr": round(tpr, 4),
        "far": round(far, 4),
    }
    out_path = args.out or os.path.join(
        DEFAULT_OUT_DIR, f"hotword-eval-{time.strftime('%Y%m%d-%H%M%S')}.json"
    )
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
