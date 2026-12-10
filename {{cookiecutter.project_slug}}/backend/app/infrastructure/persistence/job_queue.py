"""Postgres lease queue: FOR UPDATE SKIP LOCKED claim, lease timeout, max attempts.

Broker-less worker pattern: the API enqueues, workers claim atomically — a racing
worker's claim matches zero rows and moves on. Expired leases (crashed worker) are
reclaimed automatically. Postgres-only SQL; the InMemory twin backs tests.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.domain.models import Job, JobStatus
from app.domain.states import InvalidTransitionError

_CLAIM_SQL = text(
    """
    SELECT id FROM jobs
    WHERE status = 'queued' OR (status = 'leased' AND lease_until < now())
    ORDER BY id
    FOR UPDATE SKIP LOCKED
    LIMIT 1
    """
)


class PostgresJobQueue:
    def __init__(self, engine: Engine, lease_seconds: int, max_attempts: int) -> None:
        self._engine = engine
        self._lease_seconds = lease_seconds
        self._max_attempts = max_attempts

    def enqueue(self, kind: str, payload: str) -> Job:
        with self._engine.begin() as conn:
            job_id = conn.execute(
                text(
                    "INSERT INTO jobs (kind, payload, status, attempts)"
                    " VALUES (:kind, :payload, 'queued', 0) RETURNING id"
                ),
                {"kind": kind, "payload": payload},
            ).scalar_one()
        return Job(
            id=job_id, kind=kind, payload=payload, status=JobStatus.QUEUED, attempts=0, lease_until=None
        )

    def claim(self) -> Job | None:
        with self._engine.begin() as conn:
            row = conn.execute(_CLAIM_SQL).first()
            if row is None:
                return None
            claimed = conn.execute(
                text(
                    "UPDATE jobs SET status = 'leased', attempts = attempts + 1,"
                    " lease_until = now() + make_interval(secs => :lease)"
                    " WHERE id = :id RETURNING id, kind, payload, status, attempts, lease_until"
                ),
                {"id": row.id, "lease": self._lease_seconds},
            ).one()
        return Job(
            id=claimed.id,
            kind=claimed.kind,
            payload=claimed.payload,
            status=JobStatus(claimed.status),
            attempts=claimed.attempts,
            lease_until=claimed.lease_until,
        )

    def complete(self, job_id: int) -> None:
        with self._engine.begin() as conn:
            done = conn.execute(
                text(
                    "UPDATE jobs SET status = 'done', lease_until = NULL"
                    " WHERE id = :id AND status = 'leased' RETURNING id"
                ),
                {"id": job_id},
            ).first()
        if done is None:
            raise InvalidTransitionError(f"job {job_id} is not leased: cannot complete")

    def fail(self, job_id: int) -> None:
        """Re-queue for retry, or mark failed once max attempts is reached."""
        with self._engine.begin() as conn:
            done = conn.execute(
                text(
                    "UPDATE jobs SET"
                    " status = CASE WHEN attempts >= :max THEN 'failed' ELSE 'queued' END,"
                    " lease_until = NULL"
                    " WHERE id = :id AND status = 'leased' RETURNING id"
                ),
                {"id": job_id, "max": self._max_attempts},
            ).first()
        if done is None:
            raise InvalidTransitionError(f"job {job_id} is not leased: cannot fail")


class InMemoryJobQueue:
    """Test/offline twin. Single-process only; moves go through the same guarded
    transitions (`Job.lease/complete/fail`) as the table in `app.domain.models`."""

    def __init__(self, lease_seconds: int = 300, max_attempts: int = 3) -> None:
        self._jobs: dict[int, Job] = {}
        self._next_id = 1
        self._lease_seconds = lease_seconds
        self._max_attempts = max_attempts

    def enqueue(self, kind: str, payload: str) -> Job:
        job = Job(
            id=self._next_id,
            kind=kind,
            payload=payload,
            status=JobStatus.QUEUED,
            attempts=0,
            lease_until=None,
        )
        self._jobs[self._next_id] = job
        self._next_id += 1
        return job

    def claim(self) -> Job | None:
        now = datetime.now(UTC)
        for job in sorted(self._jobs.values(), key=lambda j: j.id or 0):
            expired = (
                job.status == JobStatus.LEASED
                and job.lease_until is not None
                and job.lease_until < now
            )
            if job.status == JobStatus.QUEUED or expired:
                claimed, _ = job.lease(now + timedelta(seconds=self._lease_seconds))
                self._jobs[claimed.id] = claimed  # type: ignore[index]
                return claimed
        return None

    def complete(self, job_id: int) -> None:
        self._jobs[job_id], _ = self._jobs[job_id].complete()

    def fail(self, job_id: int) -> None:
        self._jobs[job_id], _ = self._jobs[job_id].fail(self._max_attempts)
