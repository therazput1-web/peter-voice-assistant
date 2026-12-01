"""Device health tests (stream H): real readings, honest unavailability.

Run: ``python -m pytest tests/test_pairing_health.py -q``

These tests run on this machine (Linux VM). Storage and memory have
real readings here; battery is typically *unavailable* in a VM, which
is exactly what the "unavailable" path is for: the test asserts the
report is honest either way, never that a battery exists.
"""

import json

from peter.pairing.health import (
    collect_health,
    read_battery,
    read_memory,
    read_storage,
)


def test_storage_always_reports_real_numbers(tmp_path) -> None:
    info = read_storage(str(tmp_path))
    assert info.available is True
    assert info.total_bytes > 0
    assert 0 <= info.used_bytes <= info.total_bytes
    assert 0 <= info.free_bytes <= info.total_bytes
    assert info.used_bytes + info.free_bytes <= info.total_bytes + 1024 * 1024


def test_storage_bad_path_is_unavailable_not_invented() -> None:
    info = read_storage("/definitely/not/a/real/path/xyz")
    assert info.available is False
    assert info.total_bytes == 0
    assert info.reason  # the reason is recorded, not swallowed


def test_memory_reports_real_numbers_on_linux() -> None:
    info = read_memory()
    # This VM is Linux: /proc/meminfo exists, so a reading is expected.
    assert info.available is True
    assert info.total_bytes is not None and info.total_bytes > 0
    assert info.available_bytes is not None
    assert 0 <= info.available_bytes <= info.total_bytes


def test_battery_is_either_real_or_honestly_unavailable() -> None:
    info = read_battery()
    if info.available:
        assert info.percent is not None
        assert 0 <= info.percent <= 100
        assert info.charging in (True, False, None)
    else:
        assert info.percent is None
        assert info.reason  # why it is unavailable is stated


def test_collect_health_report_shape() -> None:
    report = collect_health("Alex-Laptop")
    assert report.device_name == "Alex-Laptop"
    assert report.platform  # e.g. "Linux"
    assert report.os_version
    assert report.collected_at
    assert report.status in ("ok", "partial", "unavailable")
    # status must agree with the reasons list.
    if report.status == "ok":
        assert report.unavailable_reasons == []
    else:
        assert report.unavailable_reasons


def test_report_round_trips_through_json() -> None:
    report = collect_health("Alex-Phone")
    data = json.loads(json.dumps(report.to_dict()))
    from peter.pairing.health import DeviceHealthReport

    restored = DeviceHealthReport.from_dict(data)
    assert restored.device_name == report.device_name
    assert restored.battery.available == report.battery.available
    assert restored.battery.percent == report.battery.percent
    assert restored.storage.total_bytes == report.storage.total_bytes
    assert restored.memory.total_bytes == report.memory.total_bytes
    assert restored.status == report.status


def test_report_never_invents_battery() -> None:
    """If the platform has no battery API, percent stays None -- not 100."""
    report = collect_health("Alex-Laptop")
    if not report.battery.available:
        assert report.battery.percent is None
        assert report.battery.charging is None
        assert any("battery" in reason for reason in report.unavailable_reasons)
