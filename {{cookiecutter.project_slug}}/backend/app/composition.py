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

# isort: split
{% if cookiecutter.auth == "password" -%}
{% if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" or cookiecutter.use_google == "yes" -%}
import secrets

{% endif -%}
from app.application.auth import AuthDeps, AuthPolicy, AuthService
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" or cookiecutter.use_google == "yes" %}
from app.application.auth_oidc import OidcSignIn
from app.domain.auth import OidcProvider
{%- endif %}
{%- if cookiecutter.use_claveunica == "yes" %}
from app.infrastructure.auth.claveunica import ClaveUnicaProvider
{%- endif %}
from app.infrastructure.auth.deps import install as install_auth
{%- if cookiecutter.use_entra == "yes" %}
from app.infrastructure.auth.entra import EntraProvider
{%- endif %}
{%- if cookiecutter.use_google == "yes" %}
from app.infrastructure.auth.google import GoogleProvider
{%- endif %}
{%- if cookiecutter.mail != "none" %}
from app.infrastructure.auth.mail_notifier import MailPasswordResetNotifier
{%- endif %}
{%- if cookiecutter.mail == "none" %}
from app.infrastructure.auth.notifier import ReturnLinkPasswordResetNotifier
{%- endif %}
from app.infrastructure.auth.passwords import Argon2PasswordHasher
from app.infrastructure.auth.routes import build_auth_router
from app.infrastructure.auth.routes_admin import build_admin_router
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" or cookiecutter.use_google == "yes" %}
from app.infrastructure.auth.routes_oidc import build_oidc_router
{%- endif %}
from app.infrastructure.auth.sql import (
    SqlRoleRepository,
    SqlSessionRepository,
    SqlSetPasswordTokenRepository,
    SqlSignInEventRepository,
    SqlUserRepository,
)

{% endif -%}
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
        PgDumpDumper(settings.database_url),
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
{%- if cookiecutter.auth == "password" %}


def build_auth_service(
    settings: Settings,
    engine: Engine,
    clock: Clock,
    audit: AuditService,
{%- if cookiecutter.mail != "none" %}
    mail: MailService,
{%- endif %}
) -> AuthService:
    """Sign-in service on the SQL repositories. Set-password links (reset, invite) go by mail
    when a mail layer exists; otherwise the link is handed back to the inviting administrator."""
    users = SqlUserRepository(engine)
{%- if cookiecutter.mail != "none" %}
    notifier = MailPasswordResetNotifier(users, mail, app_name="{{ cookiecutter.project_name }}")
{%- else %}
    notifier = ReturnLinkPasswordResetNotifier(log_link=settings.env == "local")
{%- endif %}
    service = AuthService(
        AuthDeps(
            users=users,
            roles=SqlRoleRepository(engine),
            sessions=SqlSessionRepository(engine),
            set_passwords=SqlSetPasswordTokenRepository(engine),
            events=SqlSignInEventRepository(engine),
            hasher=Argon2PasswordHasher(),
            notifier=notifier,
        ),
        clock,
        audit,
        AuthPolicy(
            session_ttl=timedelta(minutes=settings.session_ttl_minutes),
            max_attempts=settings.login_max_attempts,
            lock_for=timedelta(minutes=settings.login_lock_minutes),
            public_base_url=settings.public_base_url,
        ),
    )
    notifier.attach(service.issue_set_password_link)
    return service
{%- endif %}
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" or cookiecutter.use_google == "yes" %}


def build_oidc(settings: Settings, auth: AuthService, engine: Engine) -> OidcSignIn:
    """Only providers whose client id is set are enabled."""
    providers: dict[str, OidcProvider] = {}
{%- if cookiecutter.use_entra == "yes" %}
    if settings.entra_client_id:
        providers["entra"] = EntraProvider(
            authority=settings.entra_authority_url,
            client_id=settings.entra_client_id,
            client_secret=settings.entra_client_secret,
            tenant_id=settings.entra_tenant_id,
        )
{%- endif %}
{%- if cookiecutter.use_google == "yes" %}
    if settings.google_client_id:
        providers["google"] = GoogleProvider(
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            issuer=settings.google_issuer,
            allowed_domains=settings.google_allowed_domain_list,
        )
{%- endif %}
{%- if cookiecutter.use_claveunica == "yes" %}
    if settings.claveunica_client_id:
        providers["claveunica"] = ClaveUnicaProvider(
            base_url=settings.claveunica_issuer,
            public_base_url=settings.claveunica_public_issuer,
            client_id=settings.claveunica_client_id,
            client_secret=settings.claveunica_client_secret,
            verify_id_token=settings.claveunica_verify_id_token,
        )
{%- endif %}
    return OidcSignIn(auth, SqlUserRepository(engine), providers)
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
    auth = build_auth_service(settings, engine, clock, audit{% if cookiecutter.mail != "none" %}, mail{% endif %})
    runner.registry.register("prune_auth", Cadence.DAILY, lambda: auth.prune_expired())
    routers.append(
        build_auth_router(
            cookie_secure=settings.session_cookie_secure, public_base_url=settings.public_base_url
        )
    )
    routers.append(build_admin_router())
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" or cookiecutter.use_google == "yes" %}
    oidc = build_oidc(settings, auth, engine)
    routers.append(
        build_oidc_router(
            oidc,
            cookie_secure=settings.session_cookie_secure,
            public_base_url=settings.public_base_url,
            state_secret=settings.auth_state_secret or secrets.token_urlsafe(32),
        )
    )
{%- endif %}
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
    app = create_app(
        build_item_service(engine, audit), routers=routers, lifespan=scheduler.lifespan
    )
{%- if cookiecutter.auth == "password" %}
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" or cookiecutter.use_google == "yes" %}
    install_auth(app, auth, oidc)
{%- else %}
    install_auth(app, auth)
{%- endif %}
{%- endif %}
    return app
