"""Tamil STT, slow-Piper re-render (PETER 6.0, Phase 4 — multilingual).

Question: does rendering the SAME 12 Tamil phrases SLOWER
(``speech_rate=0.8``, Piper ``length_scale=1.25``) reduce the
IndicConformer WER — in particular the 4 word-boundary merges
(t02, t04, t11, t12) in the 2 Dec 2026 baseline
(``tamil_stt_indic_results.json``, WER 0.222, exact 6/12)?

Why this lever: the word-gap experiment (Phase 3) fixed all 4
merges but broke t05/t06 and cost +52-63% duration, so it is
do-NOT-ship. A slower render is a DIFFERENT lever — it changes
the acoustics (longer, more distinct articulation) instead of
inserting silence between separately synthesised words — and
costs only +25% duration by construction.

Design — same harness as ``measure_stt_indic.py``, only the
Piper speech rate differs:

* SAME 12 phrases (``tamil_phrases.json``), SAME voice
  (``ta_IN-rasa_female-medium``), SAME recogniser
  (``SherpaIndicConformerEngine(lang="ta")``, greedy CTC),
  SAME WER code.
* WAVs written to ``evals/voice/audio/indic-ta-slow/`` (new dir,
  the baseline ``audio/indic-ta/`` WAVs are untouched).
* Results written to ``tamil_stt_indic_slow_2026-12-08.json``
  (new file — the baseline results JSON is NEVER overwritten).

Ship bar (stated up front): WER improves on the baseline AND no
currently-correct phrase (t03, t05, t06, t07, t09, t10 in the
2 Dec run) breaks. Anything else is recorded as a measured NO.

Usage (from the repo root)::

    python evals/voice/measure_tamil_slow.py [--rate 0.8]
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
EVALS_DIR = os.path.join(REPO_ROOT, "evals", "voice")

PHRASES = os.path.join(EVALS_DIR, "tamil_phrases.json")
BASELINE_OUT = "tamil_stt_indic_results.json"
_STRIP_CHARS = "।.,?!\u0964\u0965"


def load_phrases(path: str) -> list[dict]:
    """Phrase list (``[{id, text, ...}]``) from a JSON file."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)["phrases"]


