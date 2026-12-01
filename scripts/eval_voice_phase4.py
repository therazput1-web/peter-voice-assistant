"""Phase 4 voice evaluation (PETER 4.0, V3.1-V3.7).

Re-measures the voice stack on real models in this VM — it does not
quote Stream B's numbers, it re-runs them through the Phase 4 code,
and adds what Stream B could not run:

* ``wake`` — the shipped "Hey Peter" model through the retrain
  harness on TTS clips (positives / "peter pan" confusables /
  ordinary negatives). The clips are generated with gTTS when the
  network is up; without it the stage reports "blocked".
* ``stt`` — the 5-phrase Hindi set through sherpa IndicConformer
  (whole + VAD-chunked), Vosk small-hi (the incumbent baseline) and
  SraVaani streaming with the proper chunked recipe (first chunk
  >= 1.3 s, then 100 ms steps) — including first-partial latency,
  which Stream B could not measure.
* ``noise`` — the same 5 phrases with white noise mixed in at SNR
  20 / 10 / 5 dB, WER per engine (sherpa + Vosk).
* ``piper`` — Piper Hindi first-audio latency: cold (first
  synthesis, model load included) vs warm (second synthesis).
* ``endpoint`` — TunedSegmenter vs the default SpeechSegmenter on
  synthetic speech/pause/silence sequences: a 0.8 s mid-sentence
  pause must not end the segment; the end delay after real silence
  is measured.

Usage: ``python scripts/eval_voice_phase4.py [--only wake|stt|noise|
piper|endpoint] [--out evals/reports/voice-phase4-2026-12-01.json]``

Writes a JSON report and prints a one-page summary. Every number in
it is measured in this run; anything that could not run is reported
as blocked with its reason, never as zero. All numbers are VM
numbers — re-measure on the phone before any ship decision.
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import soundfile as sf

HINDI_DIR = "/home/hatch/workspace/peter-voice-scratch/stt-eval/hindi"
REF = {
    "p01": "समय क्या है",
    "p02": "आज का मौसम कैसा है",
    "p03": "मुझे एक टाइमर लगाना है",
    "p04": "कल मेरी परीक्षा है",
    "p05": "मेरा होमवर्क याद दिलाना",
}
WAKE_CLIPS = "/tmp/voice-phase4/wake-clips"
DEFAULT_OUT = "evals/reports/voice-phase4-2026-12-01.json"


def _rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def _load_wav(path: str) -> np.ndarray:
    audio, sr = sf.read(path, dtype="float32")
    assert sr == 16000, f"{path}: expected 16 kHz, got {sr}"
    return audio


def _pcm16(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()


def _mix_noise(audio: np.ndarray, snr_db: float, seed: int = 0) -> np.ndarray:
    """White noise mixed in at ``snr_db`` dB SNR (deterministic)."""
    rng = np.random.default_rng(seed)
    signal_rms = float(np.sqrt(np.mean(audio ** 2))) or 1e-6
    noise_rms = signal_rms / (10.0 ** (snr_db / 20.0))
    noise = rng.standard_normal(len(audio)).astype(np.float32) * noise_rms
    return np.clip(audio + noise, -1.0, 1.0)


# --------------------------------------------------------------------- wake
def stage_wake() -> dict:
    """Shipped wake-word model through the retrain harness."""
    from peter.voice.retrain import OpenWakeWordScorer, evaluate

    pos = os.path.join(WAKE_CLIPS, "positives")
    neg = os.path.join(WAKE_CLIPS, "negatives")
    if not (os.path.isdir(pos) and os.path.isdir(neg)):
        return {"status": "blocked",
                "reason": f"wake clips not generated ({WAKE_CLIPS})"}
    model = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "models", "hey-peter.onnx",
    )
    scorer = OpenWakeWordScorer(model_path=model)
    result = evaluate(pos, neg, scorer, threshold=0.7)
    return {
        "status": "measured",
        "model": "models/hey-peter.onnx (shipped, TTS-trained)",
        "clips": "gTTS (not the user's voice)",
        **result.to_dict(),
    }


# ---------------------------------------------------------------------- stt
def stage_stt() -> dict:
    """WER/RTF for sherpa, Vosk and SraVaani (chunked) on 5 phrases."""
    from peter.voice.stt import (
        SherpaIndicConformerEngine,
        SraVaaniEngine,
        VoskEngine,
        word_error_rate,
    )

    out: dict = {}
    # --- sherpa IndicConformer (whole + VAD-chunked) ---
    t0 = time.monotonic()
    sherpa = SherpaIndicConformerEngine(lang="hi")
    load_s = time.monotonic() - t0
    if sherpa.available():
        wers, rtfs, decode = [], [], []
        segments = []
        for name, ref in REF.items():
            audio = _load_wav(os.path.join(HINDI_DIR, f"{name}.wav"))
            segments.append(_pcm16(audio))
            result = sherpa.transcribe_pcm(_pcm16(audio))
            wers.append(word_error_rate(ref, result.text))
            rtfs.append(result.decode_ms / 1000.0 / (len(audio) / 16000))
            decode.append(result.decode_ms)
        chunked = sherpa.transcribe_segments(segments)
        chunked_wers = [
            word_error_rate(ref, r.text)
            for ref, r in zip(REF.values(), chunked)
        ]
        out["sherpa_indicconformer"] = {
            "status": "measured",
            "load_s": round(load_s, 2),
            "peak_rss_mb": round(_rss_mb()),
            "mean_wer": round(float(np.mean(wers)), 3),
            "mean_rtf": round(float(np.mean(rtfs)), 3),
            "mean_decode_ms": round(float(np.mean(decode)), 1),
            "vad_chunked_mean_wer": round(float(np.mean(chunked_wers)), 3),
            "per_phrase": [
                {"id": name, "ref": ref,
                 "wer": round(w, 3)}
                for (name, ref), w in zip(REF.items(), wers)
            ],
        }
    else:
        out["sherpa_indicconformer"] = {
            "status": "blocked", "reason": sherpa.error}
    # --- Vosk (incumbent baseline) ---
    vosk = VoskEngine()
    if vosk.available():
        wers = []
        for name, ref in REF.items():
            audio = _load_wav(os.path.join(HINDI_DIR, f"{name}.wav"))
            result = vosk.transcribe_pcm(_pcm16(audio))
            wers.append(word_error_rate(ref, result.text))
        out["vosk_small_hi"] = {
            "status": "measured",
            "mean_wer": round(float(np.mean(wers)), 3),
            "per_phrase": [
                {"id": name, "ref": ref, "wer": round(w, 3)}
                for (name, ref), w in zip(REF.items(), wers)
            ],
        }
    else:
        out["vosk_small_hi"] = {"status": "blocked", "reason": vosk.error}
    # --- SraVaani streaming, proper chunked recipe ---
    t0 = time.monotonic()
    sravaani = SraVaaniEngine()
    load_s = time.monotonic() - t0
    if sravaani.available():
        wers, first_partials, rtfs = [], [], []
        for name, ref in REF.items():
            audio = _load_wav(os.path.join(HINDI_DIR, f"{name}.wav"))
            t1 = time.monotonic()
            last = None
            for partial in sravaani.transcribe_chunked(_pcm16(audio)):
                last = partial
            wall = time.monotonic() - t1
            wers.append(word_error_rate(ref, last.text if last else ""))
            first_partials.append(sravaani.first_partial_ms)
            rtfs.append(wall / (len(audio) / 16000))
        out["sravaani_streaming_chunked"] = {
            "status": "measured",
            "load_s": round(load_s, 2),
            "peak_rss_mb": round(_rss_mb()),
            "mean_wer": round(float(np.mean(wers)), 3),
            "mean_rtf": round(float(np.mean(rtfs)), 3),
            "first_partial_ms": [
                None if v is None else round(v, 1) for v in first_partials
            ],
            "script_mix": (last.script_mix if last else {}),
            "per_phrase": [
                {"id": name, "ref": ref, "wer": round(w, 3)}
                for (name, ref), w in zip(REF.items(), wers)
            ],
        }
    else:
        out["sravaani_streaming_chunked"] = {
            "status": "blocked", "reason": sravaani.error}
    return out


# -------------------------------------------------------------------- noise
def stage_noise() -> dict:
    """WER at SNR 20/10/5 dB for sherpa + Vosk."""
    from peter.voice.stt import (
        SherpaIndicConformerEngine,
        VoskEngine,
        word_error_rate,
    )

    out: dict = {}
    engines = []
    sherpa = SherpaIndicConformerEngine(lang="hi")
    if sherpa.available():
        engines.append(("sherpa_indicconformer", sherpa))
    vosk = VoskEngine()
    if vosk.available():
        engines.append(("vosk_small_hi", vosk))
    if not engines:
        return {"status": "blocked", "reason": "no STT engine available"}
    for snr in (20, 10, 5):
        for name, engine in engines:
            wers = []
            for clip, ref in REF.items():
                audio = _load_wav(os.path.join(HINDI_DIR, f"{clip}.wav"))
                noisy = _mix_noise(audio, snr, seed=hash(clip) % 1000)
                result = engine.transcribe_pcm(_pcm16(noisy))
                wers.append(word_error_rate(ref, result.text))
            out.setdefault(name, {})[f"snr_{snr}db_wer"] = round(
                float(np.mean(wers)), 3)
    # Clean reference, for the same engines.
    for name, engine in engines:
        wers = []
        for clip, ref in REF.items():
            audio = _load_wav(os.path.join(HINDI_DIR, f"{clip}.wav"))
            result = engine.transcribe_pcm(_pcm16(audio))
            wers.append(word_error_rate(ref, result.text))
        out[name]["clean_wer"] = round(float(np.mean(wers)), 3)
    out["status"] = "measured"
    out["noise"] = "white noise, deterministic seed"
    return out


# -------------------------------------------------------------------- piper
def stage_piper() -> dict:
    """Piper Hindi first-audio latency: cold vs warm."""
    from peter.voice.tts import StreamingSpeaker

    sentences = [
        "अभी शाम सात बजे हैं।",
        "आज का मौसम अच्छा है, हल्की धूप निकली है।",
        "आपका टाइमर पाँच मिनट के लिए लगा दिया गया है।",
    ]
    speaker = StreamingSpeaker(lang="hi")
    runs = []
    for i, sentence in enumerate(sentences):
        summary = speaker.speak(sentence)
        runs.append({
            "sentence": sentence,
            "first_audio_ms": summary["first_audio_ms"],
            "total_ms": summary["total_ms"],
            "engine": summary["engine"],
            "cold": i == 0,
        })
    return {
        "status": "measured" if runs[0]["engine"] != "none" else "blocked",
        "reason": ("Piper unavailable (no package or voice model)"
                   if runs[0]["engine"] == "none" else None),
        "runs": runs,
        "note": "Cold run includes the one-time voice-model load "
                "(~63 MB ONNX); warm runs are the per-turn cost.",
    }


# ----------------------------------------------------------------- endpoint
def stage_endpoint() -> dict:
    """Tuned vs default endpointing on synthetic sequences."""
    from peter.vad import SpeechSegmenter
    from peter.voice.endpointing import (
        EndpointConfig,
        measure_endpointing,
    )

    def decisions(speech_s: float, pause_s: float, speech2_s: float,
                  silence_s: float, frame_ms: float = 20.0):
        def n(s):
            return int(s * 1000 / frame_ms)
        return ([True] * n(speech_s) + [False] * n(pause_s)
                + [True] * n(speech2_s) + [False] * n(silence_s))

    seq = decisions(2.0, 0.8, 2.0, 3.0)  # mid-sentence 0.8 s pause
    tuned = measure_endpointing(
        seq, config=EndpointConfig())
    # Default segmenter, same sequence, 1.5 s silence_after_speech.
    default_seg = SpeechSegmenter(
        max_seconds=30.0, wait_for_speech=5.0, silence_after_speech=1.5)
    now = 0.0
    default_reason, default_frames = None, 0
    for d in seq:
        now += 0.02
        default_frames += 1
        default_reason = default_seg.update(d, now=now)
        if default_reason is not None:
            break
    # Noise blip: 100 ms of speech then silence.
    blip = measure_endpointing(
        [True] * 5 + [False] * 300, config=EndpointConfig())
    return {
        "status": "measured",
        "mid_sentence_pause_0.8s": {
            "tuned": tuned,
            "default_1.5s": {
                "stop_reason": default_reason,
                "frames_consumed": default_frames,
            },
        },
        "noise_blip_100ms": blip,
        "tuned_config": EndpointConfig().to_dict(),
    }


# --------------------------------------------------------------------- main
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only", choices=["wake", "stt", "noise", "piper", "endpoint"],
        default=None, help="run one stage only")
    parser.add_argument("--out", default=DEFAULT_OUT,
                        help="JSON report path")
    args = parser.parse_args(argv)

    stages = {
        "wake": stage_wake,
        "stt": stage_stt,
        "noise": stage_noise,
        "piper": stage_piper,
        "endpoint": stage_endpoint,
    }
    selected = [args.only] if args.only else list(stages)
    report: dict = {
        "date": "2026-12-01",
        "env": "VM, Python 3.12.3, sherpa-onnx 2.0.3, "
               "test set: 5 clean gTTS Hindi phrases (10.2 s total)",
        "caveat": "VM numbers under load, no AVX2. Re-measure on the "
                  "phone and on real voice before any ship decision.",
        "stages": {},
    }
    for name in selected:
        print(f"== {name} ==", flush=True)
        try:
            report["stages"][name] = stages[name]()
        except Exception as exc:  # noqa: BLE001 - a stage must not kill the run
            report["stages"][name] = {"status": "error", "reason": str(exc)}
        print(json.dumps(report["stages"][name], indent=2,
                         ensure_ascii=False)[:2000], flush=True)
    out_path = args.out
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    print(f"report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
