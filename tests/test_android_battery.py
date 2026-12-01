"""Battery measurement + background reliability tests (Phase 5, 1D.5).

On this VM there is no battery sensor, so the honest outcome is
``available: False`` — never a made-up drain number. The limits
documentation is data, tested for completeness against the APK's
own mechanisms.
"""

from peter.android import battery as _battery


def test_measure_battery_reports_no_sensor_honestly() -> None:
    result = _battery.measure_battery_during(lambda: None)
    assert result["available"] is False
    assert "no battery sensor" in result["note"]
    assert result["elapsed_s"] >= 0


def test_background_limits_cover_the_platform_rules() -> None:
    names = {item["name"] for item in _battery.BACKGROUND_LIMITS}
    assert names == {
        "Doze mode",
        "App Standby buckets",
        "Exact-alarm permission (Android 12+)",
        "Battery optimisation exemption",
        "Foreground-service rules (Android 14+)",
        "Reboot clears alarms",
    }
    for item in _battery.BACKGROUND_LIMITS:
        assert item["what"] and item["impact"] and item["peter_handles"]


def test_reliability_report_structure() -> None:
    report = _battery.reliability_report("laptop")
    assert report["device"] == "laptop"
    assert report["health_status"] in ("ok", "partial", "unavailable")
    assert "battery" in report["health"]
    assert len(report["background_limits"]) == 6
    assert any("BootReceiver" in m for m in report["apk_measures"])
    assert "not measured on a phone" in report["note"]


def test_battery_saver_suggestions_without_sensor() -> None:
    suggestions = _battery.battery_saver_suggestions("laptop")
    assert len(suggestions) == 1
    assert "No battery reading" in suggestions[0]
