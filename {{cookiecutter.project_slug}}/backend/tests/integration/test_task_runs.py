"""SqlTaskRunRepository and the runner against Postgres."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa

from app.domain.clock import FixedClock
from app.domain.pagination import PageParams
from app.domain.task_runs import TaskRunStatus
from app.infrastructure.persistence.task_runs import SqlTaskRunRepository
from app.periodic import Cadence, PeriodicRegistry, TaskRunner

pytestmark = pytest.mark.integration

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)


@pytest.fixture
def runs(engine: sa.Engine) -> SqlTaskRunRepository:
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM task_runs"))
    return SqlTaskRunRepository(engine)


def test_runner_records_completed_and_failed(runs: SqlTaskRunRepository) -> None:
    registry = PeriodicRegistry()
    registry.register("ok", Cadence.HOURLY, lambda: {"n": 3})
    registry.register("boom", Cadence.HOURLY, lambda: 1 / 0)
    results = TaskRunner(registry, runs, FixedClock(NOW)).run_cadence(Cadence.HOURLY, "manual")
    assert [r.status for r in results] == [TaskRunStatus.COMPLETED, TaskRunStatus.FAILED]
    ok, boom = runs.last("ok"), runs.last("boom")
    assert ok and ok.result == {"n": 3} and ok.finished_at == NOW
    assert boom and boom.error and "ZeroDivisionError" in boom.error


def test_list_filters_and_prune(runs: SqlTaskRunRepository) -> None:
    registry = PeriodicRegistry()
    registry.register("a", Cadence.DAILY, lambda: None)
    clock = FixedClock(NOW)
    runner = TaskRunner(registry, runs, clock)
    runner.run_cadence(Cadence.DAILY, "http")
    clock.advance(timedelta(days=100))
    runner.run_cadence(Cadence.DAILY, "http")
    assert runs.list(PageParams(), task="a", status=TaskRunStatus.COMPLETED).total == 2
    assert runs.prune_before(clock.now() - timedelta(days=90)) == 1
    assert runs.list(PageParams()).total == 1


def test_status_check_constraint(engine: sa.Engine) -> None:
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO task_runs (task, cadence, trigger, status, started_at)"
                " VALUES ('x', '1d', 'manual', 'bogus', now())"
            )
        )
