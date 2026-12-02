"""Tests for v3.6.0 (A13) privacy hardening.

- No secret-looking values in the repo (keys, tokens, private keys,
  real-looking phone numbers) and no local-only data files checked in.
- Passwords / PINs / OTPs never reach the log, even in a scripted
  voice session.
- Local-only files are written 0600.
- Transient enrolment recordings are deleted as soon as they are read.

Placeholders only: no real phone numbers, PNRs, tokens or keys.
"""

import json
import logging
import os
import re
import struct
import sys


sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "android"))

import peter_android as ja
from peter import privacy
from peter.assistant import Assistant
from peter.config import Config
from peter.features import save_json_file
from peter.privacy import (
    scan_text_for_secrets,
    scrub_log_text,
)

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")

#: Local-only files that must never be in the repo (see the v3.6.0
#: task's hard rules). Their *names* may appear in docs/code; the
#: files themselves must not exist in the working copy.
FORBIDDEN_FILES = {
    "my_info_private.json",
    "memory.json",
    "payees.json",
    "peter_config.json",
    "timetable.json",
    "history.json",
    "schedules.json",
    "gemini_key.txt",
    "peter-sync.json",
    "expenses.json",
    "deadlines.json",
    "contacts.json",
    "habits.json",
    "dashboard_token",
    "routine_patterns.json",
    "routine_learning.json",
    "voiceprint.json",
}

#: Secret-looking patterns. Deliberately real-key formats only —
#: the 64-hex placeholder tokens in the dashboard tests and the
#: 9876543210-style placeholders in the SMS fixtures must not trip it.
SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),  # OpenAI-style key
    re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"),  # GitHub token
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),  # AWS access key
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"),  # Slack token
    re.compile(
        r"(?i)\b(?:api[_-]?key|app[_-]?password)\s*[:=]\s*"
        r"['\"][A-Za-z0-9_\-]{16,}['\"]"
    ),
]

SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "node_modules"}
SKIP_SUFFIXES = (".b64", ".onnx", ".pyc")
SKIP_FILES = {
    "CHANGELOG.md",  # contains release notes, not secrets
    # This file itself contains scanner examples by design.
    "test_privacy.py",
    # Scanner test vectors by design: the fixture "secrets" are
    # obviously fake values (AWS's published documentation example
    # access key) that the devsec scanner must detect in its own
    # tests. Exempting the file keeps the repo-wide scan from
    # flagging its own test vectors.
    "test_devsec_secure.py",
}


def _repo_files():
    """Files that would be committed: everything except gitignored
    local-only data (their contents are private by design and never
    leave the device — the test must not open them) and binaries."""
    for root, dirs, names in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        if "peter-files" in root or os.path.basename(root) == "models":
            continue
        for name in names:
            if name in FORBIDDEN_FILES:
                continue
            if name in SKIP_FILES or name.endswith(SKIP_SUFFIXES):
                continue
            if name.endswith((".py", ".md", ".json", ".toml", ".kt", ".xml", ".txt")):
                yield os.path.join(root, name)


def test_no_secrets_in_repo():
    findings = []
    for path in _repo_files():
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                text = f.read()
        except OSError:
            continue
        for pattern in SECRET_PATTERNS:
            for match in pattern.finditer(text):
                findings.append(f"{path}:{match.group(0)[:24]}...")
    assert findings == [], f"secret-looking values in the repo: {findings[:5]}"


def test_local_only_files_are_gitignored():
    """The working copy may hold runtime data files (this VM runs
    Peter), but every local-only name must be in .gitignore so none
    of them can ever be committed or pushed. (This is not a git repo
    here, so the test checks the ignore list itself.)"""
    with open(os.path.join(REPO_ROOT, ".gitignore"), encoding="utf-8") as f:
        ignored = {
            line.strip() for line in f if line.strip() and not line.startswith("#")
        }
    missing = [name for name in FORBIDDEN_FILES if name not in ignored]
    assert missing == [], f"local-only files missing from .gitignore: {missing}"


def test_gitignore_covers_new_local_only_files():
    with open(os.path.join(REPO_ROOT, ".gitignore"), encoding="utf-8") as f:
        ignored = f.read()
    for name in (
        "dashboard_token",
        "routine_patterns.json",
        "routine_learning.json",
        ".peter_rec*.wav",  # transient enrolment recordings
    ):
        assert name in ignored, f".gitignore is missing {name}"


