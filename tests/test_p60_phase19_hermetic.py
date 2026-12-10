"""PETER 6.0 Phase 19: benchmark hermeticity + suite hygiene.

(a) Every benchmark pass gets its own second-brain index and files
dir, so notes prompts (rw75/rw14, fc25-fc30) behave identically on
a fresh machine and in CI — never from the live
``~/.peter/secondbrain.db`` or ``~/peter-files``. Before Phase 19
both defaulted to the live paths, and a stale pre-fix Phase 18 run
failed rw75/rw14 because their expected replies depended on the
notes/index state that happened to exist on that machine.

(b) A scheduled backup never fires into the real
``~/.peter/backups`` during a test run. A 24 h backup fired
mid-suite in Phase 18 exactly there (deleted by hand). The
suppression is the ``PETER_DISABLE_SCHEDULED_BACKUP`` env var
(``tests/conftest.py`` sets it for the whole session); the check
lives in ``peter.reliability.scheduled_backup_disabled`` and the
skip in ``run_due_maintenance_jobs``.

These tests use a real ``Assistant`` (``no_llm=True``, text mode)
for (a) — the scoring path is the benchmark's own — and a real
temp store for (b). They touch no network, no microphone, and no
real user data; the live second-brain DB's stat is snapshotted and
must not change, and the real backups dir must gain no entries
(the session-wide conftest guard enforces the latter too).
"""

