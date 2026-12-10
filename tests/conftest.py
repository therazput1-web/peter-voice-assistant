"""Shared test fixtures for the Peter suite.

Guard: the real backup root (``~/.peter/backups``) must never gain
entries during a test run. Every wipe/backup test isolates via a temp
``PETER_PROFILE_DIR`` or an explicit ``backup_root``; the one time the
real root was polluted it was a manual functional check, not the suite
(PETER 6.0 Phase 2, item 5 — 39 synthetic-data backup dirs had to be
cleaned out of ``~/.peter/backups/`` by hand). This session fixture
snapshots the real root at session start and fails loudly at session
end if anything new appeared, so a future test that forgets to isolate
is caught by the suite instead of silently polluting the real profile
dir. It changes no test behaviour: it only observes.
"""

import os

import pytest


def _real_backup_root() -> str:
    return os.path.expanduser("~/.peter/backups")


def _entries(root: str) -> set[str]:
    try:
        return set(os.listdir(root))
    except FileNotFoundError:
        return set()
    except NotADirectoryError:
        return set()


@pytest.fixture(scope="session", autouse=True)
def guard_real_backup_root():
    """Fail the run if any test writes into the real backup root."""
    root = _real_backup_root()
    before = _entries(root)
    yield
    after = _entries(root)
    new = sorted(after - before)
    assert not new, (
        f"test run polluted the real backup root {root!r} with "
        f"{len(new)} new entr{'y' if len(new) == 1 else 'ies'}: {new}. "
        "Wipe/backup tests must use an isolated backup root — a temp "
        "PETER_PROFILE_DIR or an explicit backup_root= — never the "
        "default."
    )


#: Env var suppressing scheduled backups for the whole test session
#: (PETER 6.0 Phase 19, item (b)). The check itself lives in
#: ``peter.reliability.scheduled_backup_disabled``; this fixture
#: only switches it on. A scheduled 24 h backup fired mid-suite in
#: Phase 18 into the real ``~/.peter/backups`` (deleted by hand):
#: with the var set, ``run_due_maintenance_jobs`` skips any due
#: backup job that has no explicit root — the one case that would
#: fall back to the live default — and leaves it pending instead
#: of writing. Backup jobs with an explicit temp root (the backup
#: tests) still run, so this changes no test's expectations.
_DISABLE_SCHEDULED_BACKUP_ENV_VAR = "PETER_DISABLE_SCHEDULED_BACKUP"


@pytest.fixture(scope="session", autouse=True)
def disable_scheduled_backups():
    """Suppress scheduled backups for the whole test session."""
    previous = os.environ.get(_DISABLE_SCHEDULED_BACKUP_ENV_VAR)
    os.environ[_DISABLE_SCHEDULED_BACKUP_ENV_VAR] = "1"
    yield
    if previous is None:
        os.environ.pop(_DISABLE_SCHEDULED_BACKUP_ENV_VAR, None)
    else:
        os.environ[_DISABLE_SCHEDULED_BACKUP_ENV_VAR] = previous
