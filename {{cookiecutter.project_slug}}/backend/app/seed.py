"""Demo data: python -m app.seed (also the Cloud Run seed job).

Idempotent and additive: running it twice changes nothing. Every seeded datum carries a
`source` of `seed:demo`. Layers that need demo data (users, roles) add their own seed
step below; keep each step safe to re-run.
"""

from __future__ import annotations

import logging
{%- if cookiecutter.auth == "password" %}
import os
import secrets
{%- endif %}
from datetime import UTC, datetime

{% if cookiecutter.auth == "password" -%}
from app.application.auth import AuthService
from app.composition import (
    build_audit_service,
    build_auth_service,
    build_clock,
    build_engine,
{%- if cookiecutter.mail != "none" %}
    build_mail_service,
{%- endif %}
)
from app.domain.audit import Actor
from app.domain.identity import AuthMethod
{% else -%}
from app.composition import build_engine
{% endif -%}
from app.domain.models import Item
from app.infrastructure.persistence.repositories import SqlItemRepository
from app.settings import load_settings

log = logging.getLogger(__name__)

DEMO_ITEMS = ["Ejemplo 1", "Ejemplo 2"]


def seed_items(repo: SqlItemRepository) -> int:
    existing = {item.name for item in repo.list_all()}
    created = 0
    for name in DEMO_ITEMS:
        if name not in existing:
            repo.add(Item(id=None, name=name, source="seed:demo", created_at=datetime.now(UTC)))
            created += 1
    return created


{%- if cookiecutter.auth == "password" %}
DEMO_USERS = [("demo.admin@example.com", "Admin Demo", "admin"), ("demo.viewer@example.com", "Lector Demo", "viewer")]


def seed_users(auth: AuthService, password: str) -> list[str]:
    """Demo accounts (never in prod). Existing accounts are left untouched; returns the new ones."""
    existing = {u.email for u in auth.list_users()}
    created = []
    for email, name, role in DEMO_USERS:
        if email not in existing:
            auth.create_user(
                email=email, name=name, password=password, auth_method=AuthMethod.PASSWORD,
                role_names=(role,), actor=Actor.system(),
            )  # fmt: skip
            created.append(email)
    return created
{%- endif %}


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = load_settings()
    engine = build_engine(settings)
    created = seed_items(SqlItemRepository(engine))
    log.info("seed: %d item(s) created", created)
{%- if cookiecutter.auth == "password" %}
    if settings.env == "prod":
        log.info("seed: APP_ENV=prod, demo users skipped")
        return
    clock = build_clock(settings)
    auth = build_auth_service(
        settings, engine, clock, build_audit_service(engine, clock)
{%- if cookiecutter.mail != "none" %}
        , build_mail_service(settings, engine)
{%- endif %}
    )
    # APP_SEED_PASSWORD from the environment, else a random one printed once (never hardcoded).
    password = os.environ.get("APP_SEED_PASSWORD") or secrets.token_urlsafe(12)
    users = seed_users(auth, password)
    if users:
        shown = "(from APP_SEED_PASSWORD)" if os.environ.get("APP_SEED_PASSWORD") else password
        log.info("seed: demo users created: %s; password: %s", ", ".join(users), shown)
{%- endif %}


if __name__ == "__main__":
    main()
