"""Outbox adapters: Postgres (migration 0005) and the in-memory twin.

`claim` mirrors the job queue: FOR UPDATE SKIP LOCKED + a lease, so two flushes never send
the same row and a crashed flush's rows come back after the lease. On a FAILED row
`lease_until` means "not before": the retry backoff. Every mark_* is its own
transaction, so one mail's outcome never rolls back another's."""

from __future__ import annotations

import base64
import itertools
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.engine import Engine, Row

from app.domain.mail import Attachment, MailMessage, OutboxEntry, OutboxStatus, redact_message

_CLAIM_SQL = text(
    """
    UPDATE mail_outbox SET status = 'sending', attempts = attempts + 1,
           lease_until = now() + make_interval(secs => :lease)
    WHERE id IN (
        SELECT id FROM mail_outbox
        WHERE status = 'pending'
           OR (status = 'failed' AND (lease_until IS NULL OR lease_until <= now()))
           OR (status = 'sending' AND lease_until < now())
        ORDER BY id FOR UPDATE SKIP LOCKED LIMIT :limit
    )
    RETURNING id, payload, status, attempts, last_error, created_at, sent_at, sensitive
    """
)
_COLUMNS = "id, payload, status, attempts, last_error, created_at, sent_at, sensitive"


def encode_message(message: MailMessage) -> str:
    return json.dumps(
        {
            "to": message.to,
            "cc": message.cc,
            "subject": message.subject,
            "text": message.text,
            "html": message.html,
            "headers": message.headers,
            "attachments": [
                [a.filename, a.media_type, base64.b64encode(a.content).decode("ascii")]
                for a in message.attachments
            ],
        }
    )


def decode_message(payload: str) -> MailMessage:
    data = json.loads(payload)
    return MailMessage(
        to=tuple(data["to"]),
        cc=tuple(data["cc"]),
        subject=data["subject"],
        text=data["text"],
        html=data["html"],
        headers=tuple((n, v) for n, v in data["headers"]),
        attachments=tuple(
            Attachment(name, base64.b64decode(blob), media) for name, media, blob in data["attachments"]
        ),
    )


def _entry(row: Row) -> OutboxEntry:
    return OutboxEntry(
        id=row.id,
        message=decode_message(row.payload),
        status=OutboxStatus(row.status),
        attempts=row.attempts,
        last_error=row.last_error,
        created_at=row.created_at,
        sent_at=row.sent_at,
        sensitive=row.sensitive,
    )


class SqlMailOutbox:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, message: MailMessage, *, sensitive: bool = False) -> OutboxEntry:
        with self._engine.begin() as conn:
            row = conn.execute(
                text(
                    "INSERT INTO mail_outbox (to_addrs, subject, payload, sensitive)"
                    f" VALUES (:to, :s, :p, :x) RETURNING {_COLUMNS}"
                ),
                {"to": ", ".join(message.to), "s": message.subject, "p": encode_message(message),
                 "x": sensitive},
            ).one()
        return _entry(row)

    def claim(self, limit: int, lease_seconds: int) -> list[OutboxEntry]:
        with self._engine.begin() as conn:
            rows = conn.execute(_CLAIM_SQL, {"limit": limit, "lease": lease_seconds}).all()
        return [_entry(r) for r in sorted(rows, key=lambda r: r.id)]

    def mark_sent(self, entry_id: int) -> None:
        with self._engine.begin() as conn:
            row = conn.execute(
                text("SELECT payload, sensitive FROM mail_outbox WHERE id = :id FOR UPDATE"),
                {"id": entry_id},
            ).first()
            redacted = (
                encode_message(redact_message(decode_message(row.payload)))
                if row and row.sensitive
                else None
            )
            conn.execute(
                text(
                    "UPDATE mail_outbox SET status = 'sent', sent_at = now(), last_error = NULL,"
                    " lease_until = NULL, payload = COALESCE(:redacted, payload) WHERE id = :id"
                ),
                {"id": entry_id, "redacted": redacted},
            )

    def mark_failed(
        self, entry_id: int, error: str, *, exhausted: bool, retry_after_seconds: int = 0
    ) -> None:
        if exhausted:
            self._update("status = 'exhausted', last_error = :err, lease_until = NULL", entry_id, err=error)
            return
        self._update(
            "status = 'failed', last_error = :err,"
            " lease_until = now() + make_interval(secs => CAST(:delay AS integer))",
            entry_id, err=error, delay=str(retry_after_seconds),
        )  # fmt: skip

    def requeue(self, entry_id: int) -> None:
        self._update("status = 'pending', attempts = 0, lease_until = NULL", entry_id)

    def get(self, entry_id: int) -> OutboxEntry | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(f"SELECT {_COLUMNS} FROM mail_outbox WHERE id = :id"), {"id": entry_id}
            ).first()
        return _entry(row) if row else None

    def _update(self, assignments: str, entry_id: int, **params: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(f"UPDATE mail_outbox SET {assignments} WHERE id = :id"),
                {"id": entry_id, **params},
            )


class InMemoryMailOutbox:
    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._entries: dict[int, OutboxEntry] = {}
        self._ids = itertools.count(1)
        self._now = now
        self._retry_at: dict[int, datetime] = {}

    def add(self, message: MailMessage, *, sensitive: bool = False) -> OutboxEntry:
        entry = OutboxEntry(next(self._ids), message, created_at=datetime.now(UTC), sensitive=sensitive)
        self._entries[entry.id] = entry
        return entry

    def claim(self, limit: int, lease_seconds: int) -> list[OutboxEntry]:
        now = self._now()
        due = [
            e for e in self._entries.values()
            if e.status is OutboxStatus.PENDING
            or (e.status is OutboxStatus.FAILED and self._retry_at.get(e.id, now) <= now)
        ][:limit]  # fmt: skip
        for entry in due:
            entry.status = OutboxStatus.SENDING
            entry.attempts += 1
        return list(due)

    def mark_sent(self, entry_id: int) -> None:
        entry = self._entries[entry_id]
        entry.status, entry.last_error, entry.sent_at = OutboxStatus.SENT, None, datetime.now(UTC)
        if entry.sensitive:
            entry.message = redact_message(entry.message)

    def mark_failed(
        self, entry_id: int, error: str, *, exhausted: bool, retry_after_seconds: int = 0
    ) -> None:
        entry = self._entries[entry_id]
        entry.status = OutboxStatus.EXHAUSTED if exhausted else OutboxStatus.FAILED
        entry.last_error = error
        self._retry_at[entry_id] = self._now() + timedelta(seconds=retry_after_seconds)

    def requeue(self, entry_id: int) -> None:
        entry = self._entries[entry_id]
        entry.status, entry.attempts = OutboxStatus.PENDING, 0
        self._retry_at.pop(entry_id, None)

    def get(self, entry_id: int) -> OutboxEntry | None:
        return self._entries.get(entry_id)