def normalise(text: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace."""
    return " ".join(
        (text or "").lower().translate(
            {ord(c): None for c in _STRIP_CHARS}).split())


def _ffmpeg_to_16k(src: str, dst: str) -> bool:
    """Convert any audio file to 16 kHz mono WAV (ffmpeg)."""
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", src,
         "-ar", "16000", "-ac", "1", dst],
        capture_output=True, text=True)
    return result.returncode == 0 and os.path.isfile(dst)


def _wav_stats(wav_bytes: bytes) -> dict:
    """Duration + RMS of WAV bytes (TTS sanity markers)."""
    try:
        import numpy as np

        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            frames = wav.readframes(wav.getnframes())
            samples = np.frombuffer(frames, dtype="<i2").astype("float64")
            rms = float(np.sqrt(np.mean(samples ** 2))) if len(samples) else 0.0
            return {
                "duration_s": round(
                    wav.getnframes() / wav.getframerate(), 2),
                "sample_rate": wav.getframerate(),
                "rms": round(rms, 1),
            }
    except (wave.Error, EOFError, ValueError):
        return {"duration_s": None, "sample_rate": None, "rms": None}


def _load_pcm16(path: str) -> tuple[bytes, float]:
    """16 kHz mono WAV -> (PCM bytes, duration seconds)."""
    import numpy as np
    import soundfile as sf

    audio, sr = sf.read(path, dtype="float32")
    if sr != 16000:
        raise ValueError(f"{path}: expected 16 kHz, got {sr}")
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    return pcm, len(audio) / sr


def measure(rate: float) -> dict:
    """Render + recognise the Tamil set at ``rate``; return results."""
    from peter.piper_tts import PiperSpeaker
    from peter.voice.stt import SherpaIndicConformerEngine, word_error_rate

    phrases = load_phrases(PHRASES)
    method = (
        "SYNTHETIC — same 12 Tamil phrases as the 2 Dec 2026 baseline, "
        f"rendered by the same Piper voice (ta_IN-rasa_female-medium) "
        f"at speech_rate={rate} (length_scale={1.0 / rate:.2f}) and "
        "recognised by the same Tamil IndicConformer int8 model "
        "(greedy CTC). Clean TTS audio, no noise, no real voice — a "
        "smoke signal, not a benchmark. ONLY the render speed differs "
        "from the baseline. Baseline: tamil_stt_indic_results.json "
        "(WER 0.222, exact 6/12)."
    )
    base = {
        "set": "ta",
        "language": "Tamil",
        "method": method,
        "synthesizer": "piper-ta (ta_IN-rasa_female-medium)",
        "speech_rate": rate,
        "engine": "sherpa-indicconformer",
        "engine_lang": "ta",
        "model": "Docglasses-AI/indic-conformer-600m-sherpa-onnx-int8 "
                 "indicconformer-ta.int8.onnx (~659 MB)",
        "date": "2026-12-08",
        "n": len(phrases),
    }
    speaker = PiperSpeaker(lang="ta", speech_rate=rate)
    if not speaker.available():
        return {**base, "status": "blocked",
                "reason": "Piper Tamil voice unavailable"}
    engine = SherpaIndicConformerEngine(lang="ta")
    if not engine.available():
        return {**base, "status": "blocked",
                "reason": f"STT engine unavailable: {engine.error}"}
    audio_dir = os.path.join(
        EVALS_DIR, "audio",
        f"indic-ta-slow-{str(rate).replace('.', 'p')}")
    os.makedirs(audio_dir, exist_ok=True)
    rows: list[dict] = []
    for phrase in phrases:
        wav_path = os.path.join(audio_dir, f"{phrase['id']}.wav")
        wav_bytes = speaker.synthesize_wav(phrase["text"])
        if not wav_bytes:
            rows.append({
                "id": phrase["id"], "ref": phrase["text"],
                "hyp": "", "wer": None, "rtf": None,
                "decode_ms": None, "duration_s": None,
                "tts": {"duration_s": None, "sample_rate": None,
                        "rms": None},
                "status": "render-failed",
                "audio": os.path.relpath(wav_path, REPO_ROOT),
            })
            continue
        stats = _wav_stats(wav_bytes)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(wav_bytes)
            src = tmp.name
        ok = _ffmpeg_to_16k(src, wav_path)
        try:
            os.unlink(src)
        except OSError:
            pass
        if not ok:
            rows.append({
                "id": phrase["id"], "ref": phrase["text"],
                "hyp": "", "wer": None, "rtf": None,
                "decode_ms": None, "duration_s": None,
                "tts": stats, "status": "render-failed",
                "audio": os.path.relpath(wav_path, REPO_ROOT),
            })
            continue
        pcm, duration_s = _load_pcm16(wav_path)
        result = engine.transcribe_pcm(pcm)
        wer = word_error_rate(
            normalise(phrase["text"]), normalise(result.text))
        rows.append({
            "id": phrase["id"], "ref": phrase["text"],
            "hyp": result.text, "wer": round(wer, 3),
            "rtf": round(result.decode_ms / 1000.0 / duration_s, 3)
            if duration_s else None,
            "decode_ms": round(result.decode_ms, 1),
            "duration_s": round(duration_s, 2),
            "tts": stats,
            "status": "measured",
            "audio": os.path.relpath(wav_path, REPO_ROOT),
        })
    measured = [r for r in rows if r["status"] == "measured"]
    return {
        **base,
        "status": "measured" if measured else "blocked",
        "reason": ("no phrase rendered" if not measured else None),
        "n_measured": len(measured),
        "mean_wer": round(
            sum(r["wer"] for r in measured) / len(measured), 3)
        if measured else None,
        "mean_rtf": round(
            sum(r["rtf"] for r in measured) / len(measured), 3)
        if measured else None,
        "exact": sum(1 for r in measured if r["wer"] == 0.0),
        "tts_synthesised": sum(
            1 for r in rows if r["tts"].get("duration_s")),
        "per_phrase": rows,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rate", type=float, default=0.8)
    args = parser.parse_args(argv)

    print(f"== Tamil slow render (rate {args.rate}) ==", flush=True)
    started = time.monotonic()
    result = measure(args.rate)
    out_path = os.path.join(
        EVALS_DIR,
        f"tamil_stt_indic_slow_{str(args.rate).replace('.', 'p')}"
        "_2026-12-08.json")
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
    print(f"  status={result['status']} mean_wer={result.get('mean_wer')} "
          f"mean_rtf={result.get('mean_rtf')} "
          f"exact={result.get('exact')}/{result.get('n_measured')} "
          f"tts={result.get('tts_synthesised')}/{result.get('n')} "
          f"({time.monotonic() - started:.0f}s) -> {out_path}",
          flush=True)
    return 0 if result["status"] == "measured" else 1


if __name__ == "__main__":
    raise SystemExit(main())
