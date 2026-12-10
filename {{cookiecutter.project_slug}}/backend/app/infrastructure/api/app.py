"""FastAPI factory. Takes an assembled ItemService plus the routers of every enabled
layer, so tests inject in-memory twins; the deployable app is wired in app.composition
(the only wiring root)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse

from app.application.item_service import ItemService
from app.domain.errors import (
    AuthenticationError,
    ConflictError,
    ConnectorError,
    DomainError,
    NotFoundError,
    PermissionDeniedError,
)
from app.domain.models import ValidationError
from app.infrastructure.api.routes import build_router

log = logging.getLogger(__name__)

# Domain error -> HTTP status. Body: {"detail": {"code": ..., "message": ...}}.
_STATUS: list[tuple[type[DomainError], int]] = [
    (NotFoundError, 404),
    (ConflictError, 409),
    (AuthenticationError, 401),
    (PermissionDeniedError, 403),
    (ConnectorError, 502),
]


def create_app(
    service: ItemService,
    *,
    routers: Sequence[APIRouter] = (),
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
) -> FastAPI:
    app = FastAPI(title="{{ cookiecutter.project_name }} backend", lifespan=lifespan)
    app.include_router(build_router(service))
    for router in routers:
        app.include_router(router)

    @app.exception_handler(ValidationError)
    async def on_validation_error(request: Request, exc: ValidationError) -> JSONResponse:
        log.error("validation error on %s: %s", request.url.path, exc)
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(DomainError)
    async def on_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        status = next((code for kind, code in _STATUS if isinstance(exc, kind)), 400)
        (log.error if status >= 500 else log.info)("%s on %s: %s", exc.code, request.url.path, exc)
        return JSONResponse(
            status_code=status, content={"detail": {"code": exc.code, "message": str(exc)}}
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
