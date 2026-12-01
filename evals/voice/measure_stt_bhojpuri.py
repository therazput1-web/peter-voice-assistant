"""Synthetic-proxy STT measurement for Bhojpuri + expanded Hindi (P4.1, item 94).

What this measures — and what it does NOT:

* Bhojpuri has NO STT model of its own. It is recognised by the
  Hindi acoustic model (Sherpa IndicConformer hi int8), and the
  audio here is Bhojpuri text rendered by a *Hindi* TTS voice.
  That is a synthetic proxy twice over (Hindi voice, Hindi model),
  not Bhojpuri speech and not a Bhojpuri benchmark. The results
  JSON says so in its ``method`` field; quote it, not the WER
  alone.
* The Hindi set is the same method (Hindi TTS -> Hindi model), so
  it is comparable with the Phase 4 5-phrase set — except the
  synthesiser may differ run to run (see below), which the JSON
  records per run.

Synthesiser: gTTS ``hi`` first (the Phase 4 method), probed on
one phrase with retries. Google rate-limits gTTS from this VM
(HTTP 429, observed 1 Dec 2026); when the probe fails the whole
run falls back to the local Piper Hindi voice
(``hi_IN-pratham-medium``) and records
``synthesizer: "piper-hi (fallback: gTTS 429)"`` — never a silent
substitution. One synthesiser per run, never a mix.

Usage (from the repo root)::

    python evals/voice/measure_stt_bhojpuri.py [--sets bhojpuri|hindi|both]
        [--force-piper] [--out-dir evals/voice]

Writes ``bhojpuri_stt_proxy_results.json`` and/or
``hindi_stt_expanded_results.json`` plus 16 kHz mono WAVs under
``evals/voice/audio/<set>/`` so a run can be re-checked phrase by
phrase. Needs the Hindi Sherpa model in ``~/.peter/models/``;
when it is absent the run reports ``blocked`` instead of a zero.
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

import numpy as np
import soundfile as sf

REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
EVALS_DIR = os.path.join(REPO_ROOT, "evals", "voice")

BHOJPURI_PHRASES = os.path.join(EVALS_DIR, "bhojpuri_phrases.json")
HINDI_PHRASES = os.path.join(EVALS_DIR, "hindi_phrases_expanded.json")

METHOD_BHOJPURI = (
    "SYNTHETIC PROXY — NOT Bhojpuri speech: 24 everyday Bhojpuri "
    "sentences (Devanagari) rendered by a Hindi TTS voice and "
    "recognised by the Hindi acoustic model (Sherpa IndicConformer "
    "hi int8). Bhojpuri has no own STT model; the Hindi model is "
    "the documented fallback (peter/voice/languages.py, bho: "
    "partial). Clean TTS audio, no noise, no real voice."
)
METHOD_HINDI = (
    "SYNTHETIC — 15 Hindi sentences (the Phase 4 5-phrase set plus "
    "10 more, same method) rendered by a Hindi TTS voice and "
    "recognised by the Hindi acoustic model (Sherpa IndicConformer "
    "hi int8). Clean TTS audio, no noise, no real voice — a smoke "
    "signal, not a benchmark."
)


def load_phrases(path: str) -> list[dict]:
    """Phrase list (``[{id, text, gloss}]``) from a JSON file."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)["phrases"]


def _ffmpeg_to_16k(src: str, dst: str) -> bool:
    """Convert any audio file to 16 kHz mono WAV (ffmpeg)."""
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", src,
         "-ar", "16000", "-ac", "1", dst],
        capture_output=True, text=True)
    return result.returncode == 0 and os.path.isfile(dst)


def render_gtts(text: str, out_wav: str) -> bool:
    """gTTS ``hi`` -> 16 kHz mono WAV. False on any failure (incl. 429)."""
    try:
        from gtts import gTTS
    except ImportError:
        return False
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        mp3_path = tmp.name
    try:
        gTTS(text=text, lang="hi").save(mp3_path)
    except Exception:
        return False
    ok = _ffmpeg_to_16k(mp3_path, out_wav)
    try:
        os.unlink(mp3_path)
    except OSError:
        pass
    return ok


def render_piper(text: str, out_wav: str) -> bool:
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


