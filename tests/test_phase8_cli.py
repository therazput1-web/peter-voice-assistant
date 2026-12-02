"""Phase 8 tests: main.py CLI (beta / failures / backup /
run-supervised) + dashboard /beta endpoints (1F.3 / 1F.4, 3F.42, 3I.69)."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from main import main
from peter.dashboard import beta_payload, start_dashboard
from peter.store import PeterStore

TOKEN = "phase8-test-token"


@pytest.fixture()
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setenv("PETER_DB_PATH", str(tmp_path / "peter.db"))
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    return tmp_path


def test_cli_beta_list_rejects_unknown_category(isolated_store, capsys) -> None:
    # Regression: `beta list <bogus>` used to print "No beta feedback
    # yet." — misleading when the filter itself is invalid.
    assert main(["beta", "list", "nonsense"]) == 2
    out = capsys.readouterr().out
    assert "Unknown category 'nonsense'" in out
    assert "No beta feedback yet" not in out
    # A valid filter still works, and the empty store stays honest.
    assert main(["beta", "list", "bug"]) == 0
    assert "No beta feedback yet." in capsys.readouterr().out


def test_cli_beta_submit_list_summary(isolated_store, capsys) -> None:
    assert main(["beta", "submit", "bug", "Timer voice too quiet"]) == 0
    assert "Feedback #1 recorded" in capsys.readouterr().out
    assert main(["beta", "list"]) == 0
    assert "Timer voice too quiet" in capsys.readouterr().out
    assert main(["beta", "summary"]) == 0
    out = capsys.readouterr().out
    assert "1 total" in out
    assert main(["beta", "submit", "nonsense", "x"]) == 2
    assert main(["beta", "submit", "bug"]) == 2


def test_cli_failures_seed_list_summary_fix(isolated_store, capsys) -> None:
    assert main(["failures", "list"]) == 0
    assert "No failures recorded" in capsys.readouterr().out
    assert main(["failures", "seed"]) == 0
    out = capsys.readouterr().out
    assert "inserted" in out
    assert main(["failures", "summary"]) == 0
    assert "open" in capsys.readouterr().out
    assert main(["failures", "list"]) == 0
    assert "Playwright" in capsys.readouterr().out
    assert main(["failures", "fix", "1"]) == 0
    assert "marked fixed" in capsys.readouterr().out
    assert main(["failures", "fix", "9999"]) == 0
    assert "No failure #9999" in capsys.readouterr().out


def test_cli_backup_create_list_verify_restore(isolated_store, tmp_path,
                                             capsys) -> None:
    store = PeterStore(str(tmp_path / "peter.db"))
    store.add_memory("Alex likes morning runs", category="preferences")
    store.close()
    dest = str(tmp_path / "backups")
    assert main(["backup", "create", dest]) == 0
    assert "Backup created" in capsys.readouterr().out
    assert main(["backup", "list", dest]) == 0
    assert "verified" in capsys.readouterr().out
    import glob

    backup_dir = glob.glob(dest + "/peter-backup-*")[0]
    assert main(["backup", "verify", backup_dir]) == 0
    # Restore needs the explicit confirm word.
    assert main(["backup", "restore", backup_dir]) == 2
    assert main(["backup", "restore", backup_dir, "confirm"]) == 0
    assert "Restored" in capsys.readouterr().out
    store = PeterStore(str(tmp_path / "peter.db"))
    assert store.list_memories()[0]["text"] == "Alex likes morning runs"
    store.close()


def test_cli_run_supervised_crashes_empty(isolated_store, capsys, monkeypatch) -> None:
    monkeypatch.setattr(
        "peter.reliability.DEFAULT_CRASH_LOG",
        str(isolated_store / "crashes.jsonl"))
    assert main(["run-supervised", "crashes"]) == 0
    assert "No crashes recorded" in capsys.readouterr().out


def _getter(key):
    return {"language": "en", "battery": None, "reminders": [],
            "expenses": [], "deadlines": [], "history": [],
            "privacy": {}, "memories": [], "month_total": 0.0}.get(key)


@pytest.fixture()
def beta_server(isolated_store):
    server, url = start_dashboard(_getter, port=0, token=TOKEN,
                                  allow_unauthenticated=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield url
    server.shutdown()
    server.server_close()


def _request(url, path, method="GET", token=None, body=None):
    request = urllib.request.Request(
        url.rstrip("/") + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    if token:
        request.add_header("X-Peter-Token", token)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_beta_endpoint_needs_token_and_reports_empty(beta_server) -> None:
    status, _ = _request(beta_server, "/beta")
    assert status == 401
    status, body = _request(beta_server, "/beta", token=TOKEN)
    assert status == 200
    payload = json.loads(body)
    assert payload["feedback"]["total"] == 0
    assert payload["failures"]["total"] == 0
    assert payload["open_failures"] == []


def test_beta_feedback_post_stores_real_feedback(beta_server) -> None:
    status, _ = _request(beta_server, "/beta/feedback", method="POST",
                         body={"category": "bug", "text": "Timer is quiet"})
    assert status == 401
    status, body = _request(beta_server, "/beta/feedback", method="POST",
                            token=TOKEN,
                            body={"category": "bug",
                                  "text": "Timer is quiet"})
    assert status == 200
    assert json.loads(body)["submitted"] == 1
    status, body = _request(beta_server, "/beta", token=TOKEN)
    assert json.loads(body)["feedback"]["total"] == 1
    # Empty text and a bad category are 400s, not stored rows.
    status, _ = _request(beta_server, "/beta/feedback", method="POST",
                         token=TOKEN, body={"category": "bug", "text": "  "})
    assert status == 400
    status, _ = _request(beta_server, "/beta/feedback", method="POST",
                         token=TOKEN,
                         body={"category": "nope", "text": "x"})
    assert status == 400


def test_beta_payload_direct(isolated_store) -> None:
    from peter.beta import seed_failures

    store = PeterStore(str(isolated_store / "peter.db"))
    seed_failures(store)
    store.close()
    payload = beta_payload()
    assert payload["failures"]["total"] >= 7
    assert payload["failures"]["open"] >= 7
    assert payload["open_failures"][0]["title"]
