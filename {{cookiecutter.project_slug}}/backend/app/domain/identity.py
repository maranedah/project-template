"""Identity model: users, roles, sessions, sign-in events. Pure domain, no frameworks.

Roles and permissions are data (tables), not code: a permission is a `resource.action`
code (see app.domain.permissions), a role is a named set of codes that an administrator
can edit. A user's effective permissions are the union of the permissions of their roles.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum

from app.domain.models import ValidationError

MIN_PASSWORD_LENGTH = 10
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthMethod(StrEnum):
    """How an account signs in. An account uses exactly one method."""

    PASSWORD = "password"
    ENTRA = "entra"
    GOOGLE = "google"
    CLAVEUNICA = "claveunica"


class UserStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"


class SignInOutcome(StrEnum):
    SUCCESS = "success"
    BAD_PASSWORD = "bad_password"
    UNKNOWN_USER = "unknown_user"
    LOCKED = "locked"
    DISABLED = "disabled"
    WRONG_METHOD = "wrong_method"
    IDENTITY_REJECTED = "identity_rejected"
    SIGNED_OUT = "signed_out"
    PASSWORD_SET = "password_set"
    RESET_REQUESTED = "reset_requested"  # every request, limited or not: also the rate counter


def normalize_email(value: str) -> str:
    email = value.strip().lower()
    if not _EMAIL.match(email):
        raise ValidationError("correo electrónico inválido")
    return email


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(f"la contraseña debe tener al menos {MIN_PASSWORD_LENGTH} caracteres")


def _run_check_digit(body: int) -> str:
    total, factor = 0, 2
    for digit in reversed(str(body)):
        total += int(digit) * factor
        factor = 2 if factor == 7 else factor + 1
    remainder = 11 - total % 11
    return "0" if remainder == 11 else "K" if remainder == 10 else str(remainder)


def normalize_run(value: str) -> str | None:
    """Canonical RUN (`12345678-5`, no dots, upper-case K) or None if the check digit fails."""
    compact = re.sub(r"[.\s-]", "", value).upper()
    if len(compact) < 2 or not compact[:-1].isdigit() or int(compact[:-1]) == 0:
        return None
    body, digit = int(compact[:-1]), compact[-1]
    return f"{body}-{digit}" if digit == _run_check_digit(body) else None


def run_from_rol_unico(number: object, dv: object) -> str | None:
    """RUN from ClaveÚnica's `RolUnico` (`numero` int or digit string, `DV` one character)."""
    if isinstance(number, bool) or not isinstance(number, int | str) or not isinstance(dv, str):
        return None
    body = str(number).strip()
    if not body.isdigit() or len(dv.strip()) != 1:
        return None
    return normalize_run(f"{int(body)}-{dv.strip()}")


@dataclass(frozen=True)
class Role:
    id: int | None
    name: str
    description: str
    permissions: frozenset[str]
    system: bool = False  # system roles can be edited but not deleted


@dataclass(frozen=True)
class User:
    id: int | None
    email: str
    name: str
    auth_method: AuthMethod = AuthMethod.PASSWORD
    password_hash: str | None = None
    run: str | None = None
    status: UserStatus = UserStatus.ACTIVE
    failed_attempts: int = 0
    locked_until: datetime | None = None
    role_ids: tuple[int, ...] = field(default_factory=tuple)
    created_at: datetime | None = None
    last_sign_in_at: datetime | None = None

    def is_locked(self, now: datetime) -> bool:
        return self.locked_until is not None and self.locked_until > now

    def minutes_until_unlock(self, now: datetime) -> int:
        if self.locked_until is None:
            return 0
        return max(1, -(-int((self.locked_until - now).total_seconds()) // 60))

    def after_failure(self, now: datetime, *, max_attempts: int, lock_for: timedelta) -> User:
        """Count one failed password. A lock that already expired restarts the count (timed
        release); reaching `max_attempts` locks the account until `now + lock_for`."""
        attempts = 0 if self.locked_until is not None and self.locked_until <= now else self.failed_attempts
        attempts += 1
        if attempts >= max_attempts:
            return replace(self, failed_attempts=attempts, locked_until=now + lock_for)
        return replace(self, failed_attempts=attempts, locked_until=None)

    def after_success(self, now: datetime) -> User:
        return replace(self, failed_attempts=0, locked_until=None, last_sign_in_at=now)

    def unlocked(self) -> User:
        return replace(self, failed_attempts=0, locked_until=None)


@dataclass(frozen=True)
class SessionRecord:
    """Server-side session. Only the SHA-256 of the cookie token is stored."""

    token_hash: str
    user_id: int
    created_at: datetime
    expires_at: datetime
    last_seen_at: datetime
    ip: str | None = None
    user_agent: str | None = None


class SetPasswordPurpose(StrEnum):
    RESET = "reset"  # the person forgot it (valid ~60 min)
    INVITE = "invite"  # an administrator created the account (valid 72 h)


VALIDITY = {SetPasswordPurpose.RESET: timedelta(minutes=60), SetPasswordPurpose.INVITE: timedelta(hours=72)}


@dataclass(frozen=True)
class SetPasswordToken:
    """One-time link to set a password. Only the SHA-256 of the raw token is stored."""

    token_hash: str
    user_id: int
    purpose: SetPasswordPurpose
    expires_at: datetime
    created_at: datetime
    used_at: datetime | None = None


@dataclass(frozen=True)
class SignInEvent:
    id: int | None
    occurred_at: datetime
    email: str
    user_id: int | None
    method: AuthMethod
    outcome: SignInOutcome
    ip: str | None = None
    user_agent: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class Principal:
    """Who is calling: the user plus the union of their roles' permissions."""

    user: User
    permissions: frozenset[str]
    role_names: tuple[str, ...] = ()

    def can(self, code: str) -> bool:
        return code in self.permissions
