"""Periodic tasks: a registry, a runner that records every run, a local scheduler.

Two ways to fire the same tasks:

* Cloud (Cloud Scheduler, one job per cadence): `POST /tasks/periodic/{cadence}` with
  `Authorization: Bearer $APP_TASKS_TOKEN` runs every task of that cadence.
  Keep `APP_SCHEDULER_ENABLED=false` there, so replicas never schedule themselves.
* Local (docker compose): `APP_SCHEDULER_ENABLED=true` starts a thread in the API process
  that runs each task when its cadence elapses.

Both go through `TaskRunner`, which writes a `task_runs` row per execution (running ->
completed | failed), so what ran, when and how it ended survives restarts. A failing task
never stops the others.

Registering a task is one line, from the composition root:

    registry.register("flush_mail_outbox", Cadence.EVERY_MINUTE, outbox.flush)

A handler takes no arguments (close over what it needs) and returns an optional dict
stored as the run's result (counts, ids).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import StrEnum

from app.domain.clock import Clock
from app.domain.task_runs import TaskRun, TaskRunRepository, TaskRunStatus

log = logging.getLogger(__name__)

Handler = Callable[[], Mapping[str, object] | None]


class Cadence(StrEnum):
    EVERY_MINUTE = "1m"
    EVERY_5_MINUTES = "5m"
    EVERY_15_MINUTES = "15m"
    HOURLY = "1h"
    DAILY = "1d"

    @property
    def seconds(self) -> int:
        return _SECONDS[self]


_SECONDS = {
    Cadence.EVERY_MINUTE: 60,
    Cadence.EVERY_5_MINUTES: 300,
    Cadence.EVERY_15_MINUTES: 900,
    Cadence.HOURLY: 3600,
    Cadence.DAILY: 86400,
}


@dataclass(frozen=True, slots=True)
class PeriodicTask:
    name: str
    cadence: Cadence
    handler: Handler


class PeriodicRegistry:
    def __init__(self) -> None:
        self._tasks: dict[str, PeriodicTask] = {}

    def register(self, name: str, cadence: Cadence, handler: Handler) -> None:
        if name in self._tasks:
            raise ValueError(f"periodic task {name!r} is already registered")
        self._tasks[name] = PeriodicTask(name, cadence, handler)

    def tasks(self) -> list[PeriodicTask]:
        return list(self._tasks.values())

    def for_cadence(self, cadence: Cadence) -> list[PeriodicTask]:
        return [t for t in self._tasks.values() if t.cadence == cadence]

    def cadences(self) -> list[Cadence]:
        """Cadences in use: one Cloud Scheduler job each."""
        return sorted({t.cadence for t in self._tasks.values()}, key=lambda c: c.seconds)


class TaskRunner:
    def __init__(self, registry: PeriodicRegistry, runs: TaskRunRepository, clock: Clock) -> None:
        self.registry = registry
        self._runs = runs
        self._clock = clock

    def run_task(self, task: PeriodicTask, trigger: str) -> TaskRun:
        run = self._runs.add(
            TaskRun(
                id=None,
                task=task.name,
                cadence=task.cadence.value,
                trigger=trigger,
                status=TaskRunStatus.RUNNING,
                started_at=self._clock.now(),
            )
        )
        try:
            result = dict(task.handler() or {})
        except Exception as exc:
            log.exception("periodic task %s failed", task.name)
            run, _ = run.fail(self._clock.now(), f"{type(exc).__name__}: {exc}")
        else:
            run, _ = run.complete(self._clock.now(), result)
        self._runs.update(run)
        return run

    def run_cadence(self, cadence: Cadence, trigger: str) -> list[TaskRun]:
        return [self.run_task(t, trigger) for t in self.registry.for_cadence(cadence)]


class LocalScheduler:
    """In-process scheduler thread for local development. Does nothing when disabled."""

    def __init__(self, runner: TaskRunner, *, enabled: bool, tick: float = 1.0) -> None:
        self._runner = runner
        self._enabled = enabled
        self._tick = tick
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not self._enabled or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="scheduler", daemon=True)
        self._thread.start()
        log.info("local scheduler started")

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
            self._thread = None

    @asynccontextmanager
    async def lifespan(self, _app: object) -> AsyncIterator[None]:
        self.start()
        try:
            yield
        finally:
            self.stop()

    def run_due(self, due: dict[str, float], now: float) -> None:
        """Run every task whose time has come and schedule its next run."""
        for task in self._runner.registry.tasks():
            if now >= due.setdefault(task.name, now + task.cadence.seconds):
                due[task.name] = now + task.cadence.seconds
                try:
                    self._runner.run_task(task, "local")
                except Exception:
                    log.exception("could not run %s", task.name)

    def _loop(self) -> None:
        due: dict[str, float] = {}
        while not self._stop.wait(self._tick):
            self.run_due(due, time.monotonic())
