#!/usr/bin/env python3
"""PETER 5.0 Phase 1 latency measurement harness (item 1.9).

Measures, separately and with the real components available in this
VM, the four stages the 5.0 brief budgets (first audio <1 s, P95
total <2 s):

- **inference** — the real on-device GGUF model
  (``~/.peter/models/qwen2.5-1.5b-instruct-q4_k_m.gguf``) via
  :class:`peter.llm.LocalLLM`, one short question per sample
  (``max_tokens=32``, temperature 0.0). Model *load* time is
  reported separately and is NOT included in per-sample times.
- **stt** — the real Vosk Hindi model
  (``~/.peter/vosk-model-small-hi-0.22``) via
  :class:`peter.offline.OfflineRecognizer`. There is no microphone
  in this VM, so the audio is real Piper-synthesised Hindi speech
  (see below) decoded through the production recogniser — a decode
  measurement on real audio, not a microphone measurement. Fixtures
  are resampled to 16 kHz first: the Vosk model expects 16 kHz and
  the Piper voice records at 22,050 Hz.
- **tts** — the real Piper Hindi voice
  (``~/.peter/piper/hi_IN-pratham-medium.onnx``) via
  :class:`peter.piper_tts.PiperSpeaker`: total synthesis time per
  sentence plus time-to-first-audio-chunk.
- **total_local** — end-to-end text-mode ``Assistant.handle`` for
  the local-skill commands in :data:`peter.latency.BENCHMARK_COMMANDS`
  (no LLM), via :func:`peter.latency.run_benchmark`.
- **total_llm** — end-to-end text-mode ``Assistant.handle`` for
  prompts verified (via ``_last_llm_ms > 0``) to reach the on-device
  LLM, after one warm-up call that absorbs one-off loads and is
  reported separately, not counted. Sample count is small by design
  (each sample is a full model generation on a shared CPU).

The STT audio fixtures are synthesised with the same Piper voice
used for the TTS stage, so no recorded human speech is needed and
no personal data is involved. Synthesis happens once per fixture;
only the decode is timed.

Every number is wall-clock on THIS machine (see the ``hardware``
section of the report). This VM is a shared-CPU Linux VM, so these
numbers are a VM baseline, not a laptop or phone result — and the
voice first-audio / P95 targets can only be settled on a real
device. A component that cannot be measured here is reported as
``"measured": false`` with the exact reason; no number is invented.

Usage (from the repo root, with the test venv)::

    python evals/latency/measure_latency.py [--samples N] [--out PATH]
    python evals/latency/measure_latency.py --skip-llm   # TTS/STT/local only

The JSON report is written to ``evals/latency/reports/`` by default.
"""

from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import platform
import shutil
import sys
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from peter.latency import (  # noqa: E402
    BENCHMARK_COMMANDS,
    VOICE_TARGETS_MS,
    run_benchmark,
    summarize_latencies,
)

#: Short, fixed inference prompts (deterministic, temp 0.0). These
#: are measurement probes only — they are NOT benchmark prompts and
#: nothing here touches ``evals/benchmarks/prompts.json``.
INFERENCE_PROMPTS = [
    "What is the capital of France?",
    "What is 17 plus 25?",
    "Name one primary colour.",
    "What is the largest planet?",
    "Translate 'thank you' to Hindi.",
    "What is the boiling point of water in Celsius?",
    "Name the first month of the year.",
    "What is 9 times 6?",
    "What colour is the sky on a clear day?",
    "Who wrote Romeo and Juliet?",
]

#: Hindi sentences for TTS synthesis and (as synthesised audio) STT.
#: Short, everyday sentences the Hindi voice and model both cover.
HINDI_SENTENCES = [
    "नमस्ते, आप कैसे हैं?",
    "आज का मौसम अच्छा है।",
    "मुझे एक कहानी सुनाओ।",
    "समय क्या हुआ है?",
    "धन्यवाद, फिर मिलेंगे।",
]

