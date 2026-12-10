"""Sign-in, sessions, password reset and user/role administration."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from app.application.audit import AuditService
from app.domain.audit import Actor
from app.domain.auth import (
    PasswordHasher,
    PasswordResetNotifier,
    RoleRepository,
    SessionRepository,
    SetPasswordTokenRepository,
    SignInEventRepository,
    UserRepository,
)
from app.domain.clock import Clock
from app.domain.errors import AuthenticationError, ConflictError, NotFoundError
from app.domain.identity import (
    VALIDITY,
    AuthMethod,
    Principal,
    Role,
    SessionRecord,
    SetPasswordPurpose,
    SetPasswordToken,
    SignInEvent,
    SignInOutcome,
    User,
    UserStatus,
    normalize_email,
    normalize_run,
    validate_password,
)
from app.domain.models import ValidationError
from app.domain.permissions import ADMIN_ROLE

INVALID_CREDENTIALS = "Correo o contraseña incorrectos."
RESET_REQUESTS_PER_EMAIL = 3  # per window, counted in sign_in_events (shared by instances)
RESET_REQUESTS_PER_IP = 20
RESET_WINDOW = timedelta(minutes=15)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class AuthPolicy:
    session_ttl: timedelta = timedelta(minutes=480)
    max_attempts: int = 5
    lock_for: timedelta = timedelta(minutes=15)
    public_base_url: str = "http://localhost"


@dataclass(frozen=True)
class SignedIn:
    token: str  # the cookie value; only its hash is stored
    user: User
    expires_at: datetime


def actor_of(user: User) -> Actor:
    return Actor(id=str(user.id), name=user.name)


@dataclass(frozen=True)
class AuthDeps:
    users: UserRepository
    roles: RoleRepository
    sessions: SessionRepository
    set_passwords: SetPasswordTokenRepository
    events: SignInEventRepository
    hasher: PasswordHasher
    notifier: PasswordResetNotifier


class AuthService:
    def __init__(
        self,
        deps: AuthDeps,
        clock: Clock,
        audit: AuditService,
        policy: AuthPolicy | None = None,
    ) -> None:
        self._d = deps
        self._policy = policy or AuthPolicy()
        self._clock = clock
        self._audit = audit
        # Verified against when the account does not exist, so timing does not reveal it.
        self._dummy_hash = deps.hasher.hash(secrets.token_urlsafe(16))

    # ── events ──
    def record(
        self,
        outcome: SignInOutcome,
        method: AuthMethod,
        *,
        email: str,
        user: User | None = None,
        ip: str | None = None,
        user_agent: str | None = None,
        detail: str | None = None,
    ) -> None:
        self._d.events.add(
            SignInEvent(
                id=None, occurred_at=self._clock.now(), email=email, user_id=user.id if user else None,
                method=method, outcome=outcome, ip=ip, user_agent=(user_agent or "")[:300] or None,
                detail=detail,
            )
        )  # fmt: skip

    # ── password sign-in ──
    def login(
        self, email: str, password: str, *, ip: str | None = None, user_agent: str | None = None
    ) -> SignedIn:
        now = self._clock.now()
        address = email.strip().lower()
        ctx = {"email": address, "ip": ip, "user_agent": user_agent}
        user = self._d.users.get_by_email(address)
        if user is None:
            self._d.hasher.verify(self._dummy_hash, password)
            self.record(SignInOutcome.UNKNOWN_USER, AuthMethod.PASSWORD, **ctx)
            raise AuthenticationError(INVALID_CREDENTIALS, code="invalid_credentials")
        if user.auth_method is not AuthMethod.PASSWORD or user.password_hash is None:
            self.record(SignInOutcome.WRONG_METHOD, AuthMethod.PASSWORD, user=user, **ctx)
            raise AuthenticationError(INVALID_CREDENTIALS, code="invalid_credentials")
        if user.status is UserStatus.DISABLED:
            self.record(SignInOutcome.DISABLED, AuthMethod.PASSWORD, user=user, **ctx)
            raise AuthenticationError(
                "Su cuenta está deshabilitada. Contacte al administrador.", code="account_disabled"
            )
        if user.is_locked(now):
            self.record(SignInOutcome.LOCKED, AuthMethod.PASSWORD, user=user, **ctx)
            raise self._locked(user, now)
        if not self._d.hasher.verify(user.password_hash, password):
            updated = self._d.users.update(
                user.after_failure(now, max_attempts=self._policy.max_attempts, lock_for=self._policy.lock_for)
            )
            self.record(
                SignInOutcome.BAD_PASSWORD, AuthMethod.PASSWORD, user=user,
                detail=f"failed_attempts={updated.failed_attempts}", **ctx,
            )  # fmt: skip
            if updated.is_locked(now):
                self._audit.record(
                    actor_of(updated), "user.lock", "user", updated.id,
                    detail={"failed_attempts": updated.failed_attempts, "until": updated.locked_until},
                    ip=ip, user_agent=user_agent,
                )  # fmt: skip
                raise self._locked(updated, now)
            raise AuthenticationError(INVALID_CREDENTIALS, code="invalid_credentials")
        return self._open_session(user, AuthMethod.PASSWORD, ip, user_agent)

    @staticmethod
    def _locked(user: User, now: datetime) -> AuthenticationError:
        minutes = user.minutes_until_unlock(now)
        return AuthenticationError(
            f"Su cuenta está bloqueada temporalmente por intentos fallidos. Intente de nuevo en {minutes} min.",
            code="account_locked",
        )

    def open_session_for(
        self, user: User, method: AuthMethod, ip: str | None, user_agent: str | None
    ) -> SignedIn:
        """Used by the OIDC flow once the identity is verified and the account matched."""
        return self._open_session(user, method, ip, user_agent)

    def _open_session(
        self, user: User, method: AuthMethod, ip: str | None, user_agent: str | None
    ) -> SignedIn:
        now = self._clock.now()
        user = self._d.users.update(user.after_success(now))
        token = secrets.token_urlsafe(32)
        expires = now + self._policy.session_ttl
        self._d.sessions.add(
            SessionRecord(
                token_hash=hash_token(token), user_id=user.id or 0, created_at=now,
                expires_at=expires, last_seen_at=now, ip=ip, user_agent=(user_agent or "")[:300] or None,
            )
        )  # fmt: skip
        self.record(SignInOutcome.SUCCESS, method, email=user.email, user=user, ip=ip, user_agent=user_agent)
        self._audit.record(
            actor_of(user), "user.sign_in", "user", user.id, detail={"method": method.value},
            ip=ip, user_agent=user_agent,
        )  # fmt: skip
        return SignedIn(token=token, user=user, expires_at=expires)

    # ── sessions ──
    def authenticate(self, token: str | None) -> Principal | None:
        if not token:
            return None
        now = self._clock.now()
        record = self._d.sessions.get(hash_token(token))
        if record is None:
            return None
        if record.expires_at <= now:
            self._d.sessions.delete(record.token_hash)
            return None
        user = self._d.users.get(record.user_id)
        if user is None or user.status is not UserStatus.ACTIVE:
            return None
        if now - record.last_seen_at > timedelta(seconds=60):
            self._d.sessions.touch(record.token_hash, now)
        permissions, role_names = self._d.users.permissions_of(user.id or 0)
        return Principal(user=user, permissions=permissions, role_names=role_names)

    def logout(self, token: str | None, *, ip: str | None = None, user_agent: str | None = None) -> Principal | None:
        principal = self.authenticate(token)
        if token:
            self._d.sessions.delete(hash_token(token))
        if principal is not None:
            self.record(
                SignInOutcome.SIGNED_OUT, principal.user.auth_method, email=principal.user.email,
                user=principal.user, ip=ip, user_agent=user_agent,
            )  # fmt: skip
            self._audit.record(
                actor_of(principal.user), "user.sign_out", "user", principal.user.id,
                ip=ip, user_agent=user_agent,
            )  # fmt: skip
        return principal

    # ── set-password links (reset and invite) ──
    def issue_set_password_link(self, user_id: int, purpose: SetPasswordPurpose) -> str:
        """Mint a one-time link NOW (called by the notifier at send time) and invalidate the
        user's earlier unused links. Only the hash of the token is stored."""
        now = self._clock.now()
        self._d.set_passwords.invalidate_unused(user_id, now)
        token = secrets.token_urlsafe(32)
        self._d.set_passwords.add(
            SetPasswordToken(hash_token(token), user_id, purpose, now + VALIDITY[purpose], now)
        )
        return f"{self._policy.public_base_url.rstrip('/')}/?reset_token={token}"

    def _reset_rate_limited(self, address: str, ip: str | None) -> bool:
        """Counts earlier requests in sign_in_events, so the limit holds across instances
        and scale-to-zero. Two concurrent requests can both pass at the boundary: fine here."""
        since = self._clock.now() - RESET_WINDOW
        outcome = SignInOutcome.RESET_REQUESTED
        if self._d.events.count_since(outcome, since, email=address) >= RESET_REQUESTS_PER_EMAIL:
            return True
        return ip is not None and (
            self._d.events.count_since(outcome, since, ip=ip) >= RESET_REQUESTS_PER_IP
        )

    def request_password_reset(
        self, email: str, *, ip: str | None = None, user_agent: str | None = None
    ) -> None:
        """Answers the same whether or not the address has an account, and whether or not the
        request was rate-limited. Every request is logged; the log is also the rate counter."""
        address = email.strip().lower()
        limited = self._reset_rate_limited(address, ip)
        user = None if limited else self._d.users.get_by_email(address)
        send = (
            user is not None
            and user.status is UserStatus.ACTIVE
            and user.auth_method is AuthMethod.PASSWORD
        )
        self.record(
            SignInOutcome.RESET_REQUESTED, AuthMethod.PASSWORD, email=address, user=user,
            ip=ip, user_agent=user_agent, detail="limited" if limited else (None if send else "not_sent"),
        )  # fmt: skip
        if send and user is not None:
            self._d.notifier.send(user.id or 0, SetPasswordPurpose.RESET)  # never hand the link back

    def send_invite(self, user_id: int, actor: Actor) -> str | None:
        """Invite a password account to set its password (no temporary passwords). Returns the
        link only when it could not be mailed (no mail layer): show it to the admin ONCE."""
        user = self._d.users.get(user_id)
        if user is None:
            raise NotFoundError("usuario no encontrado")
        if user.auth_method is not AuthMethod.PASSWORD:
            raise ConflictError("la cuenta no usa contraseña")
        link = self._d.notifier.send(user_id, SetPasswordPurpose.INVITE)
        self._audit.record(
            actor, "user.invite", "user", user_id, detail={"delivered_by_mail": link is None}
        )
        return link

    def set_password(self, token: str, new_password: str) -> None:
        """Redeem a link: expired, used and unknown tokens are refused identically."""
        now = self._clock.now()
        invalid = AuthenticationError("El enlace no es válido o ya venció.", code="reset_token_invalid")
        record = self._d.set_passwords.get(hash_token(token))
        if record is None or record.used_at is not None or record.expires_at <= now:
            raise invalid
        validate_password(new_password)
        user = self._d.users.get(record.user_id)
        if user is None or user.status is not UserStatus.ACTIVE or user.auth_method is not AuthMethod.PASSWORD:
            raise invalid
        updated = replace(user, password_hash=self._d.hasher.hash(new_password)).unlocked()
        self._d.set_passwords.redeem(record.token_hash, updated, now)
        self.record(
            SignInOutcome.PASSWORD_SET, AuthMethod.PASSWORD, email=user.email, user=user,
            detail=record.purpose.value,
        )  # fmt: skip
        self._audit.record(
            actor_of(user), "user.password_set", "user", user.id,
            detail={"purpose": record.purpose.value, "sessions_revoked": True},
        )  # fmt: skip

    def prune_expired(self) -> dict[str, int]:
        """Daily task: drop expired sessions and spent or expired set-password links."""
        now = self._clock.now()
        return {
            "sessions": self._d.sessions.delete_expired(now),
            "set_password_tokens": self._d.set_passwords.delete_expired(now),
        }

    # ── administration ──
    def create_user(
        self,
        *,
        email: str,
        name: str,
        password: str | None = None,
        auth_method: AuthMethod = AuthMethod.PASSWORD,
        run: str | None = None,
        role_names: tuple[str, ...] = (),
        actor: Actor | None = None,
    ) -> User:
        """Create an account. A password account without a password is invited afterwards with
        `send_invite` (no temporary passwords)."""
        address = normalize_email(email)
        if not name.strip():
            raise ValidationError("el nombre no puede estar vacío")
        canonical_run: str | None = None
        if auth_method is AuthMethod.CLAVEUNICA or run:
            canonical_run = normalize_run(run or "")
            if canonical_run is None:
                raise ValidationError("RUN inválido")
        if password is not None:
            validate_password(password)
        if self._d.users.get_by_email(address) is not None:
            raise ConflictError("ya existe un usuario con ese correo")
        if canonical_run and self._d.users.get_by_run(canonical_run) is not None:
            raise ConflictError("ya existe un usuario con ese RUN")
        roles = [self._role_named(n) for n in role_names]
        created = self._d.users.add(
            User(
                id=None, email=address, name=name.strip(), auth_method=auth_method,
                password_hash=self._d.hasher.hash(password) if password else None,
                run=canonical_run, role_ids=tuple(r.id or 0 for r in roles), created_at=self._clock.now(),
            )
        )  # fmt: skip
        self._audit.record(
            actor or Actor.system(), "user.create", "user", created.id, after=created,
            detail={"roles": list(role_names)},
        )  # fmt: skip
        return created

    def _role_named(self, name: str) -> Role:
        role = self._d.roles.get_by_name(name)
        if role is None:
            raise NotFoundError(f"no existe el rol «{name}»")
        return role

    def create_admin(self, email: str, name: str, password: str, actor: Actor | None = None) -> User:
        """First administrator (CLI). Re-running for an existing email resets the password."""
        existing = self._d.users.get_by_email(email.strip().lower())
        if existing is None:
            return self.create_user(
                email=email, name=name, password=password, role_names=(ADMIN_ROLE,), actor=actor
            )
        validate_password(password)
        admin = self._role_named(ADMIN_ROLE)
        updated = replace(
            existing, password_hash=self._d.hasher.hash(password), auth_method=AuthMethod.PASSWORD,
            status=UserStatus.ACTIVE, role_ids=tuple(sorted({*existing.role_ids, admin.id or 0})),
        ).unlocked()  # fmt: skip
        saved = self._d.users.update(updated)
        self._audit.record(
            actor or Actor.system(), "user.update", "user", saved.id, before=existing, after=saved,
            detail={"create_admin": True},
        )  # fmt: skip
        return saved

    def list_users(self) -> list[User]:
        return self._d.users.list_all()

    def update_user(
        self,
        user_id: int,
        *,
        name: str | None = None,
        status: UserStatus | None = None,
        role_names: tuple[str, ...] | None = None,
        unlock: bool = False,
        actor: Actor | None = None,
    ) -> User:
        before = self._d.users.get(user_id)
        user = before
        if user is None:
            raise NotFoundError("usuario no encontrado")
        if name is not None:
            if not name.strip():
                raise ValidationError("el nombre no puede estar vacío")
            user = replace(user, name=name.strip())
        if status is not None:
            user = replace(user, status=status)
        if role_names is not None:
            user = replace(user, role_ids=tuple(self._role_named(n).id or 0 for n in role_names))
        if unlock:
            user = user.unlocked()
        saved = self._d.users.update(user)
        if saved.status is UserStatus.DISABLED:
            self._d.sessions.delete_for_user(user_id)
        self._audit.record(
            actor or Actor.system(), "user.update", "user", user_id, before=before, after=saved,
            detail={"unlock": unlock},
        )  # fmt: skip
        return saved

    def list_roles(self) -> list[Role]:
        return self._d.roles.list_all()

    def permission_codes(self) -> frozenset[str]:
        return self._d.roles.permission_codes()

    def save_role(
        self, name: str, description: str, permissions: frozenset[str], role_id: int | None = None,
        *, actor: Actor | None = None,
    ) -> Role:  # fmt: skip
        name = name.strip()
        if not name:
            raise ValidationError("el nombre del rol no puede estar vacío")
        unknown = permissions - self._d.roles.permission_codes()
        if unknown:
            raise ValidationError(f"permisos desconocidos: {', '.join(sorted(unknown))}")
        clash = self._d.roles.get_by_name(name)
        if clash is not None and clash.id != role_id:
            raise ConflictError("ya existe un rol con ese nombre")
        who = actor or Actor.system()
        if role_id is None:
            created = self._d.roles.add(Role(None, name, description.strip(), permissions))
            self._audit.record(who, "role.create", "role", created.id, after=created)
            return created
        current = self._d.roles.get(role_id)
        if current is None:
            raise NotFoundError("rol no encontrado")
        saved = self._d.roles.update(
            replace(current, name=name, description=description.strip(), permissions=permissions)
        )
        self._audit.record(who, "role.update", "role", role_id, before=current, after=saved)
        return saved

    def delete_role(self, role_id: int, actor: Actor | None = None) -> None:
        role = self._d.roles.get(role_id)
        if role is None:
            raise NotFoundError("rol no encontrado")
        if role.system:
            raise ConflictError("un rol del sistema no se puede eliminar")
        if any(role_id in u.role_ids for u in self._d.users.list_all()):
            raise ConflictError("el rol está asignado a usuarios")
        self._d.roles.delete(role_id)
        self._audit.record(actor or Actor.system(), "role.delete", "role", role_id, before=role)

    def recent_events(self, limit: int = 100) -> list[SignInEvent]:
        return self._d.events.list_recent(min(max(limit, 1), 500))
