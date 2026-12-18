"""Encrypted SMTP configuration and transport tests."""

from unittest.mock import MagicMock

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.core.mail import EmailMessage, SmtpMailer


def test_smtp_starttls_authentication_precedes_send(monkeypatch: pytest.MonkeyPatch):
    client = MagicMock()
    client.__enter__.return_value = client
    factory = MagicMock(return_value=client)
    monkeypatch.setattr("app.core.mail.smtplib.SMTP", factory)
    settings = Settings(
        _env_file=None,
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="sender@example.com",
        smtp_password=SecretStr("temporary-test-password"),
        smtp_starttls=True,
    )
    SmtpMailer(settings).send(EmailMessage(to="recipient@example.com", subject="test", text="test"))
    factory.assert_called_once()
    client.starttls.assert_called_once()
    client.login.assert_called_once_with("sender@example.com", "temporary-test-password")
    client.send_message.assert_called_once()
    names = [call[0] for call in client.method_calls]
    assert names.index("starttls") < names.index("login") < names.index("send_message")


def test_smtp_credentials_require_encryption():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            smtp_username="sender@example.com",
            smtp_password=SecretStr("temporary-test-password"),
        )
    with pytest.raises(ValidationError):
        Settings(_env_file=None, smtp_ssl=True, smtp_starttls=True)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, smtp_username="sender@example.com", smtp_starttls=True)
