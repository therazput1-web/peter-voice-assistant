"""Demo: barge-in end to end with a file-backed microphone (PETER 4.1, item 98).

A reply is spoken (simulated slow TTS by default — there is no audio
device in this VM, so "playing" means synthesising one chunk at a
time with a realistic per-sentence delay) while a WAV file stands in
for the microphone, paced in real time: silence, then a barge-in
utterance. The :class:`peter.voice.bargein.BargeInController` watches
the file-backed stream through the normal pipeline path, and the
demo proves the interruption was detected and the reply stopped
early.

The "microphone" audio is a WAV file, NOT a live microphone — the
demo says so in its output. The utterance WAV is real synthesised
speech when Piper is available (``--utterance`` rendered with the
Hindi Piper voice, 1 s of leading silence), otherwise a labelled
synthetic tone (``--tone`` forces the tone). Nothing here claims a
live-microphone result.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import wave

sys.path.insert(0, __file__.rsplit("/scripts/", 1)[0])

from peter.voice import bargein as vbarge
from peter.voice.latency import VoiceStageTimer
from peter.voice.pipeline import VoicePipeline
from peter.voice.tts import TTSChunk

DEFAULT_REPLY = (
    "आज का मौसम अच्छा है। हल्की धूप निकली है। "
    "शाम को बारिश हो सकती है। इसलिए छाता साथ रखना।"
)
DEFAULT_UTTERANCE = "रुको, रुको, बस करो"


class SlowFakeSpeaker:
    """Simulated TTS: one chunk per sentence, ``sentence_s`` apart.

    No audio device exists in this VM, so playback is simulated by
    synthesising (fake WAV bytes) one sentence at a time with a
    realistic delay — the timing is what the demo exercises, and the
    interruption cutting the stream short is real.
    """

    def __init__(self, sentence_s: float = 0.9):
        self.sentence_s = sentence_s
        self.last_engine_used = "simulated"
        self.spoken: list[str] = []

    def speak_streaming(self, text: str):
        import re

        from peter.speech import STOP_SPEAKING

        sentences = [
            s.strip() for s in re.split(r"(?<=[।.!?])\s+", (text or "").strip())
            if s.strip()
        ]
        for sentence in sentences:
            # Simulated playback honours the shared stop flag, like
            # a real interruptible player: the sentence in flight
            # is cut short and never counted as spoken when
            # barge-in fires mid-sentence (see _DandaSpeaker in
            # tests/voice/test_p4_bargein.py for the same contract).
            if STOP_SPEAKING.wait(timeout=self.sentence_s):
                return
            self.spoken.append(sentence)
            yield TTSChunk(sentence, b"RIFF" + sentence.encode("utf-8"),
                           "simulated", self.sentence_s * 1000.0)


def make_utterance_wav(path: str, utterance: str,
                       silence_s: float = 0.8) -> dict:
    """Render ``utterance`` to a WAV with leading silence.

    Piper-synthesised speech when Piper is available (real TTS audio,
    ``kind == "piper-speech"``); otherwise a labelled synthetic tone
    (``kind == "synthetic-tone"``).
    """
    try:
        from peter.piper_tts import PiperSpeaker

        piper = PiperSpeaker(lang="hi")
        wav_bytes = piper.synthesize_wav(utterance) if piper.available() else None
    except Exception:
        wav_bytes = None
    if wav_bytes:
        with wave.open(io.BytesIO(wav_bytes), "rb") as src:
            rate = src.getframerate()
            frames = src.readframes(src.getnframes())
        silence = b"\x00\x00" * int(rate * silence_s)
        with wave.open(path, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(silence + frames)
        return {"path": path, "kind": "piper-speech",
                "utterance": utterance, "silence_s": silence_s,
                "sample_rate": rate}
    info = vbarge.write_bargein_demo_wav(path, silence_s=silence_s,
                                         speech_s=1.2)
    info["utterance"] = utterance + " (synthetic tone, not speech)"
    return info


def run_demo(reply: str = DEFAULT_REPLY,
             utterance: str = DEFAULT_UTTERANCE,
             wav_path: str | None = None,
             use_tone: bool = False,
             use_piper_speaker: bool = False,
             silence_s: float = 0.8, sentence_s: float = 0.9,
             tmp_dir: str = "/tmp") -> dict:
    """Run the barge-in demonstration; return the report dict."""
    import os

    if wav_path is not None:
        # A supplied WAV is used exactly as given, never overwritten.
        mic_info = {"path": wav_path, "kind": "provided-wav",
                    "utterance": "(provided wav file)"}
    elif use_tone:
        mic_info = vbarge.write_bargein_demo_wav(
            os.path.join(tmp_dir, "demo_bargein_mic.wav"),
            silence_s=silence_s, speech_s=1.2)
        mic_info["utterance"] = "synthetic tone (not speech)"
        wav_path = mic_info["path"]
    else:
        wav_path = os.path.join(tmp_dir, "demo_bargein_mic.wav")
        mic_info = make_utterance_wav(wav_path, utterance,
                                      silence_s=silence_s)
    mic = vbarge.WavMicAdapter(wav_path)
    controller = vbarge.BargeInController(min_speech_ms=400)
    if use_piper_speaker:
        from peter.voice.tts import StreamingSpeaker

        speaker = StreamingSpeaker(lang="hi")
    else:
        speaker = SlowFakeSpeaker(sentence_s=sentence_s)
    pipeline = VoicePipeline(answer=lambda _q: reply, speaker=speaker,
                             barge_in=controller, lang="hi",
                             cache_first_chunk=False)
    timer = VoiceStageTimer()
    turn = pipeline.handle_voice_text(
        "demo query", timer=timer,
        barge_in_frames=mic.frames(pace=True))
    interruption = controller.last_interruption
    report = {
        "mic_source": mic.source,
        "mic_kind": mic_info["kind"],
        "mic_duration_s": round(mic.duration_s, 2),
        "utterance": mic_info.get("utterance"),
        "reply_sentences_total": len(speaker.spoken) if not use_piper_speaker else None,
        "reply": reply,
        "interrupted": turn.interrupted,
        "interruption": (
            interruption.to_dict() if interruption is not None else None),
        "stages_ms": {k: round(v, 1) for k, v in turn.stages.items()},
        "live_microphone": False,
    }
    # Chunks actually spoken: count from the speaker when simulated.
    if not use_piper_speaker:
        report["chunks_spoken"] = len(speaker.spoken)
        report["sentences_spoken"] = list(speaker.spoken)
    else:
        report["chunks_spoken"] = None
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Barge-in demo with a file-backed microphone.")
    parser.add_argument("--wav", default=None,
                        help="Use this WAV as the mic instead of building one")
    parser.add_argument("--utterance", default=DEFAULT_UTTERANCE)
    parser.add_argument("--reply", default=DEFAULT_REPLY)
    parser.add_argument("--tone", action="store_true",
                        help="Use a synthetic tone instead of Piper speech")
    parser.add_argument("--piper", action="store_true",
                        help="Speak the reply with real Piper TTS")
    parser.add_argument("--silence-s", type=float, default=0.8)
    parser.add_argument("--sentence-s", type=float, default=0.9)
    parser.add_argument("--json", default=None,
                        help="Write the report JSON to this path")
    args = parser.parse_args(argv)

    report = run_demo(reply=args.reply, utterance=args.utterance,
                      wav_path=args.wav, use_tone=args.tone,
                      use_piper_speaker=args.piper,
                      silence_s=args.silence_s, sentence_s=args.sentence_s)
    print("Barge-in demo (file-backed microphone — NOT a live microphone)")
    print(f"  mic: {report['mic_source']} ({report['mic_kind']}, "
          f"{report['mic_duration_s']} s)")
    print(f"  utterance: {report['utterance']}")
    if report["interruption"] is not None:
        inter = report["interruption"]
        print(f"  INTERRUPTED at {inter['at_ms']} ms, "
              f"reply progress {inter['reply_progress']}, "
              f"captured {inter['captured_bytes']} bytes of new audio")
    else:
        print("  NO interruption detected")
    print(f"  chunks spoken: {report['chunks_spoken']} "
          f"(interrupted={report['interrupted']})")
    print(f"  first_audio={report['stages_ms'].get('first_audio_ms')} ms; "
          f"response_start={report['stages_ms'].get('response_start_ms')} ms")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"  report: {args.json}")
    demonstrated = bool(report["interrupted"] and report["interruption"])
    print("BARGE-IN DEMONSTRATED (file-backed mic; NOT a live microphone)"
          if demonstrated else
          "BARGE-IN NOT DEMONSTRATED — the reply was not interrupted")
    return 0 if demonstrated else 1


if __name__ == "__main__":
    raise SystemExit(main())
