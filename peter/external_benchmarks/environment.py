"""Environment probe for PETER 5.0 Section 11 external benchmarks.

Pure, side-effect-free checks: does this machine have the pieces an
external harness needs (Docker, a KVM-capable CPU, an Android
emulator, a display, Playwright, PyAutoGUI)? Nothing here installs,
downloads, starts a daemon, or touches the network — it only looks
at what is already present (``shutil.which``, file existence,
``/proc/cpuinfo``, disk/memory figures) and reports it.

Every check takes its inputs as parameters with the live path as
the default, so tests can pass fake files instead of the real
machine. The dated verdicts for THIS VM live in
``docs/external-benchmarks/`` (checked 2026-12-02); this module is
the reusable probe, not the verdict.
"""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass


@dataclass(frozen=True)
class CheckResult:
    """One probe outcome: what was looked for and what was found."""

    name: str
    available: bool
    detail: str
    evidence: str


def check_docker() -> CheckResult:
    """Is a container runtime on PATH?"""
    for binary in ("docker", "podman"):
        path = shutil.which(binary)
        if path:
            return CheckResult(
                name="docker",
                available=True,
                detail=f"{binary} found on PATH",
                evidence=f"which {binary} -> {path}",
            )
    return CheckResult(
        name="docker",
        available=False,
        detail="no container runtime on PATH (docker, podman)",
        evidence="which docker -> (not found); which podman -> (not found)",
    )


