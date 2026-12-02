"""Device health monitoring: battery / storage / memory / platform status.

Readings come only from local platform APIs that actually exist on
the machine running the code. Anything that cannot be read is
``None`` with a ``reason`` string -- readings are never invented,
estimated, or filled in with plausible-looking defaults. A report
therefore has three honest outcomes per field: a real value, or
``unavailable`` with a reason.

Sources (all standard library):

- **Battery** -- Windows: ``GetSystemPowerStatus`` via :mod:`ctypes`.
  Linux: ``/sys/class/power_supply/BAT*/capacity`` + ``status``.
  Termux/Android: the ``termux-battery`` command, when installed.
  macOS: no stdlib-accessible API, so ``unavailable``.
- **Storage** -- :func:`shutil.disk_usage` (every platform).
- **Memory** -- Linux: ``/proc/meminfo``. Windows:
  ``GlobalMemoryStatusEx`` via :mod:`ctypes`. Elsewhere: unavailable.
- **Platform** -- :mod:`platform` (always available).

The report is a plain dataclass so the phone can send its own report
over the paired channel and the laptop can display it; serialisation
is :meth:`DeviceHealthReport.to_dict`.
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone


@dataclass
class BatteryInfo:
    """Battery state. ``percent`` is 0-100; ``charging`` may be None."""

    percent: int | None
    charging: bool | None
    available: bool
    reason: str = ""


@dataclass
class StorageInfo:
    """Disk usage for one path. Always available (shutil)."""

    path: str
    total_bytes: int
    used_bytes: int
    free_bytes: int
    available: bool = True
    reason: str = ""


@dataclass
class MemoryInfo:
    """RAM. ``None`` fields mean the platform gave no reading."""

    total_bytes: int | None
    available_bytes: int | None
    available: bool
    reason: str = ""


@dataclass
class DeviceHealthReport:
    """A health snapshot for one device. Never contains invented data."""

    device_name: str
    platform: str
    os_version: str
    collected_at: str
    battery: BatteryInfo
    storage: StorageInfo
    memory: MemoryInfo
    unavailable_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "DeviceHealthReport":
        return cls(
            device_name=str(data.get("device_name") or ""),
            platform=str(data.get("platform") or ""),
            os_version=str(data.get("os_version") or ""),
            collected_at=str(data.get("collected_at") or ""),
            battery=BatteryInfo(**data["battery"]),
            storage=StorageInfo(**data["storage"]),
            memory=MemoryInfo(**data["memory"]),
            unavailable_reasons=list(data.get("unavailable_reasons") or []),
        )

    @property
    def status(self) -> str:
        """``ok`` (everything read), ``partial`` or ``unavailable``."""
        if not self.unavailable_reasons:
            return "ok"
        if self.storage.available:
            return "partial"
        return "unavailable"


# --- battery -----------------------------------------------------------------

def _read_battery_windows() -> BatteryInfo:
    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

        class _PowerStatus(ctypes.Structure):
            _fields_ = [
                ("ACLineStatus", ctypes.c_byte),
                ("BatteryFlag", ctypes.c_byte),
                ("BatteryLifePercent", ctypes.c_byte),
                ("SystemStatusFlag", ctypes.c_byte),
                ("BatteryLifeTime", ctypes.c_ulong),
                ("BatteryFullLifeTime", ctypes.c_ulong),
            ]

        status = _PowerStatus()
        if not kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return BatteryInfo(None, None, False, "GetSystemPowerStatus failed")
        percent = int(status.BatteryLifePercent)
        if percent == 255:  # 255 = unknown per Win32 docs
            return BatteryInfo(None, None, False, "battery percent unknown (255)")
        charging = bool(status.ACLineStatus == 1)
        return BatteryInfo(percent, charging, True)
    except (OSError, AttributeError) as exc:
        return BatteryInfo(None, None, False, f"Windows battery API unavailable: {exc}")


def _read_battery_linux() -> BatteryInfo:
    base = "/sys/class/power_supply"
    try:
        entries = os.listdir(base)
    except OSError:
        return BatteryInfo(None, None, False, "no /sys/class/power_supply")
    for name in sorted(entries):
        if not name.startswith("BAT"):
            continue
        try:
            with open(os.path.join(base, name, "capacity"), encoding="utf-8") as f:
                percent = int(f.read().strip())
            charging = None
            try:
                with open(os.path.join(base, name, "status"), encoding="utf-8") as f:
                    charging = f.read().strip().lower() == "charging"
            except OSError:
                pass
            return BatteryInfo(percent, charging, True)
        except (OSError, ValueError):
            continue
    return BatteryInfo(None, None, False, "no battery found under /sys/class/power_supply")


def _read_battery_termux() -> BatteryInfo | None:
    """Termux:API's ``termux-battery``. Returns None when not installed."""
    if shutil.which("termux-battery") is None:
        return None
    try:
        result = subprocess.run(
            ["termux-battery"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return BatteryInfo(None, None, False, "termux-battery failed to run")
    try:
        data = json.loads(result.stdout)
        return BatteryInfo(
            percent=int(data["percentage"]),
            charging=bool(data.get("status") == "CHARGING"),
            available=True,
        )
    except (ValueError, KeyError, TypeError):
        return BatteryInfo(None, None, False, "termux-battery output unparsable")


def read_battery() -> BatteryInfo:
    """Best-effort battery reading for the current platform."""
    system = platform.system()
    if system == "Windows":
        return _read_battery_windows()
    if system == "Linux":
        termux = _read_battery_termux()
        if termux is not None:
            return termux
        return _read_battery_linux()
    return BatteryInfo(None, None, False, f"no battery API for {system} (stdlib-only)")


# --- memory ------------------------------------------------------------------

def _read_memory_linux() -> MemoryInfo:
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            values = {}
            for line in f:
                key, _, rest = line.partition(":")
                values[key.strip()] = int(rest.strip().split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        return MemoryInfo(None, None, False, "/proc/meminfo unreadable")
    total = values.get("MemTotal")
    available = values.get("MemAvailable")
    if total is None:
        return MemoryInfo(None, None, False, "MemTotal missing from /proc/meminfo")
    return MemoryInfo(total, available, True)


def _read_memory_windows() -> MemoryInfo:
    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

        class _MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = _MemoryStatus()
        status.dwLength = ctypes.sizeof(status)
        if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return MemoryInfo(None, None, False, "GlobalMemoryStatusEx failed")
        return MemoryInfo(
            int(status.ullTotalPhys), int(status.ullAvailPhys), True
        )
    except (OSError, AttributeError) as exc:
        return MemoryInfo(None, None, False, f"Windows memory API unavailable: {exc}")


def read_memory() -> MemoryInfo:
    """Best-effort RAM reading for the current platform."""
    system = platform.system()
    if system == "Linux":
        return _read_memory_linux()
    if system == "Windows":
        return _read_memory_windows()
    return MemoryInfo(None, None, False, f"no memory API for {system} (stdlib-only)")


# --- storage + report ----------------------------------------------------------

def read_storage(path: str | None = None) -> StorageInfo:
    """Disk usage for ``path`` (default: the current directory's drive)."""
    target = path or os.getcwd()
    try:
        usage = shutil.disk_usage(target)
    except OSError as exc:
        return StorageInfo(target, 0, 0, 0, False, f"disk usage failed: {exc}")
    return StorageInfo(target, usage.total, usage.used, usage.free, True)


def collect_health(device_name: str, path: str | None = None) -> DeviceHealthReport:
    """Collect a health report for this device. Never invents a reading."""
    battery = read_battery()
    storage = read_storage(path)
    memory = read_memory()
    reasons = []
    if not battery.available:
        reasons.append(f"battery: {battery.reason}")
    if not storage.available:
        reasons.append(f"storage: {storage.reason}")
    if not memory.available:
        reasons.append(f"memory: {memory.reason}")
    return DeviceHealthReport(
        device_name=device_name,
        platform=platform.system(),
        os_version=platform.version(),
        collected_at=datetime.now(timezone.utc).isoformat(),
        battery=battery,
        storage=storage,
        memory=memory,
        unavailable_reasons=reasons,
    )


# ---------------------------------------------------------------------------
# Continuous health monitoring (PETER 4.1, item 181)
#
# collect_health() is one shot. HealthMonitor samples it on an
# interval, keeps a BOUNDED history (in memory + optionally a JSON
# store file, mode 0600), and flags threshold breaches. Alerts go to
# an ``on_alert`` callback and the ``alerts`` list (and the log) —
# never a fake notification: there is no notification channel here.
# CPU is sampled with psutil when installed (interval=None, so the
# first call may read 0.0 — reported as-is, never smoothed over).
# ---------------------------------------------------------------------------

DEFAULT_THRESHOLDS = {
    # Alert when the battery falls to/below this percent (not charging).
    "battery_percent_min": 20,
    # Alert when free disk falls below this many bytes (default 1 GB).
    "storage_free_min_bytes": 1 * 1024 ** 3,
    # Alert when available RAM falls below this many bytes (default 512 MB).
    "memory_available_min_bytes": 512 * 1024 ** 2,
}


class HealthMonitor:
    """Sample device health repeatedly; keep history; flag breaches."""

    def __init__(self, device_name: str = "laptop", *,
                 interval_s: float = 60.0, max_samples: int = 120,
                 thresholds: dict | None = None,
                 store_path: str | None = None,
                 on_alert=None, collector=None, path: str | None = None):
        self.device_name = device_name
        self.interval_s = interval_s
        self.max_samples = max_samples
        self.thresholds = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
        self.store_path = store_path
        self.on_alert = on_alert
        # collector: () -> DeviceHealthReport, injectable for tests.
        self.collector = collector or (lambda: collect_health(device_name, path))
        self._history: list[dict] = []
        self.alerts: list[dict] = []
        if store_path:
            self._load_store()

    # -- persistence ------------------------------------------------------
    def _load_store(self) -> None:
        if self.store_path is None:
            return
        try:
            with open(self.store_path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                self._history = data[-self.max_samples:]
        except (OSError, ValueError):
            self._history = []

    def _save_store(self) -> None:
        if not self.store_path:
            return
        try:
            tmp = self.store_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._history, f)
            os.replace(tmp, self.store_path)
            try:
                os.chmod(self.store_path, 0o600)
            except OSError:
                pass
        except OSError:
            pass  # history still lives in memory; a failed write is not fatal

    # -- sampling ---------------------------------------------------------
    def _cpu_percent(self):
        try:
            import psutil

            return float(psutil.cpu_percent(interval=None))
        except (ImportError, Exception):  # noqa: BLE001 - no psutil = no CPU reading
            return None

    def _check_thresholds(self, report: DeviceHealthReport) -> list[dict]:
        found = []
        batt = report.battery
        if (batt.available and batt.percent is not None
                and not batt.charging
                and batt.percent <= self.thresholds["battery_percent_min"]):
            found.append({"metric": "battery_percent", "value": batt.percent,
                          "threshold": self.thresholds["battery_percent_min"],
                          "message": f"battery low: {batt.percent}% (not charging)"})
        store = report.storage
        if (store.available
                and store.free_bytes < self.thresholds["storage_free_min_bytes"]):
            found.append({"metric": "storage_free_bytes", "value": store.free_bytes,
                          "threshold": self.thresholds["storage_free_min_bytes"],
                          "message": f"disk free {store.free_bytes} bytes is below threshold"})
        mem = report.memory
        if (mem.available and mem.available_bytes is not None
                and mem.available_bytes < self.thresholds["memory_available_min_bytes"]):
            found.append({"metric": "memory_available_bytes", "value": mem.available_bytes,
                          "threshold": self.thresholds["memory_available_min_bytes"],
                          "message": f"available RAM {mem.available_bytes} bytes is below threshold"})
        return found

    def sample(self) -> dict:
        """Take one sample: collect, record, check thresholds, alert."""
        report = self.collector()
        entry = {"collected_at": report.collected_at,
                 "cpu_percent": self._cpu_percent(),
                 "report": report.to_dict()}
        self._history.append(entry)
        self._history = self._history[-self.max_samples:]
        self._save_store()
        for alert in self._check_thresholds(report):
            alert = {"collected_at": report.collected_at, **alert}
            self.alerts.append(alert)
            if self.on_alert is not None:
                self.on_alert(alert)
        entry["alerts"] = [a["metric"] for a in self._check_thresholds(report)]
        return entry

    def history(self, limit: int | None = None) -> list[dict]:
        """Recorded samples, oldest first (bounded to max_samples)."""
        if limit is None:
            return list(self._history)
        return list(self._history[-limit:])

    def latest(self) -> dict | None:
        return self._history[-1] if self._history else None

    def breaches(self) -> list[dict]:
        """All threshold alerts raised so far."""
        return list(self.alerts)
