"""P1 item 20 tests: Android failure report rendering
(`peter/beta.py::render_failure_report`) + `main.py failure-report`.

The honesty rule under test: an empty tracker renders "0 failures"
with no invented rows, and a row only ever appears when a real
failure was recorded. No device, tester, or log line is invented
anywhere here — fixtures use fictional titles only.
"""

import pytest

from main import main
from peter.beta import (real_device_failure_count, record_failure,
                        render_failure_report, set_failure_status)
from peter.store import PeterStore


@pytest.fixture()
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setenv("PETER_DB_PATH", str(tmp_path / "peter.db"))
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    return tmp_path


def _store(tmp_path):
    return PeterStore(str(tmp_path / "peter.db"))


def test_empty_tracker_renders_zero_failures_honestly(tmp_path) -> None:
    store = _store(tmp_path)
    report = render_failure_report(store, generated_on="2026-12-01")
    store.close()
    assert "0 failures recorded" in report
    assert "No failures recorded." in report
    assert "Nothing to triage" in report
    # No table rows at all: the header line is absent when empty, and
    # no invented failure, device, tester, or log line appears.
    assert "| ID | Title |" not in report
    assert "Galaxy" not in report
    assert "Pixel" not in report
    assert "Real-device failures recorded: 0" in report
    assert "never been installed or run on a real device" in report
    assert "2026-12-01" in report


def test_recorded_failure_renders_with_real_title_area_status(tmp_path) -> None:
    store = _store(tmp_path)
    row = record_failure(
        store, "Dashboard crashes on empty trace (fictional fixture)",
        area="dashboard", source="manual test 2026-12-01",
        detail="Tap Dashboard with no traces; app exits.")
    report = render_failure_report(store, generated_on="2026-12-01")
    store.close()
    assert "1 failures recorded" in report
    assert "Dashboard crashes on empty trace (fictional fixture)" in report
    assert "dashboard" in report
    assert "open" in report
    assert f"| {row['id']} |" in report
    # Severity / repro steps are not in the tracker — never guessed.
    assert "not recorded" in report
    # The detail and source survive into the evidence section.
    assert "Tap Dashboard with no traces; app exits." in report
    assert "manual test 2026-12-01" in report
    # Still zero real-device failures: this row names no device run.
    assert "Real-device failures recorded: 0" in report


def test_status_change_reflects_in_render(tmp_path) -> None:
    store = _store(tmp_path)
    row = record_failure(store, "Timer voice too quiet (fictional fixture)",
                         area="voice")
    before = render_failure_report(store, generated_on="2026-12-01")
    assert "1 open, 0 fixed" in before
    assert set_failure_status(store, row["id"], "fixed") is True
    after = render_failure_report(store, generated_on="2026-12-01")
    store.close()
    assert "0 open, 1 fixed" in after
    assert "| 1 | Timer voice too quiet (fictional fixture) | voice | " \
        "not recorded | fixed |" in after


def test_real_device_count_only_counts_device_runs(tmp_path) -> None:
    store = _store(tmp_path)
    record_failure(store, "VM-only flake (fictional fixture)",
                   area="tests", source="docs/v41-tracker.md test run")
    assert real_device_failure_count(store) == 0
    record_failure(store, "Crash on launch (fictional fixture)",
                   area="android-build",
                   source="real device run, phone-test-final checklist")
    assert real_device_failure_count(store) == 1
    report = render_failure_report(store, generated_on="2026-12-01")
    store.close()
    assert "Real-device failures recorded: 1" in report
    assert "never been installed or run on a real device" not in report


def test_render_accepts_device_and_build_details(tmp_path) -> None:
    store = _store(tmp_path)
    report = render_failure_report(
        store, generated_on="2026-12-01", device="Fictional Test Phone",
        apk_version="9.9.9-test", android_version="Android 99",
        network="Wi-Fi")
    store.close()
    assert "Fictional Test Phone" in report
    assert "9.9.9-test" in report
    assert "Android 99" in report
    assert "Wi-Fi" in report


def test_empty_report_never_claims_vm_recorded_failures(tmp_path) -> None:
    # Regression: the empty tracker used to render "The 0 failure(s)
    # in the tracker above were recorded in the VM / from project
    # documents" — false when nothing was recorded anywhere.
    store = _store(tmp_path)
    report = render_failure_report(store, generated_on="2026-12-01")
    store.close()
    assert "were recorded in the VM" not in report
    assert "The tracker is empty" in report
    assert "Real-device failures recorded: 0" in report


def test_negated_real_device_phrasing_does_not_count(tmp_path) -> None:
    # Regression: a row whose source says the failure was "not a real
    # device" failure used to count as a real-device failure.
    store = _store(tmp_path)
    record_failure(store, "VM-only flake (fictional fixture)",
                   area="tests", source="VM run — not a real device test")
    record_failure(store, "VM-only crash (fictional fixture)",
                   area="tests",
                   detail="Seen on the VM; no real device involved.")
    assert real_device_failure_count(store) == 0
    report = render_failure_report(store, generated_on="2026-12-01")
    store.close()
    assert "Real-device failures recorded: 0" in report
    assert "were recorded in the VM" in report


def test_seeded_failures_never_count_as_real_device(tmp_path) -> None:
    from peter.beta import KNOWN_FAILURES, seed_failures

    store = _store(tmp_path)
    result = seed_failures(store)
    assert result["inserted"] == len(KNOWN_FAILURES)
    assert real_device_failure_count(store) == 0
    store.close()


def test_cli_failure_report_outputs_empty_report(isolated_store, capsys) -> None:
    assert main(["failure-report"]) == 0
    out = capsys.readouterr().out
    assert "Android Failure Report" in out
    assert "0 failures recorded" in out
    assert "Real-device failures recorded: 0" in out
    assert "never been installed or run on a real device" in out


def test_cli_failure_report_shows_recorded_failure(isolated_store, capsys) -> None:
    store = PeterStore(str(isolated_store / "peter.db"))
    record_failure(store, "Crash on launch (fictional fixture)",
                   area="android-build")
    store.close()
    assert main(["failure-report"]) == 0
    out = capsys.readouterr().out
    assert "1 failures recorded" in out
    assert "Crash on launch (fictional fixture)" in out
    assert "android-build" in out
