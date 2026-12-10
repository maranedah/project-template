"""Periodic task runs: one row per execution, so a task's history and last result are
persisted state, never process memory (golden rule 6)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from app.domain.pagination import Page, PageParams
from app.domain.states import Transition, TransitionTable


class TaskRunStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


TASK_RUN_TRANSITIONS = TransitionTable(
    "task run",
    TaskRunStatus,
    {
        TaskRunStatus.RUNNING: [TaskRunStatus.COMPLETED, TaskRunStatus.FAILED],
        TaskRunStatus.COMPLETED: [],
        TaskRunStatus.FAILED: [],
    },
)


@dataclass(frozen=True, slots=True)
class TaskRun:
    id: int | None
    task: str
    cadence: str
    trigger: str  # "http" (Cloud Scheduler) | "local" (in-process scheduler) | "manual"
    status: TaskRunStatus
    started_at: datetime
    finished_at: datetime | None = None
    result: dict[str, object] = field(default_factory=dict)
    error: str | None = None

    def complete(self, now: datetime, result: dict[str, object]) -> tuple[TaskRun, Transition]:
        move = TASK_RUN_TRANSITIONS.transition(
            self.status, TaskRunStatus.COMPLETED, action="complete"
        )
        return replace(self, status=TaskRunStatus.COMPLETED, finished_at=now, result=result), move

    def fail(self, now: datetime, error: str) -> tuple[TaskRun, Transition]:
        move = TASK_RUN_TRANSITIONS.transition(
            self.status, TaskRunStatus.FAILED, action="fail", reason=error[:500]
        )
        return replace(self, status=TaskRunStatus.FAILED, finished_at=now, error=error[:2000]), move


class TaskRunRepository(Protocol):
    def add(self, run: TaskRun) -> TaskRun:
        """Insert a new run; returns it with its id."""
        ...

    def update(self, run: TaskRun) -> None: ...

    def last(self, task: str) -> TaskRun | None: ...

    def list(
        self, params: PageParams, *, task: str | None = None, status: TaskRunStatus | None = None
    ) -> Page[TaskRun]:
        """Newest first."""
        ...

    def prune_before(self, cutoff: datetime) -> int:
        """Delete finished runs started before `cutoff`; returns how many."""
        ...
