"""SQL repositories of the auth layer (SQLAlchemy Core)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, desc, func, insert, select, update
from sqlalchemy.engine import Engine, Row

from app.domain.errors import AuthenticationError, ConflictError
from app.domain.identity import (
    AuthMethod,
    Role,
    SessionRecord,
    SetPasswordPurpose,
    SetPasswordToken,
    SignInEvent,
    SignInOutcome,
    User,
    UserStatus,
)
from app.infrastructure.auth import tables as t


def _user(row: Row, role_ids: tuple[int, ...]) -> User:
    return User(
        id=row.id, email=row.email, name=row.name, auth_method=AuthMethod(row.auth_method),
        password_hash=row.password_hash, run=row.run, status=UserStatus(row.status),
        failed_attempts=row.failed_attempts, locked_until=row.locked_until, role_ids=role_ids,
        created_at=row.created_at, last_sign_in_at=row.last_sign_in_at,
    )  # fmt: skip


def _values(user: User) -> dict[str, object]:
    return {
        "email": user.email, "name": user.name, "run": user.run, "auth_method": user.auth_method.value,
        "password_hash": user.password_hash, "status": user.status.value,
        "failed_attempts": user.failed_attempts, "locked_until": user.locked_until,
        "last_sign_in_at": user.last_sign_in_at,
    }  # fmt: skip


class SqlUserRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def _load(self, where: object) -> User | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(t.users).where(where)).first()  # type: ignore[arg-type]
            if row is None:
                return None
            ids = conn.execute(select(t.user_roles.c.role_id).where(t.user_roles.c.user_id == row.id).order_by(t.user_roles.c.role_id))
            return _user(row, tuple(r[0] for r in ids))

    def add(self, user: User) -> User:
        from sqlalchemy.exc import IntegrityError

        try:
            with self._engine.begin() as conn:
                user_id = conn.execute(
                    insert(t.users).values(**_values(user), created_at=user.created_at).returning(t.users.c.id)
                ).scalar_one()
                self._set_roles(conn, user_id, user.role_ids)
        except IntegrityError as exc:
            raise ConflictError("ya existe un usuario con ese correo o RUN") from exc
        stored = self.get(user_id)
        assert stored is not None
        return stored

    @staticmethod
    def _set_roles(conn: object, user_id: int, role_ids: tuple[int, ...]) -> None:
        conn.execute(delete(t.user_roles).where(t.user_roles.c.user_id == user_id))  # type: ignore[attr-defined]
        if role_ids:
            conn.execute(insert(t.user_roles), [{"user_id": user_id, "role_id": r} for r in role_ids])  # type: ignore[attr-defined]

    def get(self, user_id: int) -> User | None:
        return self._load(t.users.c.id == user_id)

    def get_by_email(self, email: str) -> User | None:
        return self._load(t.users.c.email == email)

    def get_by_run(self, run: str) -> User | None:
        return self._load(t.users.c.run == run)

    def update(self, user: User) -> User:
        with self._engine.begin() as conn:
            conn.execute(update(t.users).where(t.users.c.id == user.id).values(**_values(user)))
            self._set_roles(conn, user.id or 0, user.role_ids)
        stored = self.get(user.id or 0)
        assert stored is not None
        return stored

    def list_all(self) -> list[User]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(t.users).order_by(t.users.c.id)).all()
            links = conn.execute(select(t.user_roles)).all()
        by_user: dict[int, list[int]] = {}
        for link in links:
            by_user.setdefault(link.user_id, []).append(link.role_id)
        return [_user(r, tuple(sorted(by_user.get(r.id, [])))) for r in rows]

    def permissions_of(self, user_id: int) -> tuple[frozenset[str], tuple[str, ...]]:
        with self._engine.connect() as conn:
            names = conn.execute(
                select(t.roles.c.name)
                .join(t.user_roles, t.user_roles.c.role_id == t.roles.c.id)
                .where(t.user_roles.c.user_id == user_id)
                .order_by(t.roles.c.name)
            ).all()
            codes = conn.execute(
                select(t.role_permissions.c.permission_code)
                .join(t.user_roles, t.user_roles.c.role_id == t.role_permissions.c.role_id)
                .where(t.user_roles.c.user_id == user_id)
            ).all()
        return frozenset(c[0] for c in codes), tuple(n[0] for n in names)


class SqlRoleRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def _build(self, conn: object, rows: list[Row]) -> list[Role]:
        links = conn.execute(select(t.role_permissions)).all()  # type: ignore[attr-defined]
        codes: dict[int, set[str]] = {}
        for link in links:
            codes.setdefault(link.role_id, set()).add(link.permission_code)
        return [Role(r.id, r.name, r.description, frozenset(codes.get(r.id, set())), bool(r.is_system)) for r in rows]

    def list_all(self) -> list[Role]:
        with self._engine.connect() as conn:
            return self._build(conn, list(conn.execute(select(t.roles).order_by(t.roles.c.id)).all()))

    def _one(self, where: object) -> Role | None:
        with self._engine.connect() as conn:
            rows = list(conn.execute(select(t.roles).where(where)).all())  # type: ignore[arg-type]
            built = self._build(conn, rows)
        return built[0] if built else None

    def get(self, role_id: int) -> Role | None:
        return self._one(t.roles.c.id == role_id)

    def get_by_name(self, name: str) -> Role | None:
        return self._one(func.lower(t.roles.c.name) == name.lower())

    def add(self, role: Role) -> Role:
        with self._engine.begin() as conn:
            role_id = conn.execute(
                insert(t.roles)
                .values(name=role.name, description=role.description, is_system=role.system)
                .returning(t.roles.c.id)
            ).scalar_one()
            self._set_permissions(conn, role_id, role.permissions)
        stored = self.get(role_id)
        assert stored is not None
        return stored

    @staticmethod
    def _set_permissions(conn: object, role_id: int, codes: frozenset[str]) -> None:
        conn.execute(delete(t.role_permissions).where(t.role_permissions.c.role_id == role_id))  # type: ignore[attr-defined]
        if codes:
            conn.execute(  # type: ignore[attr-defined]
                insert(t.role_permissions), [{"role_id": role_id, "permission_code": c} for c in sorted(codes)]
            )

    def update(self, role: Role) -> Role:
        with self._engine.begin() as conn:
            conn.execute(
                update(t.roles).where(t.roles.c.id == role.id).values(name=role.name, description=role.description)
            )
            self._set_permissions(conn, role.id or 0, role.permissions)
        stored = self.get(role.id or 0)
        assert stored is not None
        return stored

    def delete(self, role_id: int) -> None:
        with self._engine.begin() as conn:
            conn.execute(delete(t.roles).where(t.roles.c.id == role_id))

    def permission_codes(self) -> frozenset[str]:
        with self._engine.connect() as conn:
            return frozenset(r[0] for r in conn.execute(select(t.permissions.c.code)))


class SqlSessionRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, record: SessionRecord) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                insert(t.sessions).values(
                    token_hash=record.token_hash, user_id=record.user_id, created_at=record.created_at,
                    expires_at=record.expires_at, last_seen_at=record.last_seen_at, ip=record.ip,
                    user_agent=record.user_agent,
                )
            )  # fmt: skip

    def get(self, token_hash: str) -> SessionRecord | None:
        with self._engine.connect() as conn:
            r = conn.execute(select(t.sessions).where(t.sessions.c.token_hash == token_hash)).first()
        if r is None:
            return None
        return SessionRecord(r.token_hash, r.user_id, r.created_at, r.expires_at, r.last_seen_at, r.ip, r.user_agent)

    def touch(self, token_hash: str, now: datetime) -> None:
        with self._engine.begin() as conn:
            conn.execute(update(t.sessions).where(t.sessions.c.token_hash == token_hash).values(last_seen_at=now))

    def delete(self, token_hash: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(delete(t.sessions).where(t.sessions.c.token_hash == token_hash))

    def delete_for_user(self, user_id: int) -> None:
        with self._engine.begin() as conn:
            conn.execute(delete(t.sessions).where(t.sessions.c.user_id == user_id))

    def delete_expired(self, now: datetime) -> int:
        with self._engine.begin() as conn:
            return conn.execute(delete(t.sessions).where(t.sessions.c.expires_at <= now)).rowcount


class SqlSetPasswordTokenRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, token: SetPasswordToken) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                insert(t.set_password_tokens).values(
                    token_hash=token.token_hash, user_id=token.user_id, purpose=token.purpose.value,
                    expires_at=token.expires_at, created_at=token.created_at,
                )
            )  # fmt: skip

    def get(self, token_hash: str) -> SetPasswordToken | None:
        with self._engine.connect() as conn:
            r = conn.execute(
                select(t.set_password_tokens).where(t.set_password_tokens.c.token_hash == token_hash)
            ).first()
        if r is None:
            return None
        return SetPasswordToken(
            r.token_hash, r.user_id, SetPasswordPurpose(r.purpose), r.expires_at, r.created_at, r.used_at
        )  # fmt: skip

    def delete_expired(self, now: datetime) -> int:
        tokens = t.set_password_tokens
        with self._engine.begin() as conn:
            return conn.execute(
                delete(tokens).where((tokens.c.expires_at <= now) | tokens.c.used_at.is_not(None))
            ).rowcount

    def invalidate_unused(self, user_id: int, now: datetime) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                update(t.set_password_tokens)
                .where(t.set_password_tokens.c.user_id == user_id, t.set_password_tokens.c.used_at.is_(None))
                .values(used_at=now)
            )

    def redeem(self, token_hash: str, user: User, now: datetime) -> None:
        with self._engine.begin() as conn:  # one transaction: password, token, sessions
            marked = conn.execute(
                update(t.set_password_tokens)
                .where(t.set_password_tokens.c.token_hash == token_hash, t.set_password_tokens.c.used_at.is_(None))
                .values(used_at=now)
            )
            if marked.rowcount != 1:  # lost a race with another redemption
                raise AuthenticationError("El enlace no es válido o ya venció.", code="reset_token_invalid")
            conn.execute(update(t.users).where(t.users.c.id == user.id).values(**_values(user)))
            conn.execute(delete(t.sessions).where(t.sessions.c.user_id == user.id))


class SqlSignInEventRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, event: SignInEvent) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                insert(t.sign_in_events).values(
                    occurred_at=event.occurred_at, email=event.email, user_id=event.user_id,
                    method=event.method.value, outcome=event.outcome.value, ip=event.ip,
                    user_agent=event.user_agent, detail=event.detail,
                )
            )  # fmt: skip

    def count_since(
        self, outcome: SignInOutcome, since: datetime, *, email: str | None = None, ip: str | None = None
    ) -> int:
        e = t.sign_in_events.c
        query = select(func.count()).where(e.outcome == outcome.value, e.occurred_at >= since)
        if email is not None:
            query = query.where(e.email == email)
        if ip is not None:
            query = query.where(e.ip == ip)
        with self._engine.connect() as conn:
            return int(conn.execute(query).scalar_one())

    def list_recent(self, limit: int) -> list[SignInEvent]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(t.sign_in_events).order_by(desc(t.sign_in_events.c.id)).limit(limit)).all()
        return [
            SignInEvent(
                r.id, r.occurred_at, r.email, r.user_id, AuthMethod(r.method), SignInOutcome(r.outcome),
                r.ip, r.user_agent, r.detail,
            )
            for r in rows
        ]  # fmt: skip
