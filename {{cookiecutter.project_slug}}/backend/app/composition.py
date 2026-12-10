"""Wiring root: the ONLY module (with worker.py) that assembles adapters into
services. Everything else depends on ports, never on concrete adapters.

One block per layer. Each optional layer builds its adapters and services inside its own
cookiecutter `{% raw %}{% if %}{% endraw %}` block and appends its routers to `routers`; create_app
mounts them. Keep the blocks in this order: core, mail, auth, storage, signature.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, FastAPI
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app.application.audit import AuditService
from app.application.item_service import ItemService
from app.domain.clock import Clock, SystemClock
from app.infrastructure.api.app import create_app
from app.infrastructure.api.tasks import build_tasks_router
from app.infrastructure.persistence.audit import SqlAuditLog
from app.infrastructure.persistence.job_queue import PostgresJobQueue
from app.infrastructure.persistence.repositories import SqlItemRepository
from app.infrastructure.persistence.task_runs import SqlTaskRunRepository
from app.periodic import Cadence, LocalScheduler, PeriodicRegistry, TaskRunner
from app.settings import Settings, load_settings

# ── imports: layers ──
# isort: split
{%- if cookiecutter.mail != "none" %}
from app.application.mail import MailService
from app.domain.mail import Mailer
from app.infrastructure.mail.factory import build_mailer
from app.infrastructure.mail.outbox import SqlMailOutbox
{%- endif %}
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


def build_clock(settings: Settings) -> Clock:
    return SystemClock(settings.timezone)


def build_audit_service(engine: Engine, clock: Clock) -> AuditService:
    return AuditService(SqlAuditLog(engine), clock)


def build_item_service(engine: Engine, audit: AuditService) -> ItemService:
    return ItemService(SqlItemRepository(engine), audit)


TASK_RUN_RETENTION = timedelta(days=90)


def build_task_runner(engine: Engine, clock: Clock) -> TaskRunner:
    """Registry + runner. Other layers register their tasks on `runner.registry`."""
    runs = SqlTaskRunRepository(engine)
    registry = PeriodicRegistry()
    registry.register(
        "prune_task_runs",
        Cadence.DAILY,
        lambda: {"deleted": runs.prune_before(clock.now() - TASK_RUN_RETENTION)},
    )
    return TaskRunner(registry, runs, clock)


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


def build_signature_service(settings: Settings, audit: AuditService | None = None) -> SignatureService:
    return SignatureService(FirmaGobSigner.from_settings(settings), audit)
{%- endif %}
{%- if cookiecutter.mail != "none" %}


def build_mail_service(settings: Settings, engine: Engine, mailer: Mailer | None = None) -> MailService:
    """Outbox + mailer. Features call `.enqueue(message)`; a periodic task calls `.flush()`."""
    return MailService(mailer or build_mailer(settings), SqlMailOutbox(engine))
{%- endif %}
# ── end builders ──


def build_api() -> FastAPI:
    """Uvicorn entrypoint: app.composition:build_api (factory mode)."""
    settings = load_settings()
    engine = build_engine(settings)
    routers: list[APIRouter] = []
    # ── core ──
    clock = build_clock(settings)
    audit = build_audit_service(engine, clock)
    runner = build_task_runner(engine, clock)
    scheduler = LocalScheduler(runner, enabled=settings.scheduler_enabled)
    routers.append(build_tasks_router(runner, settings.tasks_token))
    # ── end core ──
{%- if cookiecutter.mail != "none" %}
    # ── mail ──
    # Features call mail.enqueue(...); this task sends what is waiting, with retries.
    mail = build_mail_service(settings, engine)

    def flush_mail() -> dict[str, int]:
        result = mail.flush()
        return {"sent": result.sent, "failed": result.failed, "exhausted": result.exhausted}

    runner.registry.register("mail_outbox_flush", Cadence.EVERY_MINUTE, flush_mail)
    # ── end mail ──
{%- endif %}
{%- if cookiecutter.auth == "password" %}
    # ── auth ──
    # ── end auth ──
{%- endif %}
{%- if cookiecutter.use_storage == "yes" %}
    # ── storage ──
    # No routes ship with the layer: build_file_service(settings) where a feature needs files.
    # Daily dump to the bucket; `python -m app.backup` runs the same service by hand.
    backups = build_backup_service(settings)

    def run_backup() -> dict[str, object]:
        result = backups.run()
        return {"key": result.key, "size": result.size}

    runner.registry.register("database_backup", Cadence.DAILY, run_backup)
    # ── end storage ──
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}
    # ── signature ──
    # No routes ship with the layer: build_signature_service(settings, audit) where a feature
    # signs; each request lands in the audit log as signature.sign / signature.fail.
    # ── end signature ──
{%- endif %}
    return create_app(build_item_service(engine, audit), routers=routers, lifespan=scheduler.lifespan)
