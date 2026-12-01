"""PETER 4.1 P4 tests: microphone failure recovery (item 107).

All failures are simulated through injected fake mic sources — no
real microphone is involved anywhere (there is none in this VM),
and no test claims otherwise.
"""

from __future__ import annotations

from peter.speech import (
    Listener,
    MicFailureReport,
    MicRecoveryConfig,
    MicSource,
    ResilientMic,
    mic_failure_prompt,
    open_mic_with_recovery,
)


# ------------------------------------------------------------------ fakes

class _FakeStream:
    """A mic stream returning canned frames, then optionally failing."""

    def __init__(self, frames=None, fail_after=None):
        self._frames = list(frames or [])
        self._fail_after = fail_after
        self.reads = 0
        self.closed = False

    def read(self, n_frames):
        if self._fail_after is not None and self.reads >= self._fail_after:
            raise RuntimeError("device disappeared")
        self.reads += 1
        if self._frames:
            return self._frames.pop(0)
        return b"\x00\x00" * n_frames

    def close(self):
        self.closed = True


class _FakeMicSource(MicSource):
    """Scripted mic source: per-device open outcomes, in order."""

    def __init__(self, devices, open_plan):
        self.devices = devices
        self.open_plan = {k: list(v) for k, v in open_plan.items()}
        self.open_calls: list = []
        self.streams: dict = {}

    def list_input_devices(self):
        return list(self.devices)

    def open_input(self, device_index):
        self.open_calls.append(device_index)
        plan = self.open_plan.get(device_index, ["ok"])
        outcome = plan.pop(0) if plan else "ok"
        if isinstance(outcome, Exception):
            raise outcome
        fail_after = outcome if isinstance(outcome, int) else None
        stream = _FakeStream(
            frames=[b"\x00\x01" * 320] * 500, fail_after=fail_after)
        self.streams[device_index] = stream
        return stream


def _devices(*names):
    return [{"index": i, "name": name} for i, name in enumerate(names)]


def _config(**kwargs):
    kwargs.setdefault("backoff_base_s", 0.5)
    return MicRecoveryConfig(**kwargs)


# ------------------------------------------------------- open with recovery

def test_open_retries_with_backoff_then_succeeds() -> None:
    delays: list[float] = []
    prompts: list[str] = []
    source = _FakeMicSource(
        _devices("Mic A"),
        {0: [RuntimeError("busy"), RuntimeError("busy"), "ok"]})
    stream, index, report = open_mic_with_recovery(
        source, _config(), sleep=delays.append,
        prompt_fn=prompts.append)
    assert stream is not None
    assert index == 0
    assert report.recovered is True
    assert report.attempts == 3
    assert delays == [0.5, 1.0]  # exponential backoff: base, 2x base
    assert prompts == []  # no prompt when recovery succeeded
    assert report.prompt is None


def test_open_reselects_next_device_when_first_is_dead() -> None:
    source = _FakeMicSource(
        _devices("Dead Mic", "Good Mic"),
        {0: [RuntimeError("gone")] * 3, 1: ["ok"]})
    stream, index, report = open_mic_with_recovery(
        source, _config(attempts_per_device=3), sleep=lambda _s: None)
    assert stream is not None
    assert index == 1
    assert report.device_name == "Good Mic"
    assert [d["name"] for d in report.devices_tried] == [
        "Dead Mic", "Good Mic"]
    assert report.devices_tried[0]["errors"] == ["gone"] * 3


def test_open_all_devices_fail_prompts_and_falls_back() -> None:
    prompts: list[str] = []
    source = _FakeMicSource(
        _devices("Mic A", "Mic B"),
        {0: [RuntimeError("nope")] * 3, 1: [RuntimeError("nope")] * 3})
    stream, index, report = open_mic_with_recovery(
        source, _config(attempts_per_device=3), sleep=lambda _s: None,
        prompt_fn=prompts.append)
    assert stream is None
    assert index is None
    assert report.recovered is False
    assert report.attempts == 6
    assert len(prompts) == 1
    assert "Microphone problem" in prompts[0]
    assert "Mic A" in prompts[0] and "Mic B" in prompts[0]
    assert "type your command" in prompts[0]
    assert report.prompt == prompts[0]


def test_open_does_not_try_other_devices_when_disabled() -> None:
    source = _FakeMicSource(
        _devices("Mic A", "Mic B"),
        {0: [RuntimeError("nope")] * 3, 1: ["ok"]})
    stream, index, report = open_mic_with_recovery(
        source, _config(attempts_per_device=3, try_all_devices=False),
        sleep=lambda _s: None, prompt_fn=lambda _p: None)
    assert stream is None
    assert [d["name"] for d in report.devices_tried] == ["Mic A"]