import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import (  # noqa: E402
    DISABLE_SCHEDULED_BACKUP_ENV_VAR,
    SECONDBRAIN_SEED_FILES,
    load_prompts,
    make_assistant,
    run,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")

#: Env vars ``make_assistant`` sets (and never restores) — saved and
#: restored around the tests that call it, the same way
#: ``tests/test_benchmark_p1.py::test_multi_step_live_loop`` does
#: for ``PETER_PROFILE_DIR``.
_BENCH_ENV_VARS = (
    "PETER_PROFILE_DIR",
    "PETER_SECONDBRAIN_DB",
    "PETER_FILES_DIR",
    DISABLE_SCHEDULED_BACKUP_ENV_VAR,
)

LIVE_SECONDBRAIN_DB = os.path.expanduser("~/.peter/secondbrain.db")
REAL_BACKUP_ROOT = os.path.expanduser("~/.peter/backups")


def _live_db_stat():
    """(size, mtime_ns) of the live second-brain DB, or None."""
    try:
        stat = os.stat(LIVE_SECONDBRAIN_DB)
    except OSError:
        return None
    return (stat.st_size, stat.st_mtime_ns)


def _real_backup_entries() -> set[str]:
    try:
        return set(os.listdir(REAL_BACKUP_ROOT))
    except OSError:
        return set()


def _restore_env(saved: dict) -> None:
    for key in _BENCH_ENV_VARS:
        if saved.get(key) is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = saved[key]


# ----------------------------------------------------------------------
# (a) one second-brain DB + files dir per benchmark pass
# ----------------------------------------------------------------------


def test_two_benchmark_passes_get_different_secondbrain_dbs() -> None:
    """Two ``make_assistant`` passes get different SecondBrain DB
    paths, neither of them the live ``~/.peter/secondbrain.db``,
    and each pass's files dir carries the deterministic seed."""
    saved = {key: os.environ.get(key) for key in _BENCH_ENV_VARS}
    assistants = []
    try:
        db_paths = []
        files_dirs = []
        for _ in range(2):
            assistant, temp_dirs = make_assistant(no_llm=True)
            assistants.append((assistant, temp_dirs))
            db_paths.append(os.environ["PETER_SECONDBRAIN_DB"])
            files_dirs.append(os.environ["PETER_FILES_DIR"])
        assert db_paths[0] != db_paths[1], (
            f"two passes must not share a SecondBrain DB: {db_paths}"
        )
        for path in db_paths:
            assert path != LIVE_SECONDBRAIN_DB
            assert "bench-secondbrain-" in path
            assert not path.startswith(
                os.path.expanduser("~/.peter") + os.sep
            ), f"pass DB must not live under the real profile: {path}"
        for files_dir in files_dirs:
            assert "bench-files-" in files_dir
            for name in SECONDBRAIN_SEED_FILES:
                seeded = os.path.join(files_dir, name)
                assert os.path.isfile(seeded), f"seed file missing: {seeded}"
                with open(seeded, encoding="utf-8") as handle:
                    assert handle.read() == SECONDBRAIN_SEED_FILES[name]
        # The assistant's own index honours the env var, and the
        # seeded file builds into exactly one chunk from one file.
        brain = assistants[1][0].second_brain()
        assert brain.index_path == db_paths[1]
        stats = brain.build()
        assert stats["files"] == 1
        assert stats["chunks"] >= 1
        assert brain.count() == stats["chunks"]
        assert os.path.isfile(db_paths[1])
    finally:
        for _assistant, temp_dirs in assistants:
            for tmp in temp_dirs:
                shutil.rmtree(tmp, ignore_errors=True)
        _restore_env(saved)


def test_rw75_rw14_and_fc25_pass_on_clean_temp_profile() -> None:
    """The affected prompts pass through the benchmark's own
    ``run()`` scoring path on a clean temp profile — rw75 rebuilds
    the seeded index, rw14 finds no "show" note, fc25 finds no
    "python" note — and the live second-brain DB is untouched."""
    by_id = {p["id"]: p for p in load_prompts(PROMPTS_PATH)}
    prompts = [by_id["rw75"], by_id["rw14"], by_id["fc25"]]
    live_before = _live_db_stat()
    backups_before = _real_backup_entries()
    saved = {key: os.environ.get(key) for key in _BENCH_ENV_VARS}
    try:
        report = run(prompts, runs=1, no_llm=True)
    finally:
        # run() deletes its temp dirs but leaves the env vars
        # pointing at them; restore so later tests are unaffected.
        _restore_env(saved)
    assert report["failures"] == [], report["failures"]
    by_result = {r["id"]: r for r in report["results"]}
    assert by_result["rw75"]["passed"] is True
    assert by_result["rw75"]["pass_fraction"] == "1/1"
    assert "Your notes are indexed" in by_result["rw75"]["attempts"][0]["reply"]
    assert by_result["rw14"]["passed"] is True
    assert by_result["rw14"]["pass_fraction"] == "1/1"
    assert "did not find anything" in by_result["rw14"]["attempts"][0]["reply"]
    assert by_result["fc25"]["passed"] is True
    assert by_result["fc25"]["pass_fraction"] == "1/1"
    assert "did not find" in by_result["fc25"]["attempts"][0]["reply"]
    assert _live_db_stat() == live_before, (
        "benchmark run touched the live second-brain DB"
    )
    assert _real_backup_entries() == backups_before


# ----------------------------------------------------------------------
# (b) scheduled backup never fires into the real backups dir
# ----------------------------------------------------------------------


def test_session_suppression_is_active() -> None:
    """The conftest session fixture switches the suppression on —
    without it, a due backup job with no explicit root would fall
    back to the live ``~/.peter/backups``."""
    assert os.environ.get(DISABLE_SCHEDULED_BACKUP_ENV_VAR) == "1"


def test_scheduled_backup_skipped_without_explicit_root(monkeypatch, tmp_path) -> None:
    """With the suppression on, a due backup job that names no root
    anywhere is skipped: left pending (not done, not failed, not
    rescheduled) and reported as skipped — and the real backups dir
    gains nothing."""
    from peter.backup import schedule_backup_job
    from peter.reliability import run_due_maintenance_jobs
    from peter.store import PeterStore

    monkeypatch.setenv(DISABLE_SCHEDULED_BACKUP_ENV_VAR, "1")
    backups_before = _real_backup_entries()
    store = PeterStore(str(tmp_path / "peter.db"))
    try:
        schedule_backup_job(store, interval_hours=24, backup_root=None,
                            now="2026-12-01 12:00:00")
        ran = run_due_maintenance_jobs(store, now="2026-12-01 12:00:00")
        assert [r["name"] for r in ran] == ["backup"]
        assert ran[0]["outcome"] == "skipped"
        assert DISABLE_SCHEDULED_BACKUP_ENV_VAR in ran[0]["reason"]
        # Still pending: not marked done/failed, no next run queued.
        pending = [j for j in store.due_jobs("2026-12-01 12:00:00")
                   if j["name"] == "backup"]
        assert len(pending) == 1
        assert pending[0]["status"] == "pending"
        assert [j for j in store.due_jobs("2026-12-02 12:00:00")
                if j["name"] == "backup" and j["status"] == "pending"] == pending
    finally:
        store.close()
    assert _real_backup_entries() == backups_before


def test_scheduled_backup_still_runs_with_explicit_root(monkeypatch, tmp_path) -> None:
    """The guard is conditional, not a blanket kill: with the
    suppression off and an explicit temp root, the same due backup
    job still runs and lands exactly one backup in that root —
    the existing backup tests keep their meaning."""
    from peter.backup import list_backups, schedule_backup_job
    from peter.reliability import run_due_maintenance_jobs
    from peter.store import PeterStore

    monkeypatch.delenv(DISABLE_SCHEDULED_BACKUP_ENV_VAR, raising=False)
    backups_before = _real_backup_entries()
    backup_root = str(tmp_path / "backups")
    # Isolate the profile like tests/test_p9_data.py::_isolate: an
    # encrypted scheduled backup seals with the profile's device
    # key, so the store must belong to the temp profile (a store
    # created under the real profile's key fails the seal check).
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setenv("PETER_PROFILE_DIR", str(profile))
    monkeypatch.setenv("PETER_DB_PATH", str(profile / "peter.db"))
    store = PeterStore(str(profile / "peter.db"))
    try:
        store.add_memory("Alex likes morning runs", category="preferences")
        store.checkpoint("TRUNCATE")
        schedule_backup_job(store, interval_hours=24,
                            backup_root=backup_root,
                            now="2026-12-01 12:00:00")
        ran = run_due_maintenance_jobs(store, now="2026-12-01 12:00:00",
                                       backup_root=backup_root)
        assert [r["name"] for r in ran] == ["backup"]
        assert ran[0]["outcome"] == "done"
        assert len(list_backups(backup_root)) == 1
    finally:
        store.close()
    assert _real_backup_entries() == backups_before
