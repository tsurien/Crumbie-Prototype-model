"""Outgoing mail behind a small interface (DECISIONS.md D-11).

Development sends through Mailpit (SMTP, no auth). Tests use MemoryMailer.
Step 13 moves sending to an outbound queue processed by the worker.
"""

import logging
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage as MimeMessage
from functools import lru_cache
from typing import Protocol

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str


class MailDeliveryError(RuntimeError):
    pass


class Mailer(Protocol):
    def send(self, message: EmailMessage) -> None: ...


class SmtpMailer:
    def __init__(self, settings: Settings) -> None:
        self._host = settings.smtp_host
        self._port = settings.smtp_port
        self._timeout = settings.smtp_timeout_seconds
        self._sender = settings.mail_from
        self._username = settings.smtp_username
        self._password = (
            settings.smtp_password.get_secret_value() if settings.smtp_password else None
        )
        self._starttls = settings.smtp_starttls
        self._ssl = settings.smtp_ssl

    def send(self, message: EmailMessage) -> None:
        mime = MimeMessage()
        mime["From"] = self._sender
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime.set_content(message.text)
        try:
            context = ssl.create_default_context()
            if self._ssl:
                connection = smtplib.SMTP_SSL(
                    self._host, self._port, timeout=self._timeout, context=context
                )
            else:
                connection = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
            with connection as smtp:
                if self._starttls:
                    smtp.starttls(context=context)
                if self._username and self._password:
                    smtp.login(self._username, self._password)
                smtp.send_message(mime)
        except (OSError, smtplib.SMTPException) as exc:
            # Recipient address is redacted by the logging filter.
            logger.warning("mail delivery failed", extra={"error": type(exc).__name__})
            raise MailDeliveryError(type(exc).__name__) from exc


@dataclass
class MemoryMailer:
    outbox: list[EmailMessage] = field(default_factory=list)

    def send(self, message: EmailMessage) -> None:
        self.outbox.append(message)


@lru_cache
def get_mailer() -> Mailer:
    """FastAPI dependency."""
    settings = get_settings()
    if settings.mail_backend == "memory":
        return MemoryMailer()
    return SmtpMailer(settings)
