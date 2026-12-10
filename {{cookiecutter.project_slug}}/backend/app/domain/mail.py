"""Outbound mail: the message type, the `Mailer` port and the outbox (stored mail with
retries). Pure domain: no smtplib/httpx/sqlalchemy. Adapters live in
app.infrastructure.mail and raise `ConnectorError` when a send fails."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from app.domain.models import ValidationError

MAX_ATTEMPTS = 4  # automatic send attempts before an outbox entry becomes EXHAUSTED
# Wait before attempt 2, 3, 4…: a throttling relay gets time to recover (last value repeats).
RETRY_BACKOFF_SECONDS: tuple[int, ...] = (60, 300, 900)


@dataclass(frozen=True, slots=True)
class Attachment:
    filename: str
    content: bytes
    media_type: str = "application/octet-stream"


@dataclass(frozen=True, slots=True)
class MailMessage:
    """One outbound message. `html` is an optional alternative to `text`."""

    to: tuple[str, ...]
    subject: str
    text: str
    html: str | None = None
    cc: tuple[str, ...] = ()
    attachments: tuple[Attachment, ...] = ()
    headers: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not self.to or not all(_is_address(a) for a in (*self.to, *self.cc)):
            raise ValidationError("Mail needs at least one valid recipient address.")
        if not self.subject.strip():
            raise ValidationError("Mail needs a subject.")
        if "\n" in self.subject or "\r" in self.subject:
            raise ValidationError("Mail subject must be a single line.")
        for name, value in self.headers:
            if any(c in name + value for c in "\r\n"):
                raise ValidationError("Mail headers must be single lines.")


def _is_address(value: str) -> bool:
    return bool(value) and "@" in value and not any(c in value for c in "\r\n, <>")


REDACTED_BODY = "[contenido omitido: el mensaje contenía un enlace de un solo uso]"


def redact_message(message: MailMessage) -> MailMessage:
    """Same envelope and subject, body and attachments replaced by a placeholder."""
    return MailMessage(
        to=message.to, subject=message.subject, text=REDACTED_BODY, cc=message.cc, headers=message.headers
    )


class Mailer(Protocol):
    def send(self, message: MailMessage) -> None:
        """Deliver (hand to the relay/API) or raise `ConnectorError`."""
        ...


class OutboxStatus(StrEnum):
    PENDING = "pending"  # waiting for its first or next attempt
    SENDING = "sending"  # claimed by a flush (leased; a crashed flush's lease expires)
    SENT = "sent"
    FAILED = "failed"  # last attempt failed, will be retried
    EXHAUSTED = "exhausted"  # MAX_ATTEMPTS failed: only a manual requeue brings it back


@dataclass(slots=True)
class OutboxEntry:
    id: int
    message: MailMessage
    status: OutboxStatus = OutboxStatus.PENDING
    attempts: int = 0
    last_error: str | None = None
    created_at: datetime | None = None
    sent_at: datetime | None = None
    sensitive: bool = False  # body is replaced by a placeholder once the mail is SENT


class MailOutbox(Protocol):
    def add(self, message: MailMessage, *, sensitive: bool = False) -> OutboxEntry:
        """`sensitive`: the body holds a secret (a one-time link); `mark_sent` redacts it."""
        ...

    def claim(self, limit: int, lease_seconds: int) -> list[OutboxEntry]:
        """Atomically take up to `limit` entries that are PENDING, FAILED and past their
        retry time, or SENDING with an expired lease; mark them SENDING, count the attempt."""
        ...

    def mark_sent(self, entry_id: int) -> None: ...

    def mark_failed(
        self, entry_id: int, error: str, *, exhausted: bool, retry_after_seconds: int = 0
    ) -> None:
        """FAILED entries are not claimed again before `retry_after_seconds`."""
        ...

    def requeue(self, entry_id: int) -> None:
        """Manual retry of a FAILED/EXHAUSTED entry: back to PENDING, attempts reset."""
        ...

    def get(self, entry_id: int) -> OutboxEntry | None: ...
