"""PostgresJobQueue against Postgres: SKIP LOCKED claim, lease expiry, attempts, guards."""

from __future__ import annotations

import pytest
import sqlalchemy as sa

from app.domain.models import JobStatus
from app.domain.states import InvalidTransitionError
from app.infrastructure.persistence.job_queue import PostgresJobQueue

pytestmark = pytest.mark.integration


@pytest.fixture
def queue(engine: sa.Engine) -> PostgresJobQueue:
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM jobs"))
    return PostgresJobQueue(engine, lease_seconds=300, max_attempts=2)


def test_claim_leases_once(queue: PostgresJobQueue) -> None:
    queue.enqueue("noop", "{}")
    job = queue.claim()
    assert job and job.status == JobStatus.LEASED and job.attempts == 1
    assert queue.claim() is None


def test_concurrent_claims_never_return_the_same_job(
    queue: PostgresJobQueue, engine: sa.Engine
) -> None:
    first, second = queue.enqueue("noop", "1"), queue.enqueue("noop", "2")
    other = PostgresJobQueue(engine, 300, 2)
    a, b = queue.claim(), other.claim()
    assert a and b and {a.id, b.id} == {first.id, second.id}


def test_expired_lease_is_reclaimed(queue: PostgresJobQueue, engine: sa.Engine) -> None:
    queue.enqueue("noop", "{}")
    job = queue.claim()
    assert job
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE jobs SET lease_until = now() - interval '1 second'"))
    again = queue.claim()
    assert again and again.id == job.id and again.attempts == 2


def test_fail_requeues_then_fails_for_good(queue: PostgresJobQueue, engine: sa.Engine) -> None:
    job = queue.enqueue("noop", "{}")
    queue.claim()
    queue.fail(job.id)  # type: ignore[arg-type]
    assert queue.claim() is not None  # attempt 2
    queue.fail(job.id)  # type: ignore[arg-type]
    assert queue.claim() is None
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT status FROM jobs")).scalar_one() == "failed"


def test_complete_requires_a_lease(queue: PostgresJobQueue) -> None:
    job = queue.enqueue("noop", "{}")
    with pytest.raises(InvalidTransitionError):
        queue.complete(job.id)  # type: ignore[arg-type]
