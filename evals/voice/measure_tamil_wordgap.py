"""Tamil word-gap experiment (PETER 6.0, Phase 3 — multilingual).

Question: the Tamil baseline (2 Dec 2026, ``measure_stt_indic.py``,
WER 0.222, CER 0.036) is dominated by word-boundary merges —
"எப்படிிருக்கிறது", "டைமர்வைை", "பெயர்ராம்" — where the Piper
voice runs two words together and the IndicConformer CTC model
hears one word. Does inserting a short real pause between words
at synthesis time let the same recogniser recover the boundary?

Design — a clean A/B, one variable changed:

* SAME phrases (``tamil_phrases.json``, 12), SAME voice
  (Piper ta_IN-rasa_female-medium), SAME recogniser (Tamil
  IndicConformer int8, greedy CTC — sherpa-onnx 2.0.3 offers no
  beam search or hotwords for this path, so there is no decoder
  knob to turn instead), SAME WER code.
* ONLY the synthesis differs: each phrase is rendered with a
  150 ms real silence (``<break time="150ms"/>``, honoured by
  ``peter/piper_tts.py`` ``synthesize_ssml``) between words,
  instead of plain synthesis.
* The pause rule is uniform (every word boundary, every phrase)
  — it is a pipeline change, not tuned to any phrase.

What this does NOT claim:

* It does not make the voice "better Tamil" — the words and the
  voice are identical; only the pacing changes, and the speech
  gets slower (mean duration grows by ~150 ms per boundary).
  Slower, clearer speech is a legitimate pipeline trade-off for
  an assistant, but it is a trade-off, not a free win — the
  duration cost is reported alongside the WER.
* It does not fix the two genuine word errors in the baseline
  ("நேரம்"→"நேர", "எங்கே"→"எங்கு") unless the pause happens to
  help them; those are acoustic confusions, not boundary merges.

Usage (from the repo root)::

    python evals/voice/measure_tamil_wordgap.py [--gap-ms 150]

Needs the Tamil Piper voice and the Tamil IndicConformer model.
Writes ``tamil_stt_indic_wordgap_results.json`` plus WAVs under
``evals/voice/audio/indic-ta-wordgap/``. A missing voice or model
reports ``blocked``, not a zero.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
EVALS_DIR = os.path.join(REPO_ROOT, "evals", "voice")

PHRASES = os.path.join(EVALS_DIR, "tamil_phrases.json")
BASELINE_OUT = os.path.join(EVALS_DIR, "tamil_stt_indic_results.json")

_STRIP_CHARS = "।.,?!\u0964\u0965"


def load_phrases(path: str) -> list[dict]:
    """Phrase list (``[{id, text, gloss, transliteration}]``)."""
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


def _load_pcm16(path: str) -> tuple[bytes, float]:
    """16 kHz mono WAV -> (PCM bytes, duration seconds)."""
    import numpy as np
    import soundfile as sf

    audio, sr = sf.read(path, dtype="float32")
    if sr != 16000:
        raise ValueError(f"{path}: expected 16 kHz, got {sr}")
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    return pcm, len(audio) / sr


def measure(gap_ms: int, audio_dir: str) -> dict:
    """Render Tamil phrases with inter-word pauses; recognise; return results."""
    from peter.piper_tts import PiperSpeaker
    from peter.voice.stt import SherpaIndicConformerEngine, word_error_rate

    phrases = load_phrases(PHRASES)
    method = (
        "SYNTHETIC — 12 everyday Tamil sentences rendered by the "
        "Tamil Piper voice (ta_IN-rasa_female-medium) with a uniform "
        f"{gap_ms} ms real silence (<break>) between EVERY word, "
        "recognised by the Tamil IndicConformer int8 model "
        "(sherpa-indicconformer, greedy CTC). Same phrases, voice, "
        "recogniser and WER code as the 2 Dec 2026 baseline "
        "(tamil_stt_indic_results.json, WER 0.222); ONLY the "
        "inter-word pauses differ. Clean TTS audio, no noise, no "
        "real voice — a smoke signal, not a benchmark. No human "
        "listening test was done."
    )
    base = {
        "set": "ta-wordgap",
        "language": "Tamil",
        "method": method,
        "synthesizer": "piper-ta (ta_IN-rasa_female-medium) + "
                       f"{gap_ms} ms inter-word breaks",
        "synthesizer_note": "community Piper voice (tinisoft, "
                            "CC-BY-4.0, AI4Bharat Rasa data); Piper "
                            "ships no official Tamil voice",
        "engine": "sherpa-indicconformer",
        "engine_lang": "ta",
        "model": "Docglasses-AI/indic-conformer-600m-sherpa-onnx-int8 "
                 "indicconformer-ta.int8.onnx (~659 MB)",
        "gap_ms": gap_ms,
        "baseline": "tamil_stt_indic_results.json (plain synthesis, "
                    "WER 0.222, CER 0.036, mean duration 1.66 s)",
        "date": "2026-12-08",
        "n": len(phrases),
    }
    speaker = PiperSpeaker(lang="ta")
    if not speaker.available():
        return {**base, "status": "blocked",
                "reason": "Piper voice ta_IN-rasa_female-medium unavailable"}
    engine = SherpaIndicConformerEngine(lang="ta")
    if not engine.available():
        return {**base, "status": "blocked",
                "reason": f"STT engine unavailable: {engine.error}"}
    os.makedirs(audio_dir, exist_ok=True)
    rows: list[dict] = []
    for phrase in phrases:
        wav_path = os.path.join(audio_dir, f"{phrase['id']}.wav")
        ssml = f'<break time="{gap_ms}ms"/>'.join(
            phrase["text"].split())
        wav_bytes = speaker.synthesize_ssml(ssml)
        if not wav_bytes:
            rows.append({
                "id": phrase["id"], "ref": phrase["text"],
                "hyp": "", "wer": None, "rtf": None,
                "decode_ms": None, "duration_s": None,
                "status": "render-failed",
                "audio": os.path.relpath(wav_path, REPO_ROOT),
            })
            continue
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
                "status": "render-failed",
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
        "mean_duration_s": round(
            sum(r["duration_s"] for r in measured) / len(measured), 2)
        if measured else None,
        "exact": sum(1 for r in measured if r["wer"] == 0.0),
        "tts_synthesised": sum(
            1 for r in rows if r["status"] == "measured"),
        "per_phrase": rows,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gap-ms", type=int, default=150)
    parser.add_argument("--out-dir", default=EVALS_DIR)
    args = parser.parse_args(argv)

    print(f"== Tamil word-gap ({args.gap_ms} ms) ==", flush=True)
    started = time.monotonic()
    result = measure(
        args.gap_ms,
        os.path.join(args.out_dir, "audio", "indic-ta-wordgap"))
    out_path = os.path.join(
        args.out_dir, "tamil_stt_indic_wordgap_results.json")
    os.makedirs(args.out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
    print(f"  status={result['status']} mean_wer={result.get('mean_wer')} "
          f"mean_rtf={result.get('mean_rtf')} "
          f"mean_duration_s={result.get('mean_duration_s')} "
          f"exact={result.get('exact')}/{result.get('n_measured')} "
          f"({time.monotonic() - started:.0f}s) -> {out_path}",
          flush=True)
    return 0 if result["status"] == "measured" else 1


if __name__ == "__main__":
    raise SystemExit(main())