def check_kvm(
    cpuinfo_path: str = "/proc/cpuinfo",
    kvm_device: str = "/dev/kvm",
) -> CheckResult:
    """OSWorld's own KVM test: ``egrep -c '(vmx|svm)' /proc/cpuinfo``.

    Hardware virtualisation flags (``vmx`` on Intel, ``svm`` on AMD)
    plus the ``/dev/kvm`` device node. A nested VM typically has
    neither, which rules out the Docker+KVM and QEMU paths.
    """
    count = 0
    try:
        with open(cpuinfo_path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        count = len(re.findall(r"\b(vmx|svm)\b", text))
    except OSError as exc:
        return CheckResult(
            name="kvm",
            available=False,
            detail=f"could not read {cpuinfo_path}",
            evidence=f"open({cpuinfo_path!r}) raised {exc}",
        )
    kvm_present = os.path.exists(kvm_device)
    available = count > 0 and kvm_present
    return CheckResult(
        name="kvm",
        available=available,
        detail=(
            f"virtualisation flags in {cpuinfo_path}: {count}; "
            f"{kvm_device}: {'present' if kvm_present else 'absent'}"
        ),
        evidence=f"egrep -c '(vmx|svm)' {cpuinfo_path} -> {count}; "
        f"ls {kvm_device} -> {'present' if kvm_present else 'absent'}",
    )


def check_hypervisor() -> CheckResult:
    """Is any desktop-VM hypervisor binary on PATH?"""
    found: list[str] = []
    for binary in ("qemu-system-x86_64", "VBoxManage", "vmrun", "vmware"):
        path = shutil.which(binary)
        if path:
            found.append(f"{binary} ({path})")
    if found:
        return CheckResult(
            name="hypervisor",
            available=True,
            detail="hypervisor binary found: " + "; ".join(found),
            evidence="; ".join(found),
        )
    return CheckResult(
        name="hypervisor",
        available=False,
        detail="no hypervisor binary on PATH "
        "(qemu-system-x86_64, VBoxManage, vmrun, vmware)",
        evidence="which qemu-system-x86_64 VBoxManage vmrun vmware "
        "-> (none found)",
    )


def check_display() -> CheckResult:
    """Is a GUI session advertised (DISPLAY / WAYLAND_DISPLAY)?"""
    display = os.environ.get("DISPLAY", "")
    wayland = os.environ.get("WAYLAND_DISPLAY", "")
    if display or wayland:
        return CheckResult(
            name="display",
            available=True,
            detail=f"DISPLAY={display!r} WAYLAND_DISPLAY={wayland!r}",
            evidence=f"DISPLAY={display!r} WAYLAND_DISPLAY={wayland!r}",
        )
    return CheckResult(
        name="display",
        available=False,
        detail="no DISPLAY or WAYLAND_DISPLAY in the environment",
        evidence="DISPLAY=(unset) WAYLAND_DISPLAY=(unset)",
    )


def _sdk_root(sdk_root: str | None) -> str:
    if sdk_root:
        return sdk_root
    for env_var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(env_var, "")
        if value:
            return value
    return os.path.expanduser("~/Android/sdk")


def check_android_sdk(sdk_root: str | None = None) -> CheckResult:
    """What Android SDK pieces exist (adb, build-tools, platform)?

    Looks only at the filesystem; it never runs ``adb`` (which would
    start the adb daemon) and never downloads anything.
    """
    root = _sdk_root(sdk_root)
    adb = os.path.join(root, "platform-tools", "adb")
    pieces: list[str] = []
    missing: list[str] = []
    for label, path in (
        ("platform-tools/adb", adb),
        ("platform-tools", os.path.join(root, "platform-tools")),
        ("build-tools", os.path.join(root, "build-tools")),
        ("platforms", os.path.join(root, "platforms")),
        ("cmdline-tools", os.path.join(root, "cmdline-tools")),
    ):
        (pieces if os.path.exists(path) else missing).append(label)
    available = os.path.isfile(adb)
    return CheckResult(
        name="android_sdk",
        available=available,
        detail=(
            f"SDK root {root}: present: {', '.join(pieces) or 'none'}; "
            f"missing: {', '.join(missing) or 'none'}"
        ),
        evidence=f"adb at {adb}: {'present' if os.path.isfile(adb) else 'absent'}",
    )


def check_android_emulator(sdk_root: str | None = None) -> CheckResult:
    """Is an Android emulator + system image + AVD actually present?

    AndroidWorld needs all three: the ``emulator`` package, a
    system image (Tiramisu, API 33), and an AVD named
    ``AndroidWorldAvd``. The SDK command-line tools alone are not
    enough — this checks each piece separately so the report names
    exactly what is missing.
    """
    root = _sdk_root(sdk_root)
    emulator_bin = os.path.join(root, "emulator", "emulator")
    images_dir = os.path.join(root, "system-images")
    avd_dir = os.path.expanduser("~/.android/avd")
    has_emulator = os.path.isfile(emulator_bin)
    has_images = False
    if os.path.isdir(images_dir):
        try:
            has_images = bool(os.listdir(images_dir))
        except OSError:
            has_images = False
    avds: list[str] = []
    if os.path.isdir(avd_dir):
        avds = sorted(
            name[:-4] for name in os.listdir(avd_dir)
            if name.endswith(".avd") and os.path.isdir(os.path.join(avd_dir, name))
        )
    available = has_emulator and has_images and bool(avds)
    return CheckResult(
        name="android_emulator",
        available=available,
        detail=(
            f"emulator binary: {'present' if has_emulator else 'absent'}; "
            f"system-images: {'present' if has_images else 'absent'}; "
            f"AVDs: {', '.join(avds) or 'none'}"
        ),
        evidence=(
            f"{emulator_bin}: {'present' if has_emulator else 'absent'}; "
            f"{images_dir}: {'present' if has_images else 'absent'}; "
            f"~/.android/avd: {', '.join(avds) or 'no AVDs'}"
        ),
    )


def check_adb_devices_hint(sdk_root: str | None = None) -> CheckResult:
    """Filesystem-only hint about attached devices: none can be seen.

    A real device list needs ``adb devices``, which starts the adb
    daemon — a side effect this probe refuses. This check only
    records that no device can be confirmed without it; the runner
    doc tells the operator to run ``adb devices`` by hand.
    """
    root = _sdk_root(sdk_root)
    adb = os.path.join(root, "platform-tools", "adb")
    if not os.path.isfile(adb):
        adb = shutil.which("adb") or ""
    return CheckResult(
        name="adb_devices",
        available=False,
        detail="no attached device confirmed (probe does not run "
        "`adb devices`; it starts the adb daemon)",
        evidence=f"adb binary: {adb or '(not found)'}; "
        "device list not queried by this probe",
    )


def _optional_module(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


def check_playwright() -> CheckResult:
    """Is Playwright importable (WebArena browser driver)?"""
    present = _optional_module("playwright")
    return CheckResult(
        name="playwright",
        available=present,
        detail="playwright importable" if present else "playwright not installed",
        evidence=f"importlib.util.find_spec('playwright') -> "
        f"{'found' if present else 'None'}",
    )


def check_pyautogui() -> CheckResult:
    """Is PyAutoGUI importable (OSWorld action-space backend)?"""
    present = _optional_module("pyautogui")
    return CheckResult(
        name="pyautogui",
        available=present,
        detail="pyautogui importable" if present else "pyautogui not installed",
        evidence=f"importlib.util.find_spec('pyautogui') -> "
        f"{'found' if present else 'None'}",
    )


def check_resources() -> CheckResult:
    """CPU / memory / free disk on the home filesystem."""
    try:
        usage = shutil.disk_usage(os.path.expanduser("~"))
        free_gib = usage.free / (1024 ** 3)
    except OSError:
        free_gib = -1.0
    mem_total_mib = -1
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    mem_total_mib = int(line.split()[1]) // 1024
                    break
    except OSError:
        pass
    cpus = os.cpu_count() or 0
    return CheckResult(
        name="resources",
        available=True,
        detail=(
            f"CPUs: {cpus}; RAM total: {mem_total_mib} MiB; "
            f"free disk on $HOME: {free_gib:.1f} GiB"
        ),
        evidence=(
            f"os.cpu_count() -> {cpus}; /proc/meminfo MemTotal -> "
            f"{mem_total_mib} MiB; shutil.disk_usage($HOME).free -> "
            f"{free_gib:.1f} GiB"
        ),
    )


def probe_all(sdk_root: str | None = None) -> dict[str, CheckResult]:
    """Run every probe and return the results keyed by check name."""
    return {
        "docker": check_docker(),
        "kvm": check_kvm(),
        "hypervisor": check_hypervisor(),
        "display": check_display(),
        "android_sdk": check_android_sdk(sdk_root),
        "android_emulator": check_android_emulator(sdk_root),
        "adb_devices": check_adb_devices_hint(sdk_root),
        "playwright": check_playwright(),
        "pyautogui": check_pyautogui(),
        "resources": check_resources(),
    }


def benchmark_readiness(results: dict[str, CheckResult]) -> dict[str, dict]:
    """Per-benchmark readiness from probe results.

    A benchmark is ``ready`` only when every piece its harness
    needs is present. Anything else is ``blocked`` with the exact
    missing pieces named — a blocked verdict is a result, not a
    failure, and it must never be papered over with a fake run.
    """
    # A missing probe result counts as unavailable, never as ready.
    def _available(name: str) -> bool:
        result = results.get(name)
        return bool(result is not None and result.available)

    webarena_missing = [
        name for name in ("docker", "playwright")
        if not _available(name)
    ]
    # OSWorld is runnable with EITHER a hypervisor (VMware /
    # VirtualBox) OR Docker + KVM; Docker without KVM cannot run
    # its VM image. The verdict is ready when either path exists,
    # and the missing list names the paths that do not.
    hypervisor_ok = _available("hypervisor")
    docker_kvm_ok = _available("docker") and _available("kvm")
    osworld_blocked = not (hypervisor_ok or docker_kvm_ok)
    osworld_missing: list[str] = []
    if osworld_blocked:
        if not hypervisor_ok:
            osworld_missing.append("hypervisor")
        if not docker_kvm_ok:
            osworld_missing.append("docker+kvm")
    android_missing = [
        name for name in ("android_sdk", "android_emulator")
        if not _available(name)
    ]
    return {
        "webarena": {
            "ready": not webarena_missing,
            "missing": webarena_missing,
        },
        "osworld": {
            "ready": not osworld_blocked,
            "missing": osworld_missing,
            "note": "needs a hypervisor, or Docker + KVM",
        },
        "androidworld": {
            "ready": not android_missing,
            "missing": android_missing,
        },
    }
