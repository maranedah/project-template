"""Domain models: frozen dataclasses, no framework imports (lint-enforced)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from app.domain.states import Transition, TransitionTable


class ValidationError(ValueError):
    """Raised by use cases on invalid input; the API maps it to HTTP 422."""


@dataclass(frozen=True)
class Item:
    """Every datum carries a `source`: file:<path> | api:<name> | url:<addr> | manual:<who>."""

    id: int | None
    name: str
    source: str
    created_at: datetime


class JobStatus(StrEnum):
    QUEUED = "queued"
    LEASED = "leased"
    DONE = "done"
    FAILED = "failed"


# Lifecycle: queued -> leased -> done | failed | queued (retry); leased -> leased is the
# reclaim of an expired lease (crashed worker). done and failed are terminal.
JOB_TRANSITIONS = TransitionTable(
    "job",
    JobStatus,
    {
        JobStatus.QUEUED: [JobStatus.LEASED],
        JobStatus.LEASED: [JobStatus.DONE, JobStatus.FAILED, JobStatus.QUEUED, JobStatus.LEASED],
        JobStatus.DONE: [],
        JobStatus.FAILED: [],
    },
)


@dataclass(frozen=True)
class Job:
    """Lease-queue job. Each move is a method that guards the transition and returns the
    new job plus the `Transition` record."""

    id: int | None
    kind: str
    payload: str
    status: JobStatus
    attempts: int
    lease_until: datetime | None

    def lease(self, until: datetime) -> tuple[Job, Transition]:
        move = JOB_TRANSITIONS.transition(self.status, JobStatus.LEASED, action="lease")
        job = replace(self, status=JobStatus.LEASED, attempts=self.attempts + 1, lease_until=until)
        return job, move

    def complete(self) -> tuple[Job, Transition]:
        move = JOB_TRANSITIONS.transition(self.status, JobStatus.DONE, action="complete")
        return replace(self, status=JobStatus.DONE, lease_until=None), move

    def fail(self, max_attempts: int) -> tuple[Job, Transition]:
        """Re-queue for retry, or fail for good once `max_attempts` is reached."""
        exhausted = self.attempts >= max_attempts
        target = JobStatus.FAILED if exhausted else JobStatus.QUEUED
        move = JOB_TRANSITIONS.transition(
            self.status, target, action="fail" if exhausted else "requeue"
        )
        return replace(self, status=target, lease_until=None), move
