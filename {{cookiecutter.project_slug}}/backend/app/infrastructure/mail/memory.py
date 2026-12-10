"""In-memory twin of the mail adapters, for tests."""

from __future__ import annotations

from app.domain.errors import ConnectorError
from app.domain.mail import MailMessage


class InMemoryMailer:
    def __init__(self) -> None:
        self.sent: list[MailMessage] = []
        self.fail_next = 0  # the next N sends raise ConnectorError

    def send(self, message: MailMessage) -> None:
        if self.fail_next > 0:
            self.fail_next -= 1
            raise ConnectorError("memory mailer: simulated failure")
        self.sent.append(message)
