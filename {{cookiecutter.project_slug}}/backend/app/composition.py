"""Wiring root: the ONLY module (with worker.py) that assembles adapters into
services. Everything else depends on ports, never on concrete adapters.

One block per layer. Each optional layer builds its adapters and services inside its own
cookiecutter `{% raw %}{% if %}{% endraw %}` block and appends its routers to `routers`; create_app
mounts them. Keep the blocks in this order: core, mail, auth, storage, signature.
"""

from __future__ import annotations

from fastapi import APIRouter, FastAPI
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app.application.item_service import ItemService
from app.infrastructure.api.app import create_app
from app.infrastructure.persistence.job_queue import PostgresJobQueue
from app.infrastructure.persistence.repositories import SqlItemRepository
from app.settings import Settings, load_settings

# ── imports: layers ──
{%- if cookiecutter.use_storage == "yes" %}
# isort: off
from app.application.backup import BackupService
from app.application.files import FileService
from app.infrastructure.storage.pg_dump import PgDumpDumper
from app.infrastructure.storage.s3 import S3FileStorage
# isort: on
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}
# isort: off
from app.application.signature import SignatureService
from app.infrastructure.signature.firmagob import FirmaGobSigner
# isort: on
{%- endif %}
# ── end imports ──


def build_engine(settings: Settings) -> Engine:
    return create_engine(settings.database_url, pool_pre_ping=True)


def build_item_service(engine: Engine) -> ItemService:
    return ItemService(SqlItemRepository(engine))


def build_job_queue(settings: Settings, engine: Engine) -> PostgresJobQueue:
    return PostgresJobQueue(engine, settings.job_lease_seconds, settings.job_max_attempts)


# ── builders: layers ──
{%- if cookiecutter.use_storage == "yes" %}


def build_file_storage(settings: Settings) -> S3FileStorage:
    return S3FileStorage(
        bucket=settings.storage_bucket,
        endpoint=settings.storage_endpoint or None,
        access_key=settings.storage_access_key or None,
        secret_key=settings.storage_secret_key or None,
        region=settings.storage_region,
        public_endpoint=settings.storage_public_endpoint or None,
    )


def build_file_service(settings: Settings) -> FileService:
    return FileService(build_file_storage(settings))


def build_backup_service(settings: Settings) -> BackupService:
    return BackupService(
        PgDumpDumper(settings.database_sync_url),
        build_file_storage(settings),
        prefix=settings.backup_prefix,
    )
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}


def build_signature_service(settings: Settings) -> SignatureService:
    return SignatureService(FirmaGobSigner.from_settings(settings))
{%- endif %}
# ── end builders ──


def build_api() -> FastAPI:
    """Uvicorn entrypoint: app.composition:build_api (factory mode)."""
    settings = load_settings()
    engine = build_engine(settings)
    routers: list[APIRouter] = []
    # ── core ──
    # ── end core ──
{%- if cookiecutter.mail != "none" %}
    # ── mail ──
    # ── end mail ──
{%- endif %}
{%- if cookiecutter.auth == "password" %}
    # ── auth ──
    # ── end auth ──
{%- endif %}
{%- if cookiecutter.use_storage == "yes" %}
    # ── storage ──
    # No routes ship with the layer: build_file_service(settings) where a feature needs files.
    # ── end storage ──
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}
    # ── signature ──
    # No routes ship with the layer: build_signature_service(settings) where a feature signs.
    # ── end signature ──
{%- endif %}
    return create_app(build_item_service(engine), routers=routers)
