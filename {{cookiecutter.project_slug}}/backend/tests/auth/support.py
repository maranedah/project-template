"""Shared test harness: the auth service on in-memory twins plus a TestClient app."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from app.application.audit import AuditService
from app.application.auth import AuthDeps, AuthPolicy, AuthService
from app.application.item_service import ItemService
from app.domain.audit import AuditFilter
from app.domain.clock import FixedClock
from app.domain.identity import User
from app.domain.pagination import PageParams
from app.infrastructure.api.app import create_app
from app.infrastructure.auth.deps import install
from app.infrastructure.auth.memory import (
    InMemoryRoleRepository,
    InMemorySessionRepository,
    InMemorySetPasswordTokenRepository,
    InMemorySignInEventRepository,
    InMemoryUserRepository,
)
from app.infrastructure.auth.notifier import InMemoryPasswordResetNotifier
from app.infrastructure.auth.passwords import Argon2PasswordHasher
from app.infrastructure.auth.routes import build_auth_router
from app.infrastructure.auth.routes_admin import build_admin_router
from app.infrastructure.persistence.audit import InMemoryAuditLog
from app.infrastructure.persistence.repositories import InMemoryItemRepository

ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "correct horse battery"
PASSWORD = "a-long-enough-password"


@dataclass
class Harness:
    auth: AuthService
    users: InMemoryUserRepository
    events: InMemorySignInEventRepository
    sessions: InMemorySessionRepository
    notifier: Any
    clock: FixedClock
    audit_log: InMemoryAuditLog

    def add_user(self, email: str, roles: tuple[str, ...] = ("viewer",), password: str = PASSWORD) -> User:
        return self.auth.create_user(email=email, name=email.split("@")[0], password=password, role_names=roles)

    def actions(self) -> list[str]:
        return [e.action for e in reversed(self.audit_log.list(AuditFilter(), PageParams()).items)]


def make_harness(max_attempts: int = 3, notifier_factory: Callable[[InMemoryUserRepository], Any] | None = None) -> Harness:
    clock = FixedClock(datetime(2030, 1, 1, 12, 0, tzinfo=UTC))
    audit_log = InMemoryAuditLog()
    roles = InMemoryRoleRepository()
    users = InMemoryUserRepository(roles)
    sessions = InMemorySessionRepository()
    events = InMemorySignInEventRepository()
    notifier = notifier_factory(users) if notifier_factory else InMemoryPasswordResetNotifier()
    deps = AuthDeps(
        users=users, roles=roles, sessions=sessions, events=events,
        set_passwords=InMemorySetPasswordTokenRepository(users, sessions),
        hasher=Argon2PasswordHasher(time_cost=1, memory_cost=8, parallelism=1), notifier=notifier,
    )  # fmt: skip
    policy = AuthPolicy(max_attempts=max_attempts, lock_for=timedelta(minutes=15), public_base_url="http://app.test")
    service = AuthService(deps, clock, AuditService(audit_log, clock), policy)
    notifier.attach(service.issue_set_password_link)
    return Harness(service, users, events, sessions, notifier, clock, audit_log)


def build_app(harness: Harness | None = None, oidc: object | None = None, extra_routers: tuple = ()) -> tuple[TestClient, Harness]:
    harness = harness or make_harness()
    routers = [build_auth_router(cookie_secure=False, public_base_url="http://app.test"), build_admin_router(), *extra_routers]
    app = create_app(
        ItemService(InMemoryItemRepository(), AuditService(harness.audit_log, harness.clock)), routers=routers
    )
    install(app, harness.auth, oidc)
    return TestClient(app, base_url="http://app.test"), harness


def sign_in_as_admin(client: TestClient, harness: Harness) -> None:
    harness.auth.create_admin(ADMIN_EMAIL, "Admin", ADMIN_PASSWORD)
    response = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert response.status_code == 200, response.text
