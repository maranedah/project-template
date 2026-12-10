"""In-memory twins of the auth repositories (tests and offline runs)."""

from __future__ import annotations

import itertools
from dataclasses import replace
from datetime import datetime

from app.domain.errors import AuthenticationError, ConflictError
from app.domain.identity import (
    Role,
    SessionRecord,
    SetPasswordToken,
    SignInEvent,
    SignInOutcome,
    User,
)
from app.domain.permissions import DEFAULT_ROLES, PERMISSIONS


class InMemoryRoleRepository:
    def __init__(self, *, seed: bool = True) -> None:
        self._roles: dict[int, Role] = {}
        self._ids = itertools.count(1)
        self._codes = frozenset(p.code for p in PERMISSIONS)
        if seed:
            for d in DEFAULT_ROLES:
                self.add(Role(None, d.name, d.description, frozenset(d.permissions), system=True))

    def list_all(self) -> list[Role]:
        return sorted(self._roles.values(), key=lambda r: r.id or 0)

    def get(self, role_id: int) -> Role | None:
        return self._roles.get(role_id)

    def get_by_name(self, name: str) -> Role | None:
        return next((r for r in self._roles.values() if r.name.lower() == name.lower()), None)

    def add(self, role: Role) -> Role:
        stored = replace(role, id=next(self._ids))
        self._roles[stored.id or 0] = stored
        return stored

    def update(self, role: Role) -> Role:
        self._roles[role.id or 0] = role
        return role

    def delete(self, role_id: int) -> None:
        self._roles.pop(role_id, None)

    def permission_codes(self) -> frozenset[str]:
        return self._codes


class InMemoryUserRepository:
    def __init__(self, roles: InMemoryRoleRepository) -> None:
        self._users: dict[int, User] = {}
        self._ids = itertools.count(1)
        self._roles = roles

    def add(self, user: User) -> User:
        if self.get_by_email(user.email) or (user.run and self.get_by_run(user.run)):
            raise ConflictError("ya existe un usuario con ese correo o RUN")
        stored = replace(user, id=next(self._ids))
        self._users[stored.id or 0] = stored
        return stored

    def get(self, user_id: int) -> User | None:
        return self._users.get(user_id)

    def get_by_email(self, email: str) -> User | None:
        return next((u for u in self._users.values() if u.email == email), None)

    def get_by_run(self, run: str) -> User | None:
        return next((u for u in self._users.values() if u.run == run), None)

    def update(self, user: User) -> User:
        self._users[user.id or 0] = user
        return user

    def list_all(self) -> list[User]:
        return sorted(self._users.values(), key=lambda u: u.id or 0)

    def permissions_of(self, user_id: int) -> tuple[frozenset[str], tuple[str, ...]]:
        user = self._users[user_id]
        roles = [r for r in (self._roles.get(i) for i in user.role_ids) if r is not None]
        return frozenset().union(*(r.permissions for r in roles)), tuple(sorted(r.name for r in roles))


class InMemorySessionRepository:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionRecord] = {}

    def add(self, record: SessionRecord) -> None:
        self._sessions[record.token_hash] = record

    def get(self, token_hash: str) -> SessionRecord | None:
        return self._sessions.get(token_hash)

    def touch(self, token_hash: str, now: datetime) -> None:
        if token_hash in self._sessions:
            self._sessions[token_hash] = replace(self._sessions[token_hash], last_seen_at=now)

    def delete(self, token_hash: str) -> None:
        self._sessions.pop(token_hash, None)

    def delete_for_user(self, user_id: int) -> None:
        self._sessions = {k: v for k, v in self._sessions.items() if v.user_id != user_id}

    def delete_expired(self, now: datetime) -> int:
        keep = {k: v for k, v in self._sessions.items() if v.expires_at > now}
        removed, self._sessions = len(self._sessions) - len(keep), keep
        return removed


class InMemorySetPasswordTokenRepository:
    def __init__(self, users: InMemoryUserRepository, sessions: InMemorySessionRepository) -> None:
        self._tokens: dict[str, SetPasswordToken] = {}
        self._users = users
        self._sessions = sessions

    def add(self, token: SetPasswordToken) -> None:
        self._tokens[token.token_hash] = token

    def get(self, token_hash: str) -> SetPasswordToken | None:
        return self._tokens.get(token_hash)

    def delete_expired(self, now: datetime) -> int:
        keep = {k: v for k, v in self._tokens.items() if v.used_at is None and v.expires_at > now}
        removed, self._tokens = len(self._tokens) - len(keep), keep
        return removed

    def invalidate_unused(self, user_id: int, now: datetime) -> None:
        for key, token in self._tokens.items():
            if token.user_id == user_id and token.used_at is None:
                self._tokens[key] = replace(token, used_at=now)

    def redeem(self, token_hash: str, user: User, now: datetime) -> None:
        token = self._tokens.get(token_hash)
        if token is None or token.used_at is not None:
            raise AuthenticationError("El enlace no es válido o ya venció.", code="reset_token_invalid")
        self._tokens[token_hash] = replace(token, used_at=now)
        self._users.update(user)
        self._sessions.delete_for_user(user.id or 0)


class InMemorySignInEventRepository:
    def __init__(self) -> None:
        self.events: list[SignInEvent] = []

    def add(self, event: SignInEvent) -> None:
        self.events.append(replace(event, id=len(self.events) + 1))

    def list_recent(self, limit: int) -> list[SignInEvent]:
        return list(reversed(self.events))[:limit]

    def count_since(
        self, outcome: SignInOutcome, since: datetime, *, email: str | None = None, ip: str | None = None
    ) -> int:
        return sum(
            1 for e in self.events
            if e.outcome is outcome and e.occurred_at >= since
            and (email is None or e.email == email) and (ip is None or e.ip == ip)
        )  # fmt: skip
