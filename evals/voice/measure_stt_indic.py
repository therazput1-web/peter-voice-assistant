"""Synthetic-proxy STT measurement for Marathi, Tamil, Bengali
(PETER 5.0, Phase 3, tasks 3.9/3.10).

What this measures — and what it does NOT:

* Each language is measured INDEPENDENTLY with its own models:
  the language's own Piper TTS voice renders the phrase set and
  the language's own Sherpa IndicConformer int8 model
  (Docglasses-AI/indic-conformer-600m-sherpa-onnx-int8, ~659 MB)
  recognises it. No language is scored through another language's
  model.
* It is still SYNTHETIC: clean TTS audio, no noise, no real
  voice — a smoke signal, not a benchmark. Real-speaker accuracy
  still needs recordings from native speakers (owner: user
  recruits). Do not quote these WERs as real-world accuracy.
* Vosk publishes NO model for mr/ta/bn (checked 2 Dec 2026 on
  alphacephei.com/vosk/models — no mr/ta/bn entry at all), so
  there is no Vosk number for these languages; the IndicConformer
  number is the only offline one.
* TTS "intelligibility" here is NOT a human listening test (none
  was done). What is reported per language: the voice produced
  audio for every phrase (with duration + RMS sanity markers),
  and the independent STT model recovered the words at the
  reported WER — that recovery is the intelligibility proxy.
  A fluent speaker still needs to listen (owner: user recruits).

Models (downloaded once to ``~/.peter``, never in the repo)::

    ~/.peter/models/indicconformer-{mr,ta,bn}-int8/
        indicconformer-{mr,ta,bn}.int8.onnx (~659 MB each)
        model.int8-matmul.onnx (symlink to the above)
        tokens.txt (shared indicconformer-tokens.txt)
    ~/.peter/piper/mr_IN-google-medium.onnx (+ .json)
    ~/.peter/piper/bn_BD-google-medium.onnx (+ .json)
    ~/.peter/piper/ta_IN-rasa_female-medium.onnx (+ .json)
        (community Piper voice, tinisoft, CC-BY-4.0 — Piper
        ships no official Tamil voice)

Usage (from the repo root)::

    python evals/voice/measure_stt_indic.py [--langs mr|ta|bn|all]
        [--out-dir evals/voice]

Writes ``<lang>_stt_indic_results.json`` plus 16 kHz mono WAVs
under ``evals/voice/audio/indic-<lang>/`` so a run can be
re-checked phrase by phrase. A language whose model or voice is
missing reports ``blocked`` instead of a zero.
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

LANGS = {
    "mr": {
        "name": "Marathi",
        "phrases": os.path.join(EVALS_DIR, "marathi_phrases.json"),
        "out": "marathi_stt_indic_results.json",
        "voice": "mr_IN-google-medium",
        "voice_note": "official Piper voice (rhasspy/piper-voices)",
        "stt_model": "Docglasses-AI/indic-conformer-600m-sherpa-"
                     "onnx-int8 indicconformer-mr.int8.onnx",
    },
    "ta": {
        "name": "Tamil",
        "phrases": os.path.join(EVALS_DIR, "tamil_phrases.json"),
        "out": "tamil_stt_indic_results.json",
        "voice": "ta_IN-rasa_female-medium",
        "voice_note": "community Piper voice (tinisoft, CC-BY-4.0, "
                      "AI4Bharat Rasa data); Piper ships no official "
                      "Tamil voice",
        "stt_model": "Docglasses-AI/indic-conformer-600m-sherpa-"
                     "onnx-int8 indicconformer-ta.int8.onnx",
    },
    "bn": {
        "name": "Bengali",
        "phrases": os.path.join(EVALS_DIR, "bengali_phrases.json"),
        "out": "bengali_stt_indic_results.json",
        "voice": "bn_BD-google-medium",
        "voice_note": "official Piper voice (rhasspy/piper-voices)",
        "stt_model": "Docglasses-AI/indic-conformer-600m-sherpa-"
                     "onnx-int8 indicconformer-bn.int8.onnx",
    },
}

#: Punctuation stripped from both sides before WER.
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


def measure_lang(code: str, audio_dir: str) -> dict:
    """Render + recognise one language's phrase set; return results."""
    from peter.piper_tts import PiperSpeaker
    from peter.voice.stt import SherpaIndicConformerEngine, word_error_rate

    info = LANGS[code]
    phrases = load_phrases(info["phrases"])
    method = (
        f"SYNTHETIC — 12 everyday {info['name']} sentences rendered "
        f"by the {info['name']} Piper voice ({info['voice']}) and "
        f"recognised by the {info['name']} IndicConformer int8 model "
        f"({info['stt_model']}). Clean TTS audio, no noise, no real "
        "voice — a smoke signal, not a benchmark. No human listening "
        "test was done; TTS intelligibility is proxied by audio "
        "sanity markers + independent STT recovery (WER)."
    )
    base = {
        "set": code,
        "language": info["name"],
        "method": method,
        "synthesizer": f"piper-{code} ({info['voice']})",
        "synthesizer_note": info["voice_note"],
        "engine": "sherpa-indicconformer",
        "engine_lang": code,
        "model": info["stt_model"] + " (~659 MB)",
        "date": "2026-12-02",
        "n": len(phrases),
    }
    speaker = PiperSpeaker(lang=code)
    if not speaker.available():
        return {**base, "status": "blocked",
                "reason": f"Piper voice {info['voice']} unavailable"}
    engine = SherpaIndicConformerEngine(lang=code)
    if not engine.available():
        return {**base, "status": "blocked",
                "reason": f"STT engine unavailable: {engine.error}"}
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
    parser.add_argument("--langs", nargs="+",
                        choices=["mr", "ta", "bn", "all"], default=["all"])
    parser.add_argument("--out-dir", default=EVALS_DIR)
    args = parser.parse_args(argv)

    selected = ["mr", "ta", "bn"] if "all" in args.langs else args.langs
    exit_code = 0
    for code in selected:
        print(f"== {LANGS[code]['name']} ({code}) ==", flush=True)
        started = time.monotonic()
        result = measure_lang(
            code, os.path.join(args.out_dir, "audio", f"indic-{code}"))
        out_path = os.path.join(args.out_dir, LANGS[code]["out"])
        os.makedirs(args.out_dir, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2, ensure_ascii=False)
        print(f"  status={result['status']} mean_wer={result.get('mean_wer')} "
              f"mean_rtf={result.get('mean_rtf')} "
              f"exact={result.get('exact')}/{result.get('n_measured')} "
              f"tts={result.get('tts_synthesised')}/{result.get('n')} "
              f"({time.monotonic() - started:.0f}s) -> {out_path}",
              flush=True)
        if result["status"] != "measured":
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
