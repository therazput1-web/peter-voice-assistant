"""PETER 4.1 P2 item 55 tests: crash-reporting consent flag.

Covers: default OFF (missing/corrupt file is not consent), explicit
opt-in/opt-out round-trip, the gated recorder (nothing written
without consent), the supervisor honouring the flag while still
supervising identically, and the honest local-only status.
"""

import json
import os
import stat

from peter.reliability import (
    crash_reporting_status,
    is_crash_reporting_enabled,
    read_crashes,
    record_crash_if_consented,
    run_supervised,
    set_crash_reporting_opt_in,
)


class _Result:
    def __init__(self, code):
        self.returncode = code


def test_default_is_off_missing_file(tmp_path) -> None:
    consent = str(tmp_path / "consent.json")
    assert is_crash_reporting_enabled(consent) is False
    assert crash_reporting_status(consent)["opted_in"] is False


def test_corrupt_consent_file_is_not_consent(tmp_path) -> None:
    consent = tmp_path / "consent.json"
    consent.write_text("{not json")
    assert is_crash_reporting_enabled(str(consent)) is False
    consent.write_text(json.dumps({"enabled": "yes"}))
    assert is_crash_reporting_enabled(str(consent)) is False
    consent.write_text(json.dumps({"enabled": True}))
    assert is_crash_reporting_enabled(str(consent)) is True


def test_opt_in_and_opt_out_round_trip(tmp_path) -> None:
    consent = str(tmp_path / "consent.json")
    assert set_crash_reporting_opt_in(True, consent) is True
    assert is_crash_reporting_enabled(consent) is True
    assert stat.S_IMODE(os.stat(consent).st_mode) == 0o600
    assert set_crash_reporting_opt_in(False, consent) is True
    assert is_crash_reporting_enabled(consent) is False


def test_status_says_local_only(tmp_path) -> None:
    status = crash_reporting_status(str(tmp_path / "consent.json"))
    assert status["opted_in"] is False
    assert "nothing is sent anywhere" in status["reporting"]


def test_gated_recorder_writes_nothing_without_consent(tmp_path) -> None:
    log = str(tmp_path / "c.jsonl")
    consent = str(tmp_path / "consent.json")
    entry, collected = record_crash_if_consented(
        log, ["peter"], 1, 0, consent_path=consent)
    assert collected is False
    assert entry["collected"] is False
    assert not os.path.exists(log)
    assert read_crashes(log) == []


def test_gated_recorder_writes_when_opted_in(tmp_path) -> None:
    log = str(tmp_path / "c.jsonl")
    consent = str(tmp_path / "consent.json")
    set_crash_reporting_opt_in(True, consent)
    entry, collected = record_crash_if_consented(
        log, ["peter"], 1, 0, consent_path=consent)
    assert collected is True
    assert len(read_crashes(log)) == 1
    # An explicit override beats the file either way.
    entry, collected = record_crash_if_consented(
        log, ["peter"], 1, 1, opted_in=False, consent_path=consent)
    assert collected is False
    assert len(read_crashes(log)) == 1


def test_supervisor_default_off_writes_no_log_but_still_supervises(tmp_path) -> None:
    log = str(tmp_path / "c.jsonl")
    consent = str(tmp_path / "consent.json")  # missing: not opted in
    result = run_supervised(["peter"], max_restarts=2,
                            run=lambda cmd: _Result(1),
                            sleep=lambda s: None, crash_log=log,
                            consent_path=consent)
    assert result["exit_code"] == 1
    assert result["restarts"] == 2
    assert result["gave_up"] is True
    assert len(result["crashes"]) == 3  # reported in-memory, not persisted
    assert read_crashes(log) == []  # the log file is the collection
    assert not os.path.exists(log)


def test_supervisor_opted_in_writes_log(tmp_path) -> None:
    log = str(tmp_path / "c.jsonl")
    result = run_supervised(["peter"], max_restarts=2,
                            run=lambda cmd: _Result(1),
                            sleep=lambda s: None, crash_log=log,
                            crash_reporting_opt_in=True)
    assert result["gave_up"] is True
    assert len(read_crashes(log)) == 3


def test_supervisor_opted_out_via_flag_file(tmp_path) -> None:
    log = str(tmp_path / "c.jsonl")
    consent = str(tmp_path / "consent.json")
    set_crash_reporting_opt_in(True, consent)
    set_crash_reporting_opt_in(False, consent)
    result = run_supervised(["peter"], max_restarts=1,
                            run=lambda cmd: _Result(1),
                            sleep=lambda s: None, crash_log=log,
                            consent_path=consent)
    assert result["gave_up"] is True
    assert read_crashes(log) == []
