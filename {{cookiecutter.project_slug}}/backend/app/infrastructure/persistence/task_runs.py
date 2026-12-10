"""Task run adapters: Postgres table `task_runs` (migration 0003) and in-memory twin."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    Text,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine, Row

from app.domain.pagination import Page, PageParams
from app.domain.task_runs import TaskRun, TaskRunStatus

metadata = MetaData()

task_runs_table = Table(
    "task_runs",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("task", String(80), nullable=False),
    Column("cadence", String(10), nullable=False),
    Column("trigger", String(20), nullable=False),
    Column("status", String(20), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("result", JSONB, nullable=False),
    Column("error", Text),
)


def _run(row: Row[Any]) -> TaskRun:
    return TaskRun(
        id=row.id,
        task=row.task,
        cadence=row.cadence,
        trigger=row.trigger,
        status=TaskRunStatus(row.status),
        started_at=row.started_at,
        finished_at=row.finished_at,
        result=row.result or {},
        error=row.error,
    )


class SqlTaskRunRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, run: TaskRun) -> TaskRun:
        with self._engine.begin() as conn:
            new_id = conn.execute(
                insert(task_runs_table)
                .values(
                    task=run.task,
                    cadence=run.cadence,
                    trigger=run.trigger,
                    status=run.status.value,
                    started_at=run.started_at,
                    finished_at=run.finished_at,
                    result=run.result,
                    error=run.error,
                )
                .returning(task_runs_table.c.id)
            ).scalar_one()
        return replace(run, id=new_id)

    def update(self, run: TaskRun) -> None:
        t = task_runs_table
        with self._engine.begin() as conn:
            conn.execute(
                update(t)
                .where(t.c.id == run.id)
                .values(
                    status=run.status.value,
                    finished_at=run.finished_at,
                    result=run.result,
                    error=run.error,
                )
            )

    def last(self, task: str) -> TaskRun | None:
        t = task_runs_table
        with self._engine.connect() as conn:
            row = conn.execute(
                select(t).where(t.c.task == task).order_by(t.c.started_at.desc(), t.c.id.desc())
            ).first()
        return _run(row) if row else None

    def list(
        self, params: PageParams, *, task: str | None = None, status: TaskRunStatus | None = None
    ) -> Page[TaskRun]:
        t = task_runs_table
        conditions = []
        if task is not None:
            conditions.append(t.c.task == task)
        if status is not None:
            conditions.append(t.c.status == status.value)
        with self._engine.connect() as conn:
            total = conn.execute(
                select(func.count()).select_from(t).where(*conditions)
            ).scalar_one()
            rows = conn.execute(
                select(t)
                .where(*conditions)
                .order_by(t.c.started_at.desc(), t.c.id.desc())
                .limit(params.page_size)
                .offset(params.offset)
            ).all()
        return Page([_run(r) for r in rows], total, params.page, params.page_size)

    def prune_before(self, cutoff: datetime) -> int:
        t = task_runs_table
        with self._engine.begin() as conn:
            result = conn.execute(
                delete(t).where(t.c.started_at < cutoff, t.c.status != TaskRunStatus.RUNNING.value)
            )
        return result.rowcount


class InMemoryTaskRunRepository:
    def __init__(self) -> None:
        self._runs: dict[int, TaskRun] = {}

    def add(self, run: TaskRun) -> TaskRun:
        stored = replace(run, id=len(self._runs) + 1)
        self._runs[stored.id] = stored  # type: ignore[index]
        return stored

    def update(self, run: TaskRun) -> None:
        self._runs[run.id] = run  # type: ignore[index]

    def _newest_first(self) -> list[TaskRun]:
        return sorted(self._runs.values(), key=lambda r: (r.started_at, r.id or 0), reverse=True)

    def last(self, task: str) -> TaskRun | None:
        return next((r for r in self._newest_first() if r.task == task), None)

    def list(
        self, params: PageParams, *, task: str | None = None, status: TaskRunStatus | None = None
    ) -> Page[TaskRun]:
        runs = [
            r
            for r in self._newest_first()
            if (task is None or r.task == task) and (status is None or r.status == status)
        ]
        return Page.from_list(runs, params)

    def prune_before(self, cutoff: datetime) -> int:
        doomed = [
            i
            for i, r in self._runs.items()
            if r.started_at < cutoff and r.status != TaskRunStatus.RUNNING
        ]
        for i in doomed:
            del self._runs[i]
        return len(doomed)
