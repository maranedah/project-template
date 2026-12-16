"""Ports of the auth layer: repositories, hasher, notifier, identity providers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.domain.errors import AuthenticationError
from app.domain.identity import (
    Role,
    SessionRecord,
    SetPasswordPurpose,
    SetPasswordToken,
    SignInEvent,
    SignInOutcome,
    User,
)


class IdentityRejectedError(AuthenticationError):
    """The identity provider's answer cannot be trusted (bad signature, nonce, issuer...)."""

    code = "oidc_token_invalid"


class UserRepository(Protocol):
    def add(self, user: User) -> User: ...

    def get(self, user_id: int) -> User | None: ...

    def get_by_email(self, email: str) -> User | None: ...

    def get_by_run(self, run: str) -> User | None: ...

    def update(self, user: User) -> User: ...

    def list_all(self) -> list[User]: ...

    def permissions_of(self, user_id: int) -> tuple[frozenset[str], tuple[str, ...]]:
        """(union of permission codes, role names) of the user's roles."""
        ...


class RoleRepository(Protocol):
    def list_all(self) -> list[Role]: ...

    def get(self, role_id: int) -> Role | None: ...

    def get_by_name(self, name: str) -> Role | None: ...

    def add(self, role: Role) -> Role: ...

    def update(self, role: Role) -> Role: ...

    def delete(self, role_id: int) -> None: ...

    def permission_codes(self) -> frozenset[str]: ...


class SessionRepository(Protocol):
    def add(self, record: SessionRecord) -> None: ...

    def get(self, token_hash: str) -> SessionRecord | None: ...

    def touch(self, token_hash: str, now: datetime) -> None: ...

    def delete(self, token_hash: str) -> None: ...

    def delete_for_user(self, user_id: int) -> None: ...

    def delete_expired(self, now: datetime) -> int: ...


class SetPasswordTokenRepository(Protocol):
    def add(self, token: SetPasswordToken) -> None: ...

    def get(self, token_hash: str) -> SetPasswordToken | None: ...

    def delete_expired(self, now: datetime) -> int:
        """Remove tokens that are expired or already used; returns how many."""
        ...

    def invalidate_unused(self, user_id: int, now: datetime) -> None:
        """Mark every unused token of the user as used (a new link replaces the old ones)."""
        ...

    def redeem(self, token_hash: str, user: User, now: datetime) -> None:
        """ATOMICALLY: store the user's new password fields, set used_at on the token and
        delete all the user's sessions. Nothing is applied if any step fails."""
        ...


class SignInEventRepository(Protocol):
    def add(self, event: SignInEvent) -> None: ...

    def list_recent(self, limit: int) -> list[SignInEvent]: ...

    def count_since(
        self, outcome: SignInOutcome, since: datetime, *, email: str | None = None, ip: str | None = None
    ) -> int:
        """Events with `outcome` at or after `since`, filtered by email and/or ip. Backs the
        rate limits, so they hold across instances and restarts."""
        ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...


class PasswordResetNotifier(Protocol):
    """Gets a set-password link (reset or invite) to the user.

    The implementation mints the one-time link itself, by calling
    `AuthService.issue_set_password_link(user_id, purpose)` when it sends (re-issuing
    invalidates the earlier unused links; only the token's hash is stored). It returns None
    when it mailed the link, or the link itself when it could not deliver it (no mail layer):
    the caller may then show it to an administrator once. The mail layer's notifier enqueues
    the message with `sensitive=True` so the outbox drops the body once it is sent.
    See app.infrastructure.auth.notifier."""

    def send(self, user_id: int, purpose: SetPasswordPurpose) -> str | None: ...


@dataclass(frozen=True)
class OidcIdentity:
    provider: str  # "entra" | "google" | "claveunica"
    email: str | None
    run: str | None
    name: str
    subject: str


class OidcProvider(Protocol):
    """One external identity provider (authorization-code flow)."""

    name: str
    method: str  # AuthMethod value an account must have to sign in through it

    def authorization_url(self, *, redirect_uri: str, state: str, nonce: str) -> str: ...

    def identify(self, *, code: str, redirect_uri: str, state: str, nonce: str) -> OidcIdentity:
        """Exchange the code and return the verified identity; IdentityRejectedError if not trusted."""
        ...

    def logout_url(self, redirect: str) -> str | None:
        """Where the browser must go to end the provider's own session (None: nowhere)."""
        ...
