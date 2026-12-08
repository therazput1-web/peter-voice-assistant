"""PETER 4.1 P7 docs/community slice tests (items 152, 155, 156, 157).

Verifies, from the working copy only (no network, no live GitHub):
- Hindi docs exist under docs/hi/ and cover the core topics, translated
  from the real English docs (item 152).
- README / install guides reference only paths, commands and versions
  that actually exist, and state the one-click installer gap honestly
  (item 155). The installer itself is NOT built here; these tests never
  claim it is.
- CONTRIBUTING.md and the issue / PR templates exist locally with
  non-trivial content (items 156/157). Live GitHub presence is NOT
  asserted here — it was checked separately with the read-only GitHub
  CLI (CONTRIBUTING.md live, SHA dcf687b0...; the three .github/
  templates absent remotely, browser-route push pending).
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

HI_GETTING_STARTED = REPO_ROOT / "docs" / "hi" / "getting-started.md"
HI_COMMANDS = REPO_ROOT / "docs" / "hi" / "commands.md"
EN_GETTING_STARTED = REPO_ROOT / "docs" / "getting-started.md"
EN_COMMANDS = REPO_ROOT / "docs" / "commands.md"
README = REPO_ROOT / "README.md"
CONTRIBUTING = REPO_ROOT / "CONTRIBUTING.md"
BUG_TEMPLATE = REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.md"
FEATURE_TEMPLATE = (
    REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "feature_request.md"
)
PR_TEMPLATE = REPO_ROOT / ".github" / "pull_request_template.md"

# Every path a doc tells the user to run, build or read. Each must exist.
DOCUMENTED_PATHS = [
    "installer/windows/build_installer.py",
    "installer/windows/peter.iss",
    "installer/windows/README.md",
    "android/README.md",
    "android/requirements.txt",
    "requirements.txt",
    "requirements-dev.txt",
    "main.py",
    "config.example.json",
    "knowledge.example.json",
    "docs/commands.md",
    "docs/hi/getting-started.md",
    "docs/hi/commands.md",
    "CONTRIBUTING.md",
]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- Item 152: Hindi documentation -------------------------------------


def test_hindi_docs_exist():
    assert HI_GETTING_STARTED.is_file(), "docs/hi/getting-started.md missing"
    assert HI_COMMANDS.is_file(), "docs/hi/commands.md missing"


def test_hindi_getting_started_covers_core_topics():
    text = _read(HI_GETTING_STARTED)
    # Section headings / core topics, in Hindi.
    for topic in [
        "इंस्टॉल",  # install
        "विज़ार्ड",  # setup wizard
        "पहले कमांड",  # first commands
        "डेटा कहाँ रहता है",  # where data lives
        "समस्या निवारण",  # troubleshooting
        "ईमानदार सीमाएँ",  # honest limits
        "अपडेट",  # update
        "Termux",  # Android path (kept in Latin script, as in English)
    ]:
        assert topic in text, f"missing Hindi topic: {topic}"
    # Real commands/paths are kept verbatim, not translated.
    for literal in [
        "python main.py setup",
        "python main.py --text",
        "python installer\\windows\\build_installer.py",
        "Peter-Setup-5.0.0.exe",
        "~/.peter/profile/config.json",
        "pip install -r requirements.txt",
    ]:
        assert literal in text, f"Hindi guide lost literal: {literal}"
    # Honest scope note: what is translated and what is not.
    assert "अनुवाद की सीमा" in text
    assert "docs/plugins/developer-guide.md" in text


def test_hindi_commands_covers_core_commands():
    text = _read(HI_COMMANDS)
    # Command phrases themselves are kept verbatim.
    for command in [
        "Wikipedia APJ Abdul Kalam",
        "Weather in Delhi",
        "Set a timer for 5 minutes",
        "Kharcha 100 chai",
        "Aaj ka kharcha",
        "List plugins",
        "python main.py --check-update",
        "python main.py backup create",
    ]:
        assert command in text, f"Hindi commands lost command: {command}"
    # Descriptions are actually translated (Hindi present, not English-only).
    assert "टाइमर" in text
    assert "खर्च" in text
    assert "सेटिंग्स" in text  # Configuration section
    assert "अनुवाद की सीमा" in text


def test_hindi_docs_state_current_version():
    for path in (HI_GETTING_STARTED, HI_COMMANDS):
        text = _read(path)
        assert "3.8.1" not in text, f"{path.name} still says 3.8.1"
    assert "v5.0.0" in _read(HI_GETTING_STARTED)


# --- Item 155: README / install guides accuracy ------------------------


def test_documented_paths_exist():
    missing = [
        p for p in DOCUMENTED_PATHS if not (REPO_ROOT / p).exists()
    ]
    assert not missing, f"docs reference paths that do not exist: {missing}"


def test_no_stale_version_or_package_name_in_install_docs():
    for path in (README, EN_GETTING_STARTED, HI_GETTING_STARTED):
        text = _read(path)
        assert "3.8.1" not in text, f"{path.name} still references 3.8.1"
        assert "Peter-Setup-3.8.1" not in text
        # There is no PyPI package named peter-assistant; the repo ships
        # as peter-voice-assistant and pipx installs from the repo root.
        assert "pipx install peter-assistant" not in text, (
            f"{path.name} documents a non-existent package name"
        )


def test_installer_exe_name_matches_shipped_version():
    iss = _read(REPO_ROOT / "installer" / "windows" / "peter.iss")
    match = re.search(r'#define MyAppVersion "([^"]+)"', iss)
    assert match, "peter.iss has no MyAppVersion"
    version = match.group(1)
    assert version == "5.0.0", f"peter.iss version is {version}"
    assert f"Peter-Setup-{version}.exe" in _read(README)
    assert f"Peter-Setup-{version}.exe" in _read(EN_GETTING_STARTED)
    assert f"Peter-Setup-{version}.exe" in _read(HI_GETTING_STARTED)


def test_installer_gap_stated_honestly():
    # No doc may claim the one-click installer is built/tested on Windows.
    for path in (README, EN_GETTING_STARTED):
        text = _read(path)
        assert "not been built or tested on Windows" in text, (
            f"{path.name} no longer states the installer gap"
        )
    # The Hindi guide states the same gap in Hindi.
    assert (
        "अभी तक Windows पर बनाया या परखा नहीं गया" in _read(HI_GETTING_STARTED)
    )


def test_manual_install_uses_webrtcvad_wheels():
    # Phase 5 (8 Dec 2026): requirements.txt pins the maintained
    # webrtcvad-wheels fork, which ships binary Windows wheels, so
    # a manual pip install on Windows no longer needs MSVC build
    # tools for VAD — and the docs must say so, not warn about
    # the old unmaintained package.
    req = _read(REPO_ROOT / "requirements.txt")
    assert re.search(r"^webrtcvad-wheels==2\.0\.14\.post1\s*$", req, re.M), (
        "expected active webrtcvad-wheels line in requirements.txt"
    )
    assert "webrtcvad==2.0.10" not in req
    # No active setuptools<81 requirement line (the string still
    # appears in the comment explaining why the cap was removed).
    assert not re.search(r"^setuptools<81\s*$", req, re.M)
    for path in (README, EN_GETTING_STARTED):
        text = _read(path)
        assert "webrtcvad-wheels" in text
        # The old pin may appear at most once, in the historical
        # parenthetical ("Before Phase 5 the old ... line did need
        # them") — never as a live instruction. Likewise no doc may
        # tell the user to install build tools for VAD any more
        # (the new callout says "no longer needs", which is fine).
        assert text.count("webrtcvad==2.0.10") <= (1 if path is EN_GETTING_STARTED else 0)
        assert "install the build tools first" not in text
        assert "install the Build Tools" not in text


def test_readme_points_to_hindi_docs():
    text = _read(README)
    assert "docs/hi/getting-started.md" in text
    assert "docs/hi/commands.md" in text


# --- Items 156/157: contribution guidelines + templates (local) -------


def test_contributing_exists_with_substance():
    assert CONTRIBUTING.is_file(), "CONTRIBUTING.md missing"
    text = _read(CONTRIBUTING)
    lines = [line for line in text.splitlines() if line.strip()]
    assert len(lines) >= 100, f"CONTRIBUTING.md too short: {len(lines)} lines"
    assert "Honesty over completeness" in text
    assert "No real personal data" in text


def test_issue_and_pr_templates_exist_with_substance():
    for path, marker in [
        (BUG_TEMPLATE, "bug"),
        (FEATURE_TEMPLATE, "feature"),
        (PR_TEMPLATE, "Honesty checklist"),
    ]:
        assert path.is_file(), f"{path.relative_to(REPO_ROOT)} missing"
        text = _read(path)
        lines = [line for line in text.splitlines() if line.strip()]
        assert len(lines) >= 10, f"{path.name} too short: {len(lines)} lines"
        assert marker.lower() in text.lower(), (
            f"{path.name} missing expected marker {marker!r}"
        )
    pr_text = _read(PR_TEMPLATE)
    assert "Rollback path" in pr_text