def choose_synthesizer(probe_text: str, force_piper: bool = False,
                       retries: int = 2, retry_sleep_s: float = 15.0
                       ) -> tuple[str, str]:
    """Pick one synthesiser for the whole run.

    Returns ``(name, note)``. gTTS is probed on ``probe_text``;
    when it fails after ``retries`` the run uses Piper and the note
    records why, so the substitution is explicit, never silent.
    """
    if force_piper:
        return "piper-hi", "forced (--force-piper); gTTS not attempted"
    with tempfile.TemporaryDirectory() as tmp:
        probe_wav = os.path.join(tmp, "probe.wav")
        for attempt in range(retries + 1):
            if render_gtts(probe_text, probe_wav):
                return "gtts-hi", "gTTS hi rendered (Phase 4 method)"
            if attempt < retries:
                time.sleep(retry_sleep_s)
    return ("piper-hi",
            "fallback: gTTS hi failed (HTTP 429 rate-limit observed "
            "1 Dec 2026) after retries; whole run uses the local "
            "Piper Hindi voice instead")


def _load_pcm16(path: str) -> tuple[bytes, float]:
    """16 kHz mono WAV -> (PCM bytes, duration seconds)."""
    audio, sr = sf.read(path, dtype="float32")
    if sr != 16000:
        raise ValueError(f"{path}: expected 16 kHz, got {sr}")
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    return pcm, len(audio) / sr


def measure_set(set_name: str, phrases_path: str, engine_lang: str,
                synthesizer: str, audio_dir: str) -> dict:
    """Render + recognise one phrase set; return the results dict."""
    from peter.voice.stt import (
        SherpaIndicConformerEngine,
        word_error_rate,
    )

    phrases = load_phrases(phrases_path)
    method = METHOD_BHOJPURI if set_name == "bhojpuri" else METHOD_HINDI
    engine = SherpaIndicConformerEngine(lang=engine_lang)
    if not engine.available():
        return {
            "set": set_name,
            "status": "blocked",
            "reason": f"STT engine unavailable: {engine.error}",
            "method": method,
            "synthesizer": synthesizer,
        }
    render = render_gtts if synthesizer == "gtts-hi" else render_piper
    os.makedirs(audio_dir, exist_ok=True)
    rows: list[dict] = []
    for phrase in phrases:
        wav_path = os.path.join(audio_dir, f"{phrase['id']}.wav")
        if not render(phrase["text"], wav_path):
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
        wer = word_error_rate(phrase["text"], result.text)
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
        "set": set_name,
        "status": "measured" if measured else "blocked",
        "reason": ("no phrase rendered" if not measured else None),
        "method": method,
        "synthesizer": synthesizer,
        "engine": "sherpa-indicconformer",
        "engine_lang": engine_lang,
        "model": "ngiftsun/indicconformer-hi-int8-sherpa "
                 "(model.int8-matmul.onnx, 198 MB)",
        "date": "2026-12-01",
        "n": len(phrases),
        "n_measured": len(measured),
        "mean_wer": round(float(np.mean([r["wer"] for r in measured])), 3)
        if measured else None,
        "mean_rtf": round(float(np.mean([r["rtf"] for r in measured])), 3)
        if measured else None,
        "exact": sum(1 for r in measured if r["wer"] == 0.0),
        "per_phrase": rows,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sets", choices=["bhojpuri", "hindi", "both"],
                        default="both")
    parser.add_argument("--force-piper", action="store_true",
                        help="skip the gTTS probe; use Piper for all")
    parser.add_argument("--out-dir", default=EVALS_DIR)
    args = parser.parse_args(argv)

    sets = {
        "bhojpuri": (BHOJPURI_PHRASES, "bho",
                     "bhojpuri_stt_proxy_results.json"),
        "hindi": (HINDI_PHRASES, "hi",
                  "hindi_stt_expanded_results.json"),
    }
    selected = ["bhojpuri", "hindi"] if args.sets == "both" else [args.sets]
    probe_text = load_phrases(BHOJPURI_PHRASES)[0]["text"]
    synthesizer, synth_note = choose_synthesizer(
        probe_text, force_piper=args.force_piper)
    print(f"synthesizer: {synthesizer} ({synth_note})", flush=True)
    exit_code = 0
    for name in selected:
        phrases_path, engine_lang, out_name = sets[name]
        print(f"== {name} ==", flush=True)
        result = measure_set(
            name, phrases_path, engine_lang, synthesizer,
            os.path.join(args.out_dir, "audio", name))
        result["synthesizer_note"] = synth_note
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