#: Prompts intended to reach the on-device LLM through
#: Assistant.handle. The first is the warm-up call (one-off loads).
#: Whether each prompt really reaches the LLM is verified per run
#: via ``_last_llm_ms`` — prompts answered by a local skill are
#: reported as ``not_llm_path`` and never counted (first run, 1 Dec
#: 2026: "tell me a short joke about cats" and "give me one tip for
#: better sleep" were answered locally in ~ms).
LLM_TOTAL_PROMPTS = [
    "why is the sky blue",
    "what is the difference between a virus and a bacterium",
    "explain why the moon changes shape",
    "what causes rain",
    "why do we dream",
    "describe how a computer works in simple words",
]


def hardware_context() -> dict:
    """Everything a reader needs to discount (or trust) the numbers."""
    mem_total_mb = None
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    mem_total_mb = round(int(line.split()[1]) / 1024)
                    break
    except OSError:
        pass
    return {
        "machine": platform.machine(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_count_logical": os.cpu_count(),
        "mem_total_mb": mem_total_mb,
        "cpu_model": _cpu_model(),
        "note": (
            "Shared-CPU Linux VM (this run: 1.5 vCPU share, ~8 GB RAM). "
            "No microphone, no speaker, no GPU. Numbers are wall-clock "
            "on this VM only — not a laptop or phone result."
        ),
    }


def _cpu_model() -> str | None:
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        return None
    return None


def _file_info(path: str | None) -> dict:
    if not path or not os.path.exists(path):
        return {"present": False, "path": path}
    size = os.path.getsize(path)
    return {"present": True, "path": path, "size_mb": round(size / (1024 * 1024), 1)}


def measure_inference(samples: int) -> dict:
    """Real GGUF inference latency, one short question per sample."""
    from peter.llm import LocalLLM, find_model

    model_path = find_model()
    info = _file_info(model_path)
    if model_path is None:
        return {"measured": False, "reason": "no GGUF model found", "model": info}
    llm = LocalLLM(model_path=model_path, n_ctx=1024)
    if not llm.available():
        return {"measured": False, "reason": "LLM backend unavailable", "model": info}
    load_started = time.monotonic()
    if not llm.load():
        return {"measured": False, "reason": f"model load failed: {llm.error}", "model": info}
    load_ms = round((time.monotonic() - load_started) * 1000.0, 1)
    times: list[float] = []
    replies: list[dict] = []
    for i in range(samples):
        prompt = INFERENCE_PROMPTS[i % len(INFERENCE_PROMPTS)]
        started = time.monotonic()
        reply = llm.ask(prompt, max_tokens=32, temperature=0.0)
        elapsed = (time.monotonic() - started) * 1000.0
        times.append(elapsed)
        replies.append(
            {
                "prompt": prompt,
                "ms": round(elapsed, 1),
                "replied": bool(reply),
                "reply_chars": len(reply or ""),
            }
        )
        print(
            f"  inference {i + 1}/{samples}: {elapsed:.0f} ms " f"replied={bool(reply)}", flush=True
        )
    summary = summarize_latencies(times)
    return {
        "measured": True,
        "model": info,
        "model_load_ms": load_ms,
        "max_tokens": 32,
        "temperature": 0.0,
        "summary": summary,
        "samples": replies,
    }


def measure_tts(samples: int) -> dict:
    """Real Piper synthesis: total time + time to first audio chunk."""
    from peter.piper_tts import PiperSpeaker

    speaker = PiperSpeaker(lang="hi")
    if not speaker.available():
        return {
            "measured": False,
            "reason": "Piper package or hi_IN voice model unavailable",
            "voice_path": speaker.voice_path,
        }
    voice = speaker.voice_path
    total_times: list[float] = []
    first_chunk_times: list[float] = []
    rows: list[dict] = []
    for i in range(samples):
        text = HINDI_SENTENCES[i % len(HINDI_SENTENCES)]
        started = time.monotonic()
        wav_bytes = speaker.synthesize_wav(text)
        total_ms = (time.monotonic() - started) * 1000.0
        # Time to first chunk: drive the underlying Piper voice
        # generator directly and stop at the first yielded chunk.
        first_ms = None
        try:
            # piper-tts 1.9.0 renamed the package piper -> piper_tts;
            # fall back to the legacy name for 1.8.x installs.
            try:
                from piper_tts import SynthesisConfig
            except ImportError:
                from piper import SynthesisConfig

            gen_started = time.monotonic()
            for _chunk in speaker._voice.synthesize(  # noqa: SLF001 - harness only: first-chunk timing needs the raw generator
                text, syn_config=SynthesisConfig(length_scale=1.0)
            ):
                first_ms = (time.monotonic() - gen_started) * 1000.0
                break
        except (RuntimeError, ValueError, AttributeError, TypeError):
            first_ms = None
        total_times.append(total_ms)
        if first_ms is not None:
            first_chunk_times.append(first_ms)
        rows.append(
            {
                "text": text,
                "total_ms": round(total_ms, 1),
                "first_chunk_ms": (round(first_ms, 1) if first_ms is not None else None),
                "wav_bytes": len(wav_bytes) if wav_bytes else 0,
            }
        )
        print(
            f"  tts {i + 1}/{samples}: total {total_ms:.0f} ms, "
            f"first chunk {first_ms if first_ms is None else round(first_ms, 1)} ms",
            flush=True,
        )
    return {
        "measured": True,
        "voice": _file_info(voice),
        "sample_rate_hz": speaker.sample_rate,
        "total_summary": summarize_latencies(total_times),
        "first_chunk_summary": summarize_latencies(first_chunk_times),
        "samples": rows,
    }


def _resample_pcm_16k(pcm: bytes, src_rate: int) -> bytes:
    """Resample 16-bit mono PCM to 16 kHz (linear interpolation).

    The Piper voice records at 22,050 Hz but the Vosk model was
    trained at 16 kHz: feeding 22,050 Hz audio to a 16 kHz
    recogniser plays it ~38% slow, which both garbles the
    transcription and inflates decode time. Resampling is stdlib
    only (no scipy in the test venv); ~40k samples per fixture is
    trivially fast. Returns the original bytes when already 16 kHz.
    """
    import array

    if src_rate == 16000:
        return pcm
    samples = array.array("h")
    samples.frombytes(pcm)
    if len(samples) < 2:
        return pcm
    ratio = src_rate / 16000
    out = array.array("h")
    pos = 0.0
    while pos < len(samples) - 1:
        idx = int(pos)
        frac = pos - idx
        value = samples[idx] * (1.0 - frac) + samples[idx + 1] * frac
        out.append(int(max(-32768, min(32767, round(value)))))
        pos += ratio
    return out.tobytes()


def _synthesise_fixtures(speaker) -> list[dict]:
    """One 16 kHz WAV per Hindi sentence, for the STT decode measurement.

    Fixtures are resampled to 16 kHz (see :func:`_resample_pcm_16k`):
    the Vosk model expects 16 kHz audio and the Piper voice records
    at 22,050 Hz.
    """
    fixtures = []
    for text in HINDI_SENTENCES:
        wav_bytes = speaker.synthesize_wav(text)
        if not wav_bytes:
            continue
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            pcm = wav.readframes(frames)
        pcm16k = _resample_pcm_16k(pcm, rate)
        fixtures.append(
            {
                "text": text,
                "pcm": pcm16k,
                "duration_ms": round(len(pcm16k) / 2 / 16000 * 1000.0, 1),
                "sample_rate_hz": 16000,
                "source_rate_hz": rate,
            }
        )
    return fixtures


def measure_stt(samples: int, fixtures: list[dict] | None) -> dict:
    """Real Vosk decode latency on synthesised Hindi speech."""
    from peter.offline import OfflineRecognizer, find_model

    model_dir = find_model()
    if model_dir is None:
        return {"measured": False, "reason": "no Vosk model directory found"}
    recognizer = OfflineRecognizer(model_dir=model_dir)
    if not recognizer.available():
        return {"measured": False, "reason": f"Vosk recognizer unavailable: {recognizer.error}"}
    if not fixtures:
        return {
            "measured": False,
            "reason": "no STT audio fixtures: Piper synthesis failed, "
            "so there is no audio to decode",
        }
    times: list[float] = []
    rows: list[dict] = []
    for i in range(samples):
        fixture = fixtures[i % len(fixtures)]
        started = time.monotonic()
        text = recognizer.recognize_bytes(fixture["pcm"])
        elapsed = (time.monotonic() - started) * 1000.0
        times.append(elapsed)
        rows.append(
            {
                "fixture": fixture["text"],
                "audio_ms": fixture["duration_ms"],
                "decode_ms": round(elapsed, 1),
                "rtf": round(elapsed / fixture["duration_ms"], 3)
                if fixture["duration_ms"]
                else None,
                "recognized": text,
            }
        )
        print(
            f"  stt {i + 1}/{samples}: {elapsed:.0f} ms "
            f"(audio {fixture['duration_ms']:.0f} ms) -> {text!r}",
            flush=True,
        )
    return {
        "measured": True,
        "model_dir": model_dir,
        "audio": "Piper-synthesised Hindi speech (no microphone in VM)",
        "summary": summarize_latencies(times),
        "samples": rows,
    }


def measure_total_local(rounds: int) -> dict:
    """End-to-end text-mode local-skill latency (no LLM)."""
    from evals.benchmarks.run_benchmark import make_assistant

    assistant, temp_dirs = make_assistant(no_llm=True)
    try:
        rows: list[dict] = []
        for round_no in range(rounds):
            for row in run_benchmark(assistant, BENCHMARK_COMMANDS):
                rows.append(row)
            print(f"  total_local round {round_no + 1}/{rounds} done", flush=True)
    finally:
        for tmp in temp_dirs:
            shutil.rmtree(tmp, ignore_errors=True)
    times = [row["total_ms"] for row in rows]
    return {
        "measured": True,
        "commands": BENCHMARK_COMMANDS,
        "rounds": rounds,
        "summary": summarize_latencies(times),
        "over_budget": sum(1 for row in rows if row["over_budget"]),
        "samples": rows,
    }


def measure_total_llm() -> dict:
    """End-to-end text-mode LLM-path latency (prompts that hit the LLM).

    Two corrections to the naive version (learned from the first run,
    1 Dec 2026): (1) a warm-up LLM call runs first and is reported
    separately, not counted — the first call in a fresh Assistant
    pays one-off loads (GGUF load, embedding-model load) that are
    not per-turn latency; (2) only prompts that actually reach the
    LLM (``_last_llm_ms > 0``) are counted — several plausible
    prompts are answered by local skills instead ("tell me a joke",
    "give me one tip for better sleep"), and counting those as
    LLM-path totals would fake a ~10 ms median. Prompts that do not
    reach the LLM are listed as ``not_llm_path``, never counted.
    """
    from evals.benchmarks.run_benchmark import make_assistant

    assistant, temp_dirs = make_assistant(no_llm=False)
    try:
        times: list[float] = []
        rows: list[dict] = []
        not_llm: list[str] = []
        warm_up_ms: float | None = None
        for i, prompt in enumerate(LLM_TOTAL_PROMPTS):
            said: list[str] = []
            original_say = assistant.say
            assistant.say = said.append  # type: ignore[method-assign]
            started = time.monotonic()
            try:
                assistant.handle(prompt)
            except Exception as exc:  # noqa: BLE001 - a prompt must never crash the harness
                said.append(f"<error: {type(exc).__name__}>")
            finally:
                assistant.say = original_say  # type: ignore[method-assign]
            elapsed = (time.monotonic() - started) * 1000.0
            llm_ms = round(getattr(assistant, "_last_llm_ms", 0.0), 1)
            row = {
                "prompt": prompt,
                "total_ms": round(elapsed, 1),
                "route_ms": round(getattr(assistant, "_last_route_ms", 0.0), 1),
                "llm_ms": llm_ms,
                "replied": bool(said),
            }
            if warm_up_ms is None:
                # First call overall: warm-up, counted nowhere.
                warm_up_ms = round(elapsed, 1)
                row["warm_up"] = True
                print(f"  total_llm warm-up: {elapsed:.0f} ms (not counted)", flush=True)
            elif llm_ms <= 0:
                not_llm.append(prompt)
                row["llm_path"] = False
                print(
                    f"  total_llm {prompt!r}: {elapsed:.0f} ms " f"(local skill, not counted)",
                    flush=True,
                )
            else:
                times.append(elapsed)
                row["llm_path"] = True
                print(
                    f"  total_llm {len(times)}/{len(LLM_TOTAL_PROMPTS)}: "
                    f"{elapsed:.0f} ms (llm {llm_ms:.0f} ms)",
                    flush=True,
                )
            rows.append(row)
    finally:
        for tmp in temp_dirs:
            shutil.rmtree(tmp, ignore_errors=True)
    return {
        "measured": True,
        "warm_up_ms": warm_up_ms,
        "not_llm_path": not_llm,
        "summary": summarize_latencies(times),
        "samples": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PETER 5.0 Phase 1 latency measurement (item 1.9)")
    parser.add_argument(
        "--samples", type=int, default=20, help="samples per component (default 20)"
    )
    parser.add_argument(
        "--llm-rounds", type=int, default=5, help="rounds of the local-skill total (default 5)"
    )
    parser.add_argument("--skip-llm", action="store_true", help="skip inference + LLM-path total")
    parser.add_argument("--skip-stt", action="store_true")
    parser.add_argument("--skip-tts", action="store_true")
    parser.add_argument(
        "--out", default=None, help="report JSON path (default evals/latency/reports/)"
    )
    args = parser.parse_args(argv)

    started = datetime.datetime.now(datetime.timezone.utc)
    report: dict = {
        "harness": "evals/latency/measure_latency.py",
        "date": started.strftime("%Y-%m-%d"),
        "generated_at": started.isoformat(),
        "hardware": hardware_context(),
        "targets_ms": dict(VOICE_TARGETS_MS),
        "targets_note": (
            "Brief targets (first audio <1 s, P95 total <2 s) are "
            "reporting references, not pass/fail gates — see "
            "docs/performance-latency.md. Voice first-audio/P95 on a "
            "real device is NOT measured here (needs a real device) "
            "and stays BLOCKED."
        ),
        "components": {},
    }

    if not args.skip_tts:
        print("TTS (Piper hi_IN-pratham-medium)...", flush=True)
        report["components"]["tts"] = measure_tts(args.samples)
    else:
        report["components"]["tts"] = {"measured": False, "reason": "skipped by --skip-tts"}

    fixtures = None
    if not args.skip_stt:
        print("STT fixtures (Piper synthesis for decode input)...", flush=True)
        from peter.piper_tts import PiperSpeaker

        speaker = PiperSpeaker(lang="hi")
        fixtures = _synthesise_fixtures(speaker) if speaker.available() else None
        print("STT (Vosk vosk-model-small-hi-0.22)...", flush=True)
        report["components"]["stt"] = measure_stt(args.samples, fixtures)
    else:
        report["components"]["stt"] = {"measured": False, "reason": "skipped by --skip-stt"}

    if not args.skip_llm:
        print("Inference (Qwen2.5-1.5B Q4_K_M, max_tokens=32)...", flush=True)
        report["components"]["inference"] = measure_inference(args.samples)
        print("Total, LLM path (Assistant.handle, LLM prompts)...", flush=True)
        report["components"]["total_llm"] = measure_total_llm()
    else:
        report["components"]["inference"] = {"measured": False, "reason": "skipped by --skip-llm"}
        report["components"]["total_llm"] = {"measured": False, "reason": "skipped by --skip-llm"}

    print("Total, local path (Assistant.handle, no LLM)...", flush=True)
    report["components"]["total_local"] = measure_total_local(args.llm_rounds)

    out_path = args.out
    if out_path is None:
        reports_dir = os.path.join(ROOT, "evals", "latency", "reports")
        os.makedirs(reports_dir, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")
        out_path = os.path.join(reports_dir, f"latency-{stamp}.json")
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(f"\nReport: {out_path}")
    for name, comp in report["components"].items():
        if not comp.get("measured"):
            print(f"  {name}: NOT MEASURED — {comp.get('reason')}")
            continue
        summary = comp.get("summary") or comp.get("total_summary")
        print(
            f"  {name}: n={summary['n']} median={summary['median_ms']} ms "
            f"p95={summary['p95_ms']} ms max={summary['max_ms']} ms"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