def test_scrub_log_text_redacts_secrets():
    assert scrub_log_text("check password strength hunter2") == (
        "check password strength [redacted]"
    )
    assert scrub_log_text("check my password strength hunter2") == (
        "check my password strength [redacted]"
    )
    assert scrub_log_text("my pin is 1234") == "my pin is [redacted]"
    assert scrub_log_text("upi pin 123456") == "upi pin [redacted]"
    assert scrub_log_text("my otp is 482913") == "my otp is [redacted]"
    assert scrub_log_text("otp 482913 for login") == "otp [redacted] for login"
    assert scrub_log_text("what is the time") == "what is the time"
    # The password itself must be gone, not just masked in place.
    assert "hunter2" not in scrub_log_text("check password strength hunter2")


def test_scan_text_for_secrets_flags_real_looking_values():
    assert scan_text_for_secrets('api_key = "sk-abcdefghij1234567890"')
    # A real-looking (non-placeholder) 10-digit number is flagged.
    assert scan_text_for_secrets("my number is 9812345670")
    assert scan_text_for_secrets("token = 'a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2'")
    # Placeholders are blind spots by design; a sha256 hash is fine.
    assert scan_text_for_secrets("call 9876543210") == []
    assert scan_text_for_secrets("call 1234567890") == []
    assert scan_text_for_secrets("a" * 64) == []
    assert scan_text_for_secrets("what is the time") == []


def test_private_files_are_0600(tmp_path):
    path = str(tmp_path / "secret.txt")
    assert privacy.write_private_file(path, "do not share")
    assert oct(os.stat(path).st_mode & 0o777) == "0o600"
    assert privacy.PRIVATE_FILE_MODE == 0o600
    json_path = str(tmp_path / "secret.json")
    assert privacy.write_private_json(json_path, {"a": 1})
    assert oct(os.stat(json_path).st_mode & 0o777) == "0o600"
    assert json.load(open(json_path)) == {"a": 1}
    loose = str(tmp_path / "loose.txt")
    with open(loose, "w", encoding="utf-8") as f:
        f.write("x")
    os.chmod(loose, 0o644)
    assert privacy.ensure_private(loose)
    assert oct(os.stat(loose).st_mode & 0o777) == "0o600"
    assert privacy.ensure_private(str(tmp_path / "missing.txt")) is False


def test_save_json_file_is_0600(tmp_path):
    path = str(tmp_path / "data.json")
    save_json_file(path, {"a": 1})
    assert oct(os.stat(path).st_mode & 0o777) == "0o600"


def test_scripted_session_never_logs_secrets(tmp_path, caplog):
    """A spoken password check and OTP must not appear in any log
    record, including the 'Heard:' and latency lines."""
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    said = []
    assistant.say = said.append
    with caplog.at_level(logging.INFO, logger="peter.assistant"):
        assistant.handle("check password strength hunter2")
        assistant.handle("my otp is 482913")
    assert "hunter2" not in caplog.text
    assert "482913" not in caplog.text
    assert "[redacted]" in caplog.text


def _fake_wav_bytes(seconds=1):
    """A minimal 16 kHz mono 16-bit WAV (silence)."""
    pcm = b"\x00\x00" * (16000 * seconds)
    header = (
        b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
        + b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16)
        + b"data" + struct.pack("<I", len(pcm))
    )
    return header + pcm


def test_enrolment_recording_deleted_after_read(monkeypatch):
    """A13d: _record_pcm_16k deletes the transient .peter_rec.wav
    as soon as it has read it — enrolment audio must not linger."""
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    rec_path = ja.REC_PATH
    try:
        monkeypatch.setattr(ja, "termux_cmd_available", lambda _cmd: True)

        def _fake_run(cmd, timeout=None):
            with open(rec_path, "wb") as f:
                f.write(_fake_wav_bytes())
            return True, ""

        monkeypatch.setattr(ja, "run_cmd", _fake_run)
        pcm = assistant._record_pcm_16k(seconds=1)
        assert pcm is not None and len(pcm) > 0
        assert not os.path.exists(rec_path), "transient recording left on disk"
    finally:
        try:
            os.remove(rec_path)
        except OSError:
            pass


