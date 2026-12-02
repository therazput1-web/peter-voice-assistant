"""Vosk STT measurement for Hindi + Bhojpuri (PETER 5.0, Phase 3, tasks 3.9/3.10).

What this measures — and what it does NOT:

* The OFFLINE Vosk path Peter actually ships
  (``peter/offline.py`` + ``vosk-model-small-hi-0.22`` in
  ``~/.peter``), not the Sherpa IndicConformer numbers from the
  Phase 4 / 4.1 evals. The earlier Hindi (WER 0.033) and Bhojpuri
  (WER 0.296) results were Sherpa + gTTS/Piper; this run is Vosk +
  Piper, so the numbers are NOT comparable across engines — they
  answer "how good is the Vosk path the user can run offline".
* Synthesiser: the local Piper Hindi voice
  (``hi_IN-pratham-medium``) for BOTH sets — Bhojpuri has no own
  TTS voice (see ``peter/voice/bhojpuri.py``), so Bhojpuri audio
  here is Bhojpuri text in a Hindi voice, recognised by the Hindi
  Vosk model. That is a synthetic proxy twice over, not Bhojpuri
  speech and not a Bhojpuri benchmark. The results JSON says so.
* Clean TTS audio, no noise, no real voice — a smoke signal, not
  a benchmark. Real-speaker accuracy still needs recordings from
  native speakers (owner: user recruits).

Usage (from the repo root)::

    python evals/voice/measure_stt_vosk.py [--sets hindi|bhojpuri|both]
        [--out-dir evals/voice]

Writes ``hindi_stt_vosk_results.json`` and/or
``bhojpuri_stt_vosk_results.json`` plus 16 kHz mono WAVs under
``evals/voice/audio/vosk-<set>/`` so a run can be re-checked
phrase by phrase. Needs ``vosk-model-small-hi-0.22`` in
``~/.peter`` and the Piper Hindi voice; when either is absent
the run reports ``blocked`` instead of a zero.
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

HINDI_PHRASES = os.path.join(EVALS_DIR, "hindi_phrases_expanded.json")
BHOJPURI_PHRASES = os.path.join(EVALS_DIR, "bhojpuri_phrases.json")

VOSK_MODEL_DIR = os.path.join(
    os.path.expanduser("~"), ".peter", "vosk-model-small-hi-0.22")

METHOD_HINDI = (
    "SYNTHETIC — 15 Hindi sentences (the Phase 4 5-phrase set plus "
    "10 more) rendered by the local Piper Hindi voice "
    "(hi_IN-pratham-medium) and recognised by the OFFLINE Vosk "
    "small Hindi model (vosk-model-small-hi-0.22, ~40 MB). Clean "
    "TTS audio, no noise, no real voice — a smoke signal for the "
    "offline Vosk path, not a benchmark. NOT comparable with the "
    "Sherpa IndicConformer numbers (different engine)."
)
METHOD_BHOJPURI = (
    "SYNTHETIC PROXY — NOT Bhojpuri speech: 24 everyday Bhojpuri "
    "sentences (Devanagari) rendered by a Hindi TTS voice (Piper "
    "hi_IN-pratham-medium) and recognised by the Hindi Vosk model "
    "(vosk-model-small-hi-0.22). Bhojpuri has no own STT model and "
    "no own TTS voice; the Hindi model/voice is the documented "
    "fallback (peter/voice/languages.py, bho: partial; "
    "peter/voice/bhojpuri.py). Clean TTS audio, no noise, no real "
    "voice."
)

#: Punctuation the recogniser may add or drop; stripped from both
#: sides before WER so a trailing danda does not count as an error.
_STRIP_CHARS = "।.,?!\u0964\u0965"


def load_phrases(path: str) -> list[dict]:
    """Phrase list (``[{id, text, gloss}]``) from a JSON file."""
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


def render_piper_hi(text: str, out_wav: str) -> bool:
    """Local Piper Hindi voice -> 16 kHz mono WAV. False on failure."""
    from peter.piper_tts import PiperSpeaker

    speaker = PiperSpeaker(lang="hi")
    if not speaker.available():
        return False
    wav_bytes = speaker.synthesize_wav(text)
    if not wav_bytes:
        return False
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp.write(wav_bytes)
        src = tmp.name
    ok = _ffmpeg_to_16k(src, out_wav)
    try:
        os.unlink(src)
    except OSError:
        pass
    return ok


def _load_pcm16(path: str) -> tuple[bytes, float]:
    """16 kHz mono WAV -> (PCM bytes, duration seconds)."""
    import wave

    with wave.open(path, "rb") as wav:
        frames = wav.readframes(wav.getnframes())
        duration = wav.getnframes() / wav.getframerate()
    return frames, duration


def measure_set(set_name: str, phrases_path: str, audio_dir: str) -> dict:
    """Render + recognise one phrase set with Vosk; return results."""
    from peter.voice.stt import word_error_rate

    phrases = load_phrases(phrases_path)
    method = METHOD_BHOJPURI if set_name == "bhojpuri" else METHOD_HINDI
    base = {
        "set": set_name,
        "method": method,
        "synthesizer": "piper-hi (hi_IN-pratham-medium)",
        "engine": "vosk",
        "engine_lang": "hi",
        "model": "vosk-model-small-hi-0.22 (~40 MB, alphacephei)",
        "date": "2026-12-02",
        "n": len(phrases),
    }
    if not os.path.isdir(VOSK_MODEL_DIR):
        return {**base, "status": "blocked",
                "reason": f"Vosk model missing: {VOSK_MODEL_DIR}"}
    try:
        import vosk
    except ImportError:
        return {**base, "status": "blocked",
                "reason": "vosk package is not installed"}
    try:
        model = vosk.Model(VOSK_MODEL_DIR)
    except Exception as exc:  # noqa: BLE001 - vosk.Model raises bare Exception on a bad dir
        return {**base, "status": "blocked",
                "reason": f"could not load Vosk model: {exc}"}
    os.makedirs(audio_dir, exist_ok=True)
    rows: list[dict] = []
    for phrase in phrases:
        wav_path = os.path.join(audio_dir, f"{phrase['id']}.wav")
        if not render_piper_hi(phrase["text"], wav_path):
            rows.append({
                "id": phrase["id"], "ref": phrase["text"],
                "hyp": "", "wer": None, "rtf": None,
                "decode_ms": None, "duration_s": None,
                "status": "render-failed",
                "audio": os.path.relpath(wav_path, REPO_ROOT),
            })
            continue
        pcm, duration_s = _load_pcm16(wav_path)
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
        "reason": ("no phrase rendered" if not measured else None),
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
    parser.add_argument("--out-dir", default=EVALS_DIR)
    args = parser.parse_args(argv)

    sets = {
        "hindi": (HINDI_PHRASES, "hindi_stt_vosk_results.json"),
        "bhojpuri": (BHOJPURI_PHRASES, "bhojpuri_stt_vosk_results.json"),
    }
    selected = ["hindi", "bhojpuri"] if args.sets == "both" else [args.sets]
    exit_code = 0
    for name in selected:
        phrases_path, out_name = sets[name]
        print(f"== {name} (Vosk) ==", flush=True)
        result = measure_set(
            name, phrases_path,
            os.path.join(args.out_dir, "audio", f"vosk-{name}"))
        out_path = os.path.join(args.out_dir, out_name)
        os.makedirs(args.out_dir, exist_ok=True)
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