def test_failure_prompt_names_devices_and_text_fallback() -> None:
    report = MicFailureReport()
    report.attempts = 4
    report.devices_tried = [{"index": 0, "name": "USB Mic", "errors": ["x"]}]
    prompt = mic_failure_prompt(report)
    assert "USB Mic" in prompt
    assert "4 attempts" in prompt
    assert "type your command" in prompt


# ------------------------------------------------------------ resilient mic

def test_resilient_mic_recovers_mid_listen_on_next_device() -> None:
    prompts: list[str] = []
    source = _FakeMicSource(
        _devices("Mic A", "Mic B"),
        {0: [2], 1: ["ok"]})  # device 0 dies after 2 reads
    mic = ResilientMic(source=source, config=_config(),
                       sleep=lambda _s: None, prompt_fn=prompts.append)
    assert mic.open() is True
    assert mic.device_index == 0
    assert mic.read(320) is not None
    assert mic.read(320) is not None
    recovered = mic.read(320)  # 3rd read: device 0 dies, reselect to 1
    assert recovered is not None
    assert mic.device_index == 1
    assert mic.report.mid_listen_failures == 1
    assert mic.report.recovered is True
    assert prompts == []  # recovered: no prompt needed


def test_resilient_mic_gives_up_when_every_device_dies() -> None:
    prompts: list[str] = []
    source = _FakeMicSource(_devices("Only Mic"), {0: [1]})
    mic = ResilientMic(source=source, config=_config(),
                       sleep=lambda _s: None, prompt_fn=prompts.append)
    assert mic.open() is True
    assert mic.read(320) is not None
    assert mic.read(320) is None  # device died, nothing left to try
    assert mic.report.mid_listen_failures == 1
    assert len(prompts) == 1
    assert "Microphone problem" in prompts[0]


# ------------------------------------------------------------------ listener

class _DummyConfig:
    language = "hi"
    recognition_language = "hi"
    vad_enabled = True


def test_listener_returns_empty_and_prompts_when_no_mic() -> None:
    prompts: list[str] = []
    listener = Listener(_DummyConfig())
    source = _FakeMicSource(
        _devices("Mic A"), {0: [RuntimeError("gone")] * 3})
    text = listener.listen_with_recovery(
        mic_source=source, prompt_fn=prompts.append,
        config=_config(attempts_per_device=3))
    assert text == ""
    assert len(prompts) == 1
    assert listener.last_recovery_report is not None
    assert listener.last_recovery_report["recovered"] is False
    assert listener.last_recovery_report["attempts"] == 3


def test_listener_recovers_and_recognises(monkeypatch) -> None:
    import peter.vad as vad

    listener = Listener(_DummyConfig())
    source = _FakeMicSource(_devices("Mic A"), {0: ["ok"]})
    frame = b"\x00\x01" * 320
    monkeypatch.setattr(
        vad, "record_until_silence",
        lambda read_frame, detector, segmenter, max_frames=10000: (
            [frame] * 10, "silence"))
    text = listener.listen_with_recovery(
        mic_source=source, recognize_fn=lambda pcm: "Hello World")
    assert text == "hello world"
    assert listener.last_recovery_report["recovered"] is True


def test_listener_mid_listen_death_returns_empty_and_prompts() -> None:
    prompts: list[str] = []
    listener = Listener(_DummyConfig())
    source = _FakeMicSource(_devices("Only Mic"), {0: [0]})
    text = listener.listen_with_recovery(
        mic_source=source, prompt_fn=prompts.append,
        config=_config())
    assert text == ""
    assert len(prompts) == 1
    assert listener.last_recovery_report["mid_listen_failures"] == 1


def test_record_pcm_with_recovery_round_trip_and_failure() -> None:
    listener = Listener(_DummyConfig())
    source = _FakeMicSource(_devices("Mic A"), {0: ["ok"]})
    pcm = listener.record_pcm_with_recovery(
        seconds=0.1, mic_source=source)
    assert pcm is not None
    assert len(pcm) == int(0.1 * 16000) * 2
    assert listener.last_recovery_report["recovered"] is True

    dead = _FakeMicSource(
        _devices("Mic A"), {0: [RuntimeError("gone")] * 3})
    assert listener.record_pcm_with_recovery(
        seconds=0.1, mic_source=dead,
        config=_config(attempts_per_device=3),
        prompt_fn=lambda _p: None) is None
    assert listener.last_recovery_report["recovered"] is False
