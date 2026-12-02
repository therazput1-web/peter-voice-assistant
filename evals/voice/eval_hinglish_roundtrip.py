"""Hinglish round-trip eval: Roman Hindi through the Hindi voice
(PETER 5.0, Phase 3, tasks 3.9/3.10).

What this measures — and what it does NOT:

* The measured defect: the Piper Hindi voice phonemises Latin text
  with English-ish rules, so Roman Hinglish came out wrong
  ("time batao" was heard as "टाइम वार्ता"). The fix
  (``peter/piper_tts.py``: transliterate Roman Hindi to Devanagari
  before synthesis) is measured here as a round trip: synthesise
  with the Hindi voice, recognise with the offline Vosk Hindi
  model, WER against the Devanagari reference.
* Two modes per phrase, same harness: ``before`` (raw Roman text
  straight to the voice — the old behaviour, via the unprepared
  synthesis path) and ``after`` (the current path, with
  transliteration). The improvement is the before/after WER
  difference, not an assertion.
* This is a proxy, not a listening test: no human listened. What
  it proves is that the words survive synthesis + independent
  recognition; what it does NOT prove is natural pronunciation.
  A fluent speaker still needs to listen (owner: user recruits).

Usage (from the repo root)::

    python evals/voice/eval_hinglish_roundtrip.py
        [--out evals/voice/hinglish_roundtrip_results.json]

Writes the results JSON plus 16 kHz mono WAVs under
``evals/voice/audio/hinglish-roundtrip/<mode>/``. Needs the Piper
Hindi voice and ``vosk-model-small-hi-0.22``; when either is
absent the run reports ``blocked`` instead of a zero.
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

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
EVALS_DIR = os.path.join(REPO_ROOT, "evals", "voice")

PHRASES_PATH = os.path.join(EVALS_DIR, "hinglish_roundtrip.json")
DEFAULT_OUT = os.path.join(EVALS_DIR, "hinglish_roundtrip_results.json")
VOSK_MODEL_DIR = os.path.join(
    os.path.expanduser("~"), ".peter", "vosk-model-small-hi-0.22")

METHOD = (
    "ROUND-TRIP PROXY — no human listening: 8 Roman Hinglish "
    "phrases synthesised by the Piper Hindi voice "
    "(hi_IN-pratham-medium) and recognised by the offline Vosk "
    "Hindi model (vosk-model-small-hi-0.22). WER is against the "
    "Devanagari reference in both modes. 'before' = raw Roman text "
    "straight to the voice (old behaviour); 'after' = Roman words "
    "transliterated to Devanagari first (PETER 5.0 Phase 3 fix in "
    "peter/piper_tts.py). Clean TTS audio, no noise, no real voice."
)

_STRIP_CHARS = "।.,?!\u0964\u0965"


def load_phrases(path: str) -> list[dict]:
    """Phrase list (``[{id, text, ref, gloss}]``)."""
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


def _recognise_wav(model, wav_path: str) -> tuple[str, float]:
    """Vosk recognise a 16 kHz WAV file -> (text, decode_ms)."""
    import vosk

    with wave.open(wav_path, "rb") as wav:
        pcm = wav.readframes(wav.getnframes())
    recognizer = vosk.KaldiRecognizer(model, 16000)
    started = time.monotonic()
    recognizer.AcceptWaveform(pcm)
    decode_ms = (time.monotonic() - started) * 1000.0
    hyp = json.loads(recognizer.FinalResult() or "{}").get("text", "")
    return hyp, decode_ms


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--out-dir", default=EVALS_DIR)
    args = parser.parse_args(argv)

    from peter.piper_tts import PiperSpeaker
    from peter.voice.stt import word_error_rate

    phrases = load_phrases(PHRASES_PATH)
    base = {
        "set": "hinglish-roundtrip",
        "method": METHOD,
        "synthesizer": "piper-hi (hi_IN-pratham-medium)",
        "engine": "vosk",
        "engine_lang": "hi",
        "model": "vosk-model-small-hi-0.22 (~40 MB, alphacephei)",
        "date": "2026-12-02",
        "n": len(phrases),
    }
    speaker = PiperSpeaker(lang="hi")
    if not speaker.available():
        result = {**base, "status": "blocked",
                  "reason": "Piper Hindi voice unavailable"}
    elif not os.path.isdir(VOSK_MODEL_DIR):
        result = {**base, "status": "blocked",
                  "reason": f"Vosk model missing: {VOSK_MODEL_DIR}"}
    else:
        import vosk

        try:
            model = vosk.Model(VOSK_MODEL_DIR)
        except Exception as exc:  # noqa: BLE001 - vosk.Model raises bare Exception
            result = {**base, "status": "blocked",
                      "reason": f"could not load Vosk model: {exc}"}
            _write(args.out, result)
            print(f"  status=blocked reason={result['reason']}")
            return 1
        rows: list[dict] = []
        for phrase in phrases:
            row = {"id": phrase["id"], "text": phrase["text"],
                   "ref": phrase["ref"]}
            for mode in ("before", "after"):
                if mode == "before":
                    # Old behaviour: raw Roman text, no preparation.
                    wav_bytes = speaker._synthesize_plain(phrase["text"])
                else:
                    wav_bytes = speaker.synthesize_wav(phrase["text"])
                audio_dir = os.path.join(
                    args.out_dir, "audio", "hinglish-roundtrip", mode)
                os.makedirs(audio_dir, exist_ok=True)
                wav_path = os.path.join(audio_dir, f"{phrase['id']}.wav")
                if not wav_bytes:
                    row[mode] = {"hyp": "", "wer": None,
                                 "status": "render-failed"}
                    continue
                with tempfile.NamedTemporaryFile(
                        suffix=".wav", delete=False) as tmp:
                    tmp.write(wav_bytes)
                    src = tmp.name
                ok = _ffmpeg_to_16k(src, wav_path)
                try:
                    os.unlink(src)
                except OSError:
                    pass
                if not ok:
                    row[mode] = {"hyp": "", "wer": None,
                                 "status": "render-failed"}
                    continue
                hyp, decode_ms = _recognise_wav(model, wav_path)
                wer = word_error_rate(
                    normalise(phrase["ref"]), normalise(hyp))
                row[mode] = {
                    "hyp": hyp, "wer": round(wer, 3),
                    "decode_ms": round(decode_ms, 1),
                    "status": "measured",
                    "audio": os.path.relpath(wav_path, REPO_ROOT),
                }
            rows.append(row)
        measured = [r for r in rows
                    if r["before"]["status"] == "measured"
                    and r["after"]["status"] == "measured"]
        result = {
            **base,
            "status": "measured" if measured else "blocked",
            "reason": ("no phrase rendered" if not measured else None),
            "n_measured": len(measured),
            "mean_wer_before": round(
                sum(r["before"]["wer"] for r in measured) / len(measured), 3)
            if measured else None,
            "mean_wer_after": round(
                sum(r["after"]["wer"] for r in measured) / len(measured), 3)
            if measured else None,
            "exact_before": sum(
                1 for r in measured if r["before"]["wer"] == 0.0),
            "exact_after": sum(
                1 for r in measured if r["after"]["wer"] == 0.0),
            "per_phrase": rows,
        }
    _write(args.out, result)
    print(f"  status={result['status']} "
          f"mean_wer before={result.get('mean_wer_before')} "
          f"after={result.get('mean_wer_after')} "
          f"exact before={result.get('exact_before')}/"
          f"{result.get('n_measured')} "
          f"after={result.get('exact_after')}/"
          f"{result.get('n_measured')} -> {args.out}")
    return 0 if result["status"] == "measured" else 1


def _write(out_path: str, result: dict) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    raise SystemExit(main())
