"""Vosk FULL Hindi model measurement for Hindi + Bhojpuri
(PETER 6.0, Phase 3 — multilingual / model selection).

Question: does the full Vosk Hindi model (vosk-model-hi-0.22,
~153 MB, larger acoustic model + larger graph) recognise the
SAME audio better than the small model (vosk-model-small-hi-0.22,
~40 MB) that Peter ships offline?

Design — a clean A/B, nothing else changes:

* SAME audio: the 16 kHz mono WAVs already rendered for the
  5.0 Phase 3 run (``evals/voice/audio/vosk-hindi/`` and
  ``evals/voice/audio/vosk-bhojpuri/``, Piper hi_IN-pratham-medium).
  No re-rendering, no new TTS.
* SAME phrases, SAME WER code (``peter.voice.stt.word_error_rate``,
  same normalisation as ``measure_stt_vosk.py``).
* ONLY the Vosk model directory differs.

So any WER change is the model's, not the audio's. Baseline to
compare against: ``hindi_stt_vosk_results.json`` (Hindi 0.067)
and ``bhojpuri_stt_vosk_results.json`` (Bhojpuri 0.391), both
2 Dec 2026, small model.

Caveats, stated up front:

* Bhojpuri is still a synthetic proxy twice over (Hindi voice,
  Hindi model). A better Hindi model recognising Bhojpuri words
  better does NOT make it a Bhojpuri model — the errors that are
  Bhojpuri-specific words (रउरा, तोहर, कहवाँ) stay structural.
* The full model is ~4x the size of the small one. Even if WER
  improves, shipping it is a separate decision (phone RAM/storage,
  ``peter/offline.py`` model registry) — this script measures, it
  does not switch Peter's default.

Usage (from the repo root)::

    python evals/voice/measure_vosk_full.py [--sets hindi|bhojpuri|both]

Needs ``~/.peter/vosk-model-hi-0.22`` (downloaded for this
experiment; NOT Peter's shipped model) and the existing WAVs.
Writes ``<set>_stt_vosk_full_results.json``. When the model or
the WAVs are absent the run reports ``blocked``, not a zero.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
EVALS_DIR = os.path.join(REPO_ROOT, "evals", "voice")

FULL_MODEL_DIR = os.path.join(
    os.path.expanduser("~"), ".peter", "vosk-model-hi-0.22")

SETS = {
    "hindi": {
        "phrases": os.path.join(EVALS_DIR, "hindi_phrases_expanded.json"),
        "audio_dir": os.path.join(EVALS_DIR, "audio", "vosk-hindi"),
        "out": "hindi_stt_vosk_full_results.json",
        "baseline": "hindi_stt_vosk_results.json (small model, WER 0.067)",
    },
    "bhojpuri": {
        "phrases": os.path.join(EVALS_DIR, "bhojpuri_phrases.json"),
        "audio_dir": os.path.join(EVALS_DIR, "audio", "vosk-bhojpuri"),
        "out": "bhojpuri_stt_vosk_full_results.json",
        "baseline": "bhojpuri_stt_vosk_results.json (small model, WER 0.391)",
    },
}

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


def measure_set(set_name: str) -> dict:
    """Recognise one set's existing WAVs with the full Vosk model."""
    from peter.voice.stt import word_error_rate

    info = SETS[set_name]
    phrases = load_phrases(info["phrases"])
    method = (
        "SYNTHETIC — same audio as the 2 Dec 2026 small-model run "
        f"(Piper hi_IN-pratham-medium WAVs in audio/vosk-{set_name}/), "
        "same phrases, same WER code; ONLY the recogniser differs: "
        "the FULL Vosk Hindi model vosk-model-hi-0.22 (~153 MB) "
        "instead of vosk-model-small-hi-0.22 (~40 MB). A/B model "
        "selection test. Baseline: " + info["baseline"] + ". "
        + ("Bhojpuri is a synthetic proxy twice over (Hindi voice, "
           "Hindi model) — a better Hindi model is not a Bhojpuri "
           "model." if set_name == "bhojpuri" else
           "Clean TTS audio, no noise, no real voice.")
    )
    base = {
        "set": set_name,
        "method": method,
        "synthesizer": "piper-hi (hi_IN-pratham-medium) — same WAVs as "
                       "the small-model run, not re-rendered",
        "engine": "vosk",
        "engine_lang": "hi",
        "model": "vosk-model-hi-0.22 (full, ~153 MB, alphacephei)",
        "date": "2026-12-08",
        "n": len(phrases),
    }
    if not os.path.isdir(FULL_MODEL_DIR):
        return {**base, "status": "blocked",
                "reason": f"Full Vosk model missing: {FULL_MODEL_DIR}"}
    try:
        import vosk
    except ImportError:
        return {**base, "status": "blocked",
                "reason": "vosk package is not installed"}
    try:
        model = vosk.Model(FULL_MODEL_DIR)
    except Exception as exc:  # noqa: BLE001 - vosk.Model raises bare Exception
        return {**base, "status": "blocked",
                "reason": f"could not load full Vosk model: {exc}"}
    rows: list[dict] = []
    for phrase in phrases:
        wav_path = os.path.join(info["audio_dir"], f"{phrase['id']}.wav")
        if not os.path.isfile(wav_path):
            rows.append({
                "id": phrase["id"], "ref": phrase["text"],
                "hyp": "", "wer": None, "rtf": None,
                "decode_ms": None, "duration_s": None,
                "status": "audio-missing",
                "audio": os.path.relpath(wav_path, REPO_ROOT),
            })
            continue
        with wave.open(wav_path, "rb") as wav:
            pcm = wav.readframes(wav.getnframes())
            duration_s = wav.getnframes() / wav.getframerate()
        recognizer = vosk.KaldiRecognizer(model, 16000)
        started = time.monotonic()
        recognizer.AcceptWaveform(pcm)
        decode_ms = (time.monotonic() - started) * 1000.0
        hyp = json.loads(
            recognizer.FinalResult() or "{}").get("text", "")
        wer = word_error_rate(
            normalise(phrase["text"]), normalise(hyp))
        rows.append({
            "id": phrase["id"], "ref": phrase["text"],
            "hyp": hyp, "wer": round(wer, 3),
            "rtf": round(decode_ms / 1000.0 / duration_s, 3)
            if duration_s else None,
            "decode_ms": round(decode_ms, 1),
            "duration_s": round(duration_s, 2),
            "status": "measured",
            "audio": os.path.relpath(wav_path, REPO_ROOT),
        })
    measured = [r for r in rows if r["status"] == "measured"]
    return {
        **base,
        "status": "measured" if measured else "blocked",
        "reason": ("no phrase measured" if not measured else None),
        "n_measured": len(measured),
        "mean_wer": round(
            sum(r["wer"] for r in measured) / len(measured), 3)
        if measured else None,
        "mean_rtf": round(
            sum(r["rtf"] for r in measured) / len(measured), 3)
        if measured else None,
        "exact": sum(1 for r in measured if r["wer"] == 0.0),
        "per_phrase": rows,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sets", choices=["hindi", "bhojpuri", "both"],
                        default="both")
    args = parser.parse_args(argv)

    selected = ["hindi", "bhojpuri"] if args.sets == "both" else [args.sets]
    exit_code = 0
    for name in selected:
        print(f"== {name} (Vosk FULL model) ==", flush=True)
        result = measure_set(name)
        out_path = os.path.join(EVALS_DIR, SETS[name]["out"])
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2, ensure_ascii=False)
        print(f"  status={result['status']} mean_wer={result.get('mean_wer')} "
              f"mean_rtf={result.get('mean_rtf')} "
              f"exact={result.get('exact')}/{result.get('n_measured')} "
              f"-> {out_path}", flush=True)
        if result["status"] != "measured":
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
