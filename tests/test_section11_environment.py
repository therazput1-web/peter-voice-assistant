"""Section 11 — environment probe tests.

The probe only looks (``shutil.which``, file existence,
``/proc/cpuinfo``): no installs, no downloads, no daemon starts,
no network. Tests pass fake files/directories wherever the check
takes a path, and assert only structure for the live probe — a
verdict about THIS machine belongs in the setup docs, not in a
test that must also pass on a machine with Docker.
"""

from __future__ import annotations

import os

import pytest

from peter.external_benchmarks.environment import (
    benchmark_readiness,
    check_android_emulator,
    check_android_sdk,
    check_kvm,
    probe_all,
)


def test_check_kvm_with_fake_cpuinfo(tmp_path) -> None:
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text("processor\t: 0\nflags\t: fpu vmx hypervisor\n", encoding="utf-8")
    kvm_node = tmp_path / "kvm"
    kvm_node.write_text("", encoding="utf-8")
    result = check_kvm(str(cpuinfo), str(kvm_node))
    assert result.available is True
    assert "1" in result.evidence


def test_check_kvm_without_flags(tmp_path) -> None:
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text("processor\t: 0\nflags\t: fpu hypervisor\n", encoding="utf-8")
    result = check_kvm(str(cpuinfo), str(tmp_path / "no-kvm"))
    assert result.available is False
    assert "0" in result.evidence


def test_check_kvm_unreadable_cpuinfo() -> None:
    result = check_kvm("/nonexistent/cpuinfo", "/nonexistent/kvm")
    assert result.available is False
    assert "could not read" in result.detail


def test_check_android_sdk_with_fake_sdk(tmp_path) -> None:
    sdk = tmp_path / "sdk"
    (sdk / "platform-tools").mkdir(parents=True)
    (sdk / "platform-tools" / "adb").write_text("", encoding="utf-8")
    (sdk / "build-tools").mkdir()
    result = check_android_sdk(str(sdk))
    assert result.available is True
    assert "platform-tools/adb" in result.detail


def test_check_android_sdk_empty_dir(tmp_path) -> None:
    result = check_android_sdk(str(tmp_path))
    assert result.available is False


def test_check_android_emulator_all_pieces(tmp_path, monkeypatch) -> None:
    sdk = tmp_path / "sdk"
    (sdk / "emulator").mkdir(parents=True)
    (sdk / "emulator" / "emulator").write_text("", encoding="utf-8")
    (sdk / "system-images" / "android-33" / "default" / "x86_64").mkdir(parents=True)
    home = tmp_path / "home"
    (home / ".android" / "avd" / "AndroidWorldAvd.avd").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    result = check_android_emulator(str(sdk))
    assert result.available is True
    assert "AndroidWorldAvd" in result.detail


def test_check_android_emulator_missing_pieces(tmp_path) -> None:
    sdk = tmp_path / "sdk"
    (sdk / "platform-tools").mkdir(parents=True)
    (sdk / "platform-tools" / "adb").write_text("", encoding="utf-8")
    result = check_android_emulator(str(sdk))
    assert result.available is False
    assert "absent" in result.detail
    assert "none" in result.detail  # no AVDs


def test_probe_all_structure() -> None:
    results = probe_all()
    assert set(results) == {
        "docker", "kvm", "hypervisor", "display", "android_sdk",
        "android_emulator", "adb_devices", "playwright", "pyautogui",
        "resources",
    }
    for name, result in results.items():
        assert result.name == name
        assert isinstance(result.available, bool)
        assert result.detail
        assert result.evidence


def test_benchmark_readiness_blocked_when_everything_missing() -> None:
    from peter.external_benchmarks.environment import CheckResult

    def missing(name: str) -> CheckResult:
        return CheckResult(name=name, available=False, detail="x", evidence="x")

    results = {name: missing(name) for name in (
        "docker", "kvm", "hypervisor", "display", "android_sdk",
        "android_emulator", "adb_devices", "playwright", "pyautogui",
        "resources",
    )}
    readiness = benchmark_readiness(results)
    assert readiness["webarena"]["ready"] is False
    assert readiness["osworld"]["ready"] is False
    assert readiness["androidworld"]["ready"] is False
    assert "docker" in readiness["webarena"]["missing"]
    assert "hypervisor" in readiness["osworld"]["missing"]


def test_benchmark_readiness_osworld_either_path() -> None:
    from peter.external_benchmarks.environment import CheckResult

    def make(name: str, available: bool) -> CheckResult:
        return CheckResult(name=name, available=available, detail="x", evidence="x")

    base = {name: make(name, False) for name in (
        "docker", "kvm", "hypervisor", "android_sdk", "android_emulator",
    )}
    # Hypervisor alone unblocks OSWorld.
    hypervisor = dict(base, hypervisor=make("hypervisor", True))
    assert benchmark_readiness(hypervisor)["osworld"]["ready"] is True
    # Docker + KVM together unblock OSWorld; Docker alone does not.
    docker_only = dict(base, docker=make("docker", True))
    assert benchmark_readiness(docker_only)["osworld"]["ready"] is False
    docker_kvm = dict(docker_only, kvm=make("kvm", True))
    assert benchmark_readiness(docker_kvm)["osworld"]["ready"] is True


@pytest.mark.skipif(
    # NOTE: os.environ.get returns the STRING "true" on GitHub
    # runners (CI=true). pytest evaluates a string skipif condition
    # as Python code, so passing the raw string made it eval "true"
    # and raise NameError (run 47049687634). bool(...) keeps the
    # condition a real boolean.
    bool(os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS")),
    reason="live-probe verdicts are pinned to the dev VM; CI runners "
    "have Docker, so this pin fails there (run 46926867525)",
)
def test_live_probe_matches_this_vm() -> None:
    """The dated verdicts in docs/external-benchmarks/ (2026-12-02).

    This test pins the probe's view of THIS VM, where the work was
    done. It will fail on a machine with Docker/KVM/an emulator —
    that is the point: the docs must be re-checked there, not
    carried over blindly. It is therefore skipped in CI, where the
    runner is a different machine by definition.
    """
    results = probe_all()
    assert results["docker"].available is False
    assert results["kvm"].available is False
    assert results["hypervisor"].available is False
    assert results["android_emulator"].available is False
    readiness = benchmark_readiness(results)
    assert readiness["webarena"]["ready"] is False
    assert readiness["osworld"]["ready"] is False
    assert readiness["androidworld"]["ready"] is False
    # What IS present: adb + SDK pieces, Playwright, ffmpeg-adjacent
    # tooling is not probed here; Playwright is importable in the
    # test venv, which the WebArena doc records as ready.
    assert results["android_sdk"].available is True
    assert results["playwright"].available is True
    assert os.path.exists(os.path.expanduser("~/Android/sdk/platform-tools/adb"))
