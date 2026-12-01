"""Gmail send via SMTP SSL (P5 item 110).

Sending always goes through the nonce confirmation flow
(:mod:`peter.confirm`): propose -> ``yes <nonce>`` -> send. The
SMTP layer is faked; no live Gmail call is ever made.
"""

import smtplib
import time

import pytest

from peter.confirm import ConfirmationManager
from peter.gmail import GmailClient


# --- fakes --------------------------------------------------------------------

class _FakeSMTP:
    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.logged_in = None
        self.sent = []
        self.quit_called = False
        self.fail_login = False
        self.fail_send = False

    def login(self, user, password):
        if self.fail_login:
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")
        self.logged_in = (user, password)

    def send_message(self, message):
        if self.fail_send:
            raise smtplib.SMTPException("send failed")
        self.sent.append(message)

    def quit(self):
        self.quit_called = True


def _client_and_fake():
    """(GmailClient, fake SMTP instance, factory) with one shared fake."""
    holder = {}

    def factory(host, port, timeout=None):
        fake = _FakeSMTP(host, port, timeout=timeout)
        holder["fake"] = fake
        return fake

    client = GmailClient("alex@example.com", "app-password-xxxx")
    return client, holder, factory


# --- send_email -----------------------------------------------------------------

def test_send_email_success() -> None:
    client, holder, factory = _client_and_fake()
    assert client.send_email(
        "bob@example.com", "Hello", "body text",
        smtp_factory=factory) is True
    fake = holder["fake"]
    assert fake.host == "smtp.gmail.com"
    assert fake.port == 465
    assert fake.logged_in == ("alex@example.com", "app-password-xxxx")
    assert len(fake.sent) == 1
    message = fake.sent[0]
    assert message["From"] == "alex@example.com"
    assert message["To"] == "bob@example.com"
    assert message["Subject"] == "Hello"
    assert message.get_content().strip() == "body text"
    assert fake.quit_called is True


def test_send_email_uses_15s_timeout_with_default_factory(monkeypatch) -> None:
    seen = {}

    class _RecordingSMTPSSL(_FakeSMTP):
        def __init__(self, host, port, timeout=None):
            super().__init__(host, port, timeout=timeout)
            seen["host"] = host
            seen["port"] = port
            seen["timeout"] = timeout

    monkeypatch.setattr(smtplib, "SMTP_SSL", _RecordingSMTPSSL)
    client = GmailClient("alex@example.com", "app-password-xxxx")
    assert client.send_email("bob@example.com", "Hi", "x") is True
    assert seen == {"host": "smtp.gmail.com", "port": 465, "timeout": 15}


def test_send_email_login_failure_returns_false_and_quits():
    client, holder, factory = _client_and_fake()

    def failing_factory(host, port, timeout=None):
        fake = _FakeSMTP(host, port, timeout=timeout)
        fake.fail_login = True
        holder["fake"] = fake
        return fake

    assert client.send_email(
        "bob@example.com", "Hello", "body",
        smtp_factory=failing_factory) is False
    assert holder["fake"].sent == []
    assert holder["fake"].quit_called is True


def test_send_email_send_failure_returns_false():
    client, holder, factory = _client_and_fake()

    def failing_factory(host, port, timeout=None):
        fake = _FakeSMTP(host, port, timeout=timeout)
        fake.fail_send = True
        holder["fake"] = fake
        return fake

    assert client.send_email(
        "bob@example.com", "Hello", "body",
        smtp_factory=failing_factory) is False


# --- propose / confirm flow -------------------------------------------------------

def test_propose_send_returns_nonce_and_arms_manager() -> None:
    client = GmailClient("alex@example.com", "app-password-xxxx")
    manager = ConfirmationManager()
    nonce = client.propose_send(
        manager, "bob@example.com", "Hello", "body text",
        source_query="bob ko email bhejo")
    assert len(nonce) == 4 and nonce.isdigit()
    pending = manager.pending
    assert pending is not None
    assert pending.action == "gmail_send"
    assert pending.args == {"to": "bob@example.com",
                            "subject": "Hello", "body": "body text"}
    assert pending.source_query == "bob ko email bhejo"


def test_propose_send_rejects_bad_input() -> None:
    client = GmailClient("alex@example.com", "app-password-xxxx")
    manager = ConfirmationManager()
    with pytest.raises(ValueError):
        client.propose_send(manager, "not-an-address", "Hi", "body")
    with pytest.raises(ValueError):
        client.propose_send(manager, "", "Hi", "body")
    with pytest.raises(ValueError):
        client.propose_send(manager, "bob@example.com", "", "body")
    with pytest.raises(ValueError):
        client.propose_send(manager, "bob@example.com", "Hi", "   ")
    assert manager.pending is None  # nothing armed on bad input


def test_send_confirmed_sends_on_yes_nonce() -> None:
    client, holder, factory = _client_and_fake()
    manager = ConfirmationManager()
    nonce = client.propose_send(
        manager, "bob@example.com", "Hello", "body text")
    assert client.send_confirmed(
        manager, f"yes {nonce}", smtp_factory=factory) is True
    assert len(holder["fake"].sent) == 1
    assert manager.pending is None  # single-use nonce consumed


def test_send_confirmed_rejects_bare_yes_and_wrong_nonce() -> None:
    client, holder, factory = _client_and_fake()
    manager = ConfirmationManager()
    nonce = client.propose_send(
        manager, "bob@example.com", "Hello", "body text")
    assert client.send_confirmed(
        manager, "yes", smtp_factory=factory) is None
    assert "fake" not in holder  # no SMTP connection ever made
    nonce = client.propose_send(
        manager, "bob@example.com", "Hello", "body text")
    wrong = "0000" if nonce != "0000" else "9999"
    assert client.send_confirmed(
        manager, f"yes {wrong}", smtp_factory=factory) is None
    assert "fake" not in holder
    assert manager.pending is None


def test_send_confirmed_rejects_expired_proposal() -> None:
    client, holder, factory = _client_and_fake()
    manager = ConfirmationManager()
    nonce = client.propose_send(
        manager, "bob@example.com", "Hello", "body text")
    manager.pending.issued_at = time.time() - 400  # past 5-min window
    assert client.send_confirmed(
        manager, f"yes {nonce}", smtp_factory=factory) is None
    assert "fake" not in holder
    assert manager.pending is None


def test_send_confirmed_ignores_other_action_proposals() -> None:
    client, holder, factory = _client_and_fake()
    manager = ConfirmationManager()
    nonce = manager.propose("delete_everything", {})
    assert client.send_confirmed(
        manager, f"yes {nonce}", smtp_factory=factory) is None
    assert "fake" not in holder


def test_send_confirmed_reports_failed_send():
    client, holder, factory = _client_and_fake()
    manager = ConfirmationManager()
    nonce = client.propose_send(
        manager, "bob@example.com", "Hello", "body text")

    def failing_factory(host, port, timeout=None):
        fake = _FakeSMTP(host, port, timeout=timeout)
        fake.fail_login = True
        holder["fake"] = fake
        return fake

    assert client.send_confirmed(
        manager, f"yes {nonce}", smtp_factory=failing_factory) is False
