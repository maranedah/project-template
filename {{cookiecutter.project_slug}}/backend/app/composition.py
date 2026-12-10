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
{%- if cookiecutter.auth == "password" %}
from datetime import timedelta

from app.application.auth import AuthDeps, AuthPolicy, AuthService
from app.infrastructure.auth.deps import install as install_auth
from app.infrastructure.auth.notifier import LoggingPasswordResetNotifier
from app.infrastructure.auth.passwords import Argon2PasswordHasher
from app.infrastructure.auth.routes import build_auth_router
from app.infrastructure.auth.routes_admin import build_admin_router
from app.infrastructure.auth.sql import (
    SqlRoleRepository,
    SqlSessionRepository,
    SqlSetPasswordTokenRepository,
    SqlSignInEventRepository,
    SqlUserRepository,
)
{%- endif %}
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" %}
import secrets

from app.application.auth_oidc import OidcSignIn
from app.domain.auth import OidcProvider
from app.infrastructure.auth.routes_oidc import build_oidc_router
{%- endif %}
{%- if cookiecutter.use_entra == "yes" %}
from app.infrastructure.auth.entra import EntraProvider
{%- endif %}
{%- if cookiecutter.use_claveunica == "yes" %}
from app.infrastructure.auth.claveunica import ClaveUnicaProvider
{%- endif %}
# ── end imports ──


def build_engine(settings: Settings) -> Engine:
    return create_engine(settings.database_url, pool_pre_ping=True)


def build_item_service(engine: Engine) -> ItemService:
    return ItemService(SqlItemRepository(engine))


def build_job_queue(settings: Settings, engine: Engine) -> PostgresJobQueue:
    return PostgresJobQueue(engine, settings.job_lease_seconds, settings.job_max_attempts)


# ── builders: layers ──
{%- if cookiecutter.auth == "password" %}


def build_auth_service(settings: Settings, engine: Engine) -> AuthService:
    """Sign-in service on the SQL repositories. The set-password notifier only logs until a mail
    layer provides one: build it, call `notifier.attach(service.issue_set_password_link)`
    (see docs/03-technical/01-project-organization/04-mail-and-sign-in.md)."""
    notifier = LoggingPasswordResetNotifier(show_link=settings.env == "local")
    service = AuthService(
        AuthDeps(
            users=SqlUserRepository(engine),
            roles=SqlRoleRepository(engine),
            sessions=SqlSessionRepository(engine),
            set_passwords=SqlSetPasswordTokenRepository(engine),
            events=SqlSignInEventRepository(engine),
            hasher=Argon2PasswordHasher(),
            notifier=notifier,
        ),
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
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" %}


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
    # ── end core ──
{%- if cookiecutter.mail != "none" %}
    # ── mail ──
    # ── end mail ──
{%- endif %}
{%- if cookiecutter.auth == "password" %}
    # ── auth ──
    auth = build_auth_service(settings, engine)
    routers.append(build_auth_router(cookie_secure=settings.session_cookie_secure, public_base_url=settings.public_base_url))
    routers.append(build_admin_router())
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" %}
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
    # ── end storage ──
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}
    # ── signature ──
    # ── end signature ──
{%- endif %}
{%- if cookiecutter.auth == "password" %}
    app = create_app(build_item_service(engine), routers=routers)
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" %}
    install_auth(app, auth, oidc)
{%- else %}
    install_auth(app, auth)
{%- endif %}
    return app
{%- else %}
    return create_app(build_item_service(engine), routers=routers)
{%- endif %}
