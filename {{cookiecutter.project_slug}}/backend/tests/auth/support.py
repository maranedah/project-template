"""Shared test harness: the auth service on in-memory twins plus a TestClient app."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.application.auth import AuthDeps, AuthPolicy, AuthService
from app.application.item_service import ItemService
from app.domain.identity import User
from app.infrastructure.api.app import create_app
from app.infrastructure.auth.deps import install
from app.infrastructure.auth.memory import (
    InMemoryRoleRepository,
    InMemorySessionRepository,
    InMemorySignInEventRepository,
    InMemoryUserRepository,
)
from app.infrastructure.auth.notifier import InMemoryPasswordResetNotifier
from app.infrastructure.auth.passwords import Argon2PasswordHasher
from app.infrastructure.auth.routes import build_auth_router
from app.infrastructure.auth.routes_admin import build_admin_router
from app.infrastructure.persistence.repositories import InMemoryItemRepository

ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "correct horse battery"
PASSWORD = "a-long-enough-password"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


@dataclass
class Harness:
    auth: AuthService
    users: InMemoryUserRepository
    events: InMemorySignInEventRepository
    sessions: InMemorySessionRepository
    notifier: InMemoryPasswordResetNotifier
    clock: Clock

    def add_user(self, email: str, roles: tuple[str, ...] = ("viewer",), password: str = PASSWORD) -> User:
        return self.auth.create_user(email=email, name=email.split("@")[0], password=password, role_names=roles)


def make_harness(max_attempts: int = 3) -> Harness:
    clock = Clock()
    roles = InMemoryRoleRepository()
    users = InMemoryUserRepository(roles)
    sessions = InMemorySessionRepository()
    events = InMemorySignInEventRepository()
    notifier = InMemoryPasswordResetNotifier()
    deps = AuthDeps(
        users=users, roles=roles, sessions=sessions, events=events,
        hasher=Argon2PasswordHasher(time_cost=1, memory_cost=8, parallelism=1), notifier=notifier,
    )  # fmt: skip
    policy = AuthPolicy(max_attempts=max_attempts, lock_for=timedelta(minutes=15), public_base_url="http://app.test")
    return Harness(AuthService(deps, policy, clock), users, events, sessions, notifier, clock)


def build_app(harness: Harness | None = None, oidc: object | None = None, extra_routers: tuple = ()) -> tuple[TestClient, Harness]:
    harness = harness or make_harness()
    routers = [build_auth_router(cookie_secure=False, public_base_url="http://app.test"), build_admin_router(), *extra_routers]
    app = create_app(ItemService(InMemoryItemRepository()), routers=routers)
    install(app, harness.auth, oidc)
    return TestClient(app, base_url="http://app.test"), harness


def sign_in_as_admin(client: TestClient, harness: Harness) -> None:
    harness.auth.create_admin(ADMIN_EMAIL, "Admin", ADMIN_PASSWORD)
    response = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert response.status_code == 200, response.text
