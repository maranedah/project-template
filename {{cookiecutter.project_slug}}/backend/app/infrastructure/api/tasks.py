"""Endpoint Cloud Scheduler calls: run every periodic task of one cadence.

Guarded by a bearer token (`APP_TASKS_TOKEN`). Without a token configured the endpoint is
disabled (403): a missing secret must never mean an open door.
"""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Header
from pydantic import BaseModel

from app.domain.errors import AuthenticationError, PermissionDeniedError
from app.domain.task_runs import TaskRun
from app.periodic import Cadence, TaskRunner


class TaskRunOut(BaseModel):
    id: int
    task: str
    status: str
    result: dict[str, object]
    error: str | None


class CadenceRunOut(BaseModel):
    cadence: str
    runs: list[TaskRunOut]


def _out(run: TaskRun) -> TaskRunOut:
    return TaskRunOut(
        id=run.id or 0, task=run.task, status=run.status.value, result=run.result, error=run.error
    )


def build_tasks_router(runner: TaskRunner, token: str) -> APIRouter:
    router = APIRouter(prefix="/tasks")

    @router.post("/periodic/{cadence}", response_model=CadenceRunOut)
    def run_cadence(cadence: Cadence, authorization: str | None = Header(None)) -> CadenceRunOut:
        if not token:
            raise PermissionDeniedError("Las tareas periódicas por HTTP están deshabilitadas")
        expected = f"Bearer {token}"
        if authorization is None or not hmac.compare_digest(authorization, expected):
            raise AuthenticationError("Token de tareas inválido")
        runs = runner.run_cadence(cadence, "http")
        return CadenceRunOut(cadence=cadence.value, runs=[_out(r) for r in runs])

    return router
