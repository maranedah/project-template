"""Mail use cases. Features call `enqueue` inside their own flow (the message is stored
first, so a crash or a relay outage never loses it) and a periodic task calls `flush`."""

from __future__ import annotations

import logging
from contextlib import nullcontext
from dataclasses import dataclass

from app.domain.errors import DomainError, NotFoundError
from app.domain.mail import (
    MAX_ATTEMPTS,
    RETRY_BACKOFF_SECONDS,
    Mailer,
    MailMessage,
    MailOutbox,
    OutboxEntry,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class FlushResult:
    sent: int = 0
    failed: int = 0  # will be retried by a later flush
    exhausted: int = 0  # out of attempts


class MailService:
    def __init__(
        self,
        mailer: Mailer,
        outbox: MailOutbox,
        *,
        max_attempts: int = MAX_ATTEMPTS,
        lease_seconds: int = 300,
    ) -> None:
        self._mailer = mailer
        self._outbox = outbox
        self._max_attempts = max_attempts
        self._lease_seconds = lease_seconds

    def enqueue(self, message: MailMessage, *, sensitive: bool = False) -> int:
        """Store the message for the next `flush`; returns the outbox id. `sensitive=True`
        (one-time links, codes): the body is replaced by a placeholder once it is sent."""
        return self._outbox.add(message, sensitive=sensitive).id

    def flush(self, limit: int = 50) -> FlushResult:
        """Send what is waiting. One bad message never stops the rest."""
        entries = self._outbox.claim(limit, self._lease_seconds)
        if not entries:
            return FlushResult()
        # One connection for the whole batch when the mailer supports it (SMTP): a flush of
        # 50 mails is 1 session, not 50 (relays throttle new connections; NAT ports too).
        batch = getattr(self._mailer, "batch", None)
        with batch() if callable(batch) else nullcontext():
            return self._send_all(entries)

    def _send_all(self, entries: list[OutboxEntry]) -> FlushResult:
        sent = failed = exhausted = 0
        for entry in entries:
            try:
                self._mailer.send(entry.message)
            except Exception as exc:  # noqa: BLE001 — any error must release the entry
                # A non-domain error (bad address, bug) would otherwise leave the entry in
                # `sending` until its lease expires; record it like any failed attempt.
                code = exc.code if isinstance(exc, DomainError) else type(exc).__name__
                is_last = entry.attempts >= self._max_attempts
                delay = RETRY_BACKOFF_SECONDS[min(entry.attempts, len(RETRY_BACKOFF_SECONDS)) - 1]
                self._outbox.mark_failed(
                    entry.id, f"{code}: {exc}"[:500], exhausted=is_last, retry_after_seconds=delay
                )
                log.warning("mail %s attempt %s failed: %s", entry.id, entry.attempts, code)
                exhausted, failed = (exhausted + 1, failed) if is_last else (exhausted, failed + 1)
            else:
                self._outbox.mark_sent(entry.id)
                sent += 1
        return FlushResult(sent, failed, exhausted)

    def retry(self, entry_id: int) -> None:
        """Manual retry of a failed or exhausted entry."""
        if self._outbox.get(entry_id) is None:
            raise NotFoundError("Correo no encontrado")
        self._outbox.requeue(entry_id)