# -- Scrubber gaps closed (PETER 5.0 Section 10, item 10.24) -----------
# Probing in Dec 2026 found four shapes the original scrubber
# missed; each is pinned here with the realistic secret shape it
# must redact. (This file is exempt from the repo secret scan, so
# realistic-looking vectors are safe here.)

#: Realistic secret shapes for the scrub tests. Deliberately fake
#: values in real formats (the AWS one is AWS's published
#: documentation example).
_SK_LIVE = "sk-live-abcdefghijklmnopqrstuvwx"
_GHP = "ghp_abcdefghijklmnopqrstuvwx"
_TELEGRAM_TOKEN = "123456789:" + "A" * 35
_BASIC_B64 = "dXNlcjpwYXNzd29yZA=="


def test_scrub_log_text_redacts_prefixed_secret_names() -> None:
    # Underscore-prefixed names leaked before the fix: the \b
    # before the bare name never matched inside "client_secret".
    assert scrub_log_text(
        'client_secret = "s3cr3t-value-123456"') == (
        'client_secret = [redacted]')
    assert scrub_log_text(
        'refresh_token = "abc12345-refresh-token-value"') == (
        'refresh_token = [redacted]')
    assert scrub_log_text(
        'my_app_password = "app-pass-value-1234"') == (
        'my_app_password = [redacted]')
    # The bare names still redact exactly as before.
    assert scrub_log_text(
        'api_key = "abcdefgh12345678"') == 'api_key = [redacted]'
    assert scrub_log_text(
        "token = 'a1b2c3d4e5f6a1b2'") == "token = [redacted]"


def test_scrub_log_text_redacts_json_secret_names() -> None:
    # A JSON-quoted name ("client_secret": "…") leaked before the
    # fix: the separator needed :/= directly after the name.
    assert scrub_log_text(
        '"client_secret": "s3cr3t-value-123456"') == (
        '"client_secret": [redacted]')
    assert scrub_log_text(
        '"api_key": "abcdefgh12345678"') == '"api_key": [redacted]'
    assert scrub_log_text(
        '"secret": "s3cr3t-value-123456"') == '"secret": [redacted]'


def test_scrub_log_text_redacts_telegram_token_and_basic_auth() -> None:
    assert scrub_log_text(
        f"Telegram token {_TELEGRAM_TOKEN}") == "Telegram token [redacted]"
    assert _TELEGRAM_TOKEN.split(":")[1] not in scrub_log_text(
        f"Telegram token {_TELEGRAM_TOKEN}")
    assert scrub_log_text(
        f"Authorization: Basic {_BASIC_B64}") == (
        "Authorization: Basic [redacted]")
    assert scrub_log_text(
        f"authorization: basic {_BASIC_B64}") == (
        "authorization: basic [redacted]")


def test_scrub_log_text_redacts_short_unquoted_values() -> None:
    # A short unquoted secret leaked before the fix (8-char floor).
    assert scrub_log_text("password=abc123") == "password=[redacted]"
    assert scrub_log_text("token=expired") == "token=[redacted]"
    assert scrub_log_text("api_key: abcd") == "api_key: [redacted]"
    # Provider-prefixed keys redact whole, whatever surrounds them.
    assert scrub_log_text(f"key is {_SK_LIVE} here") == "key is [redacted] here"
    assert scrub_log_text(f"token {_GHP} leaked") == "token [redacted] leaked"
    # Benign lines stay byte-identical.
    assert scrub_log_text("what is the time") == "what is the time"
    assert scrub_log_text("call 9876543210") == "call 9876543210"


def test_scripted_session_never_logs_api_key(tmp_path, caplog) -> None:
    """A spoken API key must not appear in any log record."""
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    said = []
    assistant.say = said.append
    with caplog.at_level(logging.INFO, logger="peter.assistant"):
        assistant.handle(f"my api key is {_SK_LIVE}")
        assistant.handle(f"telegram token {_TELEGRAM_TOKEN}")
    assert _SK_LIVE not in caplog.text
    assert _TELEGRAM_TOKEN not in caplog.text
    assert "[redacted]" in caplog.text
