"""Administration routes: users, roles (editable), permission catalog, sign-in log."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.application.auth import AuthService
from app.application.auth import actor_of
from app.domain.identity import AuthMethod, Principal, Role, User, UserStatus
from app.domain.permissions import P
from app.infrastructure.auth.deps import get_auth, require_permission


class UserOut(BaseModel):
    set_password_link: str | None = None  # only when no mail layer could send it; shown once

    id: int
    email: str
    name: str
    auth_method: str
    run: str | None
    status: str
    locked: bool
    roles: list[str]


class UserIn(BaseModel):
    email: str
    name: str
    password: str | None = None
    auth_method: AuthMethod = AuthMethod.PASSWORD
    run: str | None = None
    roles: list[str] = []


class UserPatch(BaseModel):
    name: str | None = None
    status: UserStatus | None = None
    roles: list[str] | None = None
    unlock: bool = False


class RoleOut(BaseModel):
    id: int
    name: str
    description: str
    permissions: list[str]
    system: bool


class RoleIn(BaseModel):
    name: str
    description: str = ""
    permissions: list[str] = []


class PermissionOut(BaseModel):
    code: str


class SignInOut(BaseModel):
    occurred_at: datetime
    email: str
    method: str
    outcome: str
    ip: str | None
    detail: str | None


def build_admin_router() -> APIRouter:
    router = APIRouter(prefix="/api", tags=["auth-admin"])

    def user_out(auth: AuthService, user: User) -> UserOut:
        names = {r.id: r.name for r in auth.list_roles()}
        return UserOut(
            id=user.id or 0, email=user.email, name=user.name, auth_method=user.auth_method.value,
            run=user.run, status=user.status.value,
            locked=user.is_locked(datetime.now(UTC)),
            roles=[names[i] for i in user.role_ids if i in names],
        )  # fmt: skip

    def role_out(role: Role) -> RoleOut:
        return RoleOut(
            id=role.id or 0, name=role.name, description=role.description,
            permissions=sorted(role.permissions), system=role.system,
        )  # fmt: skip

    @router.get("/users", response_model=list[UserOut], dependencies=[Depends(require_permission(P.USERS_VIEW))])
    def list_users(auth: AuthService = Depends(get_auth)) -> list[UserOut]:
        return [user_out(auth, u) for u in auth.list_users()]

    @router.post("/users", response_model=UserOut, status_code=201)
    def create_user(
        payload: UserIn,
        auth: AuthService = Depends(get_auth),
        principal: Principal = Depends(require_permission(P.USERS_MANAGE)),
    ) -> UserOut:
        """A password account without `password` is invited: it receives a one-time link to set
        its own (mailed, or returned here once when there is no mail layer)."""
        actor = actor_of(principal.user)
        user = auth.create_user(
            email=payload.email, name=payload.name, password=payload.password,
            auth_method=payload.auth_method, run=payload.run, role_names=tuple(payload.roles),
            actor=actor,
        )  # fmt: skip
        out = user_out(auth, user)
        if payload.password is None and user.auth_method is AuthMethod.PASSWORD:
            out.set_password_link = auth.send_invite(user.id or 0, actor)
        return out

    @router.post("/users/{user_id}/invite", status_code=202)
    def resend_invite(
        user_id: int,
        auth: AuthService = Depends(get_auth),
        principal: Principal = Depends(require_permission(P.USERS_MANAGE)),
    ) -> dict[str, str | None]:
        """Issue a fresh link (earlier ones stop working). `set_password_link` is null when it was mailed."""
        link = auth.send_invite(user_id, actor_of(principal.user))
        return {"status": "sent", "set_password_link": link}

    @router.patch("/users/{user_id}", response_model=UserOut)
    def patch_user(
        user_id: int,
        payload: UserPatch,
        auth: AuthService = Depends(get_auth),
        principal: Principal = Depends(require_permission(P.USERS_MANAGE)),
    ) -> UserOut:
        user = auth.update_user(
            user_id, name=payload.name, status=payload.status, unlock=payload.unlock,
            role_names=None if payload.roles is None else tuple(payload.roles),
            actor=actor_of(principal.user),
        )  # fmt: skip
        return user_out(auth, user)

    @router.get("/roles", response_model=list[RoleOut], dependencies=[Depends(require_permission(P.USERS_VIEW))])
    def list_roles(auth: AuthService = Depends(get_auth)) -> list[RoleOut]:
        return [role_out(r) for r in auth.list_roles()]

    @router.post("/roles", response_model=RoleOut, status_code=201)
    def create_role(
        payload: RoleIn,
        auth: AuthService = Depends(get_auth),
        principal: Principal = Depends(require_permission(P.ROLES_MANAGE)),
    ) -> RoleOut:
        saved = auth.save_role(
            payload.name, payload.description, frozenset(payload.permissions),
            actor=actor_of(principal.user),
        )  # fmt: skip
        return role_out(saved)

    @router.put("/roles/{role_id}", response_model=RoleOut)
    def update_role(
        role_id: int,
        payload: RoleIn,
        auth: AuthService = Depends(get_auth),
        principal: Principal = Depends(require_permission(P.ROLES_MANAGE)),
    ) -> RoleOut:
        saved = auth.save_role(
            payload.name, payload.description, frozenset(payload.permissions), role_id,
            actor=actor_of(principal.user),
        )  # fmt: skip
        return role_out(saved)

    @router.delete("/roles/{role_id}", status_code=204)
    def delete_role(
        role_id: int,
        auth: AuthService = Depends(get_auth),
        principal: Principal = Depends(require_permission(P.ROLES_MANAGE)),
    ) -> None:
        auth.delete_role(role_id, actor_of(principal.user))

    @router.get(
        "/permissions", response_model=list[PermissionOut],
        dependencies=[Depends(require_permission(P.USERS_VIEW))],
    )  # fmt: skip
    def list_permissions(auth: AuthService = Depends(get_auth)) -> list[PermissionOut]:
        return [PermissionOut(code=c) for c in sorted(auth.permission_codes())]

    @router.get(
        "/sign-ins", response_model=list[SignInOut],
        dependencies=[Depends(require_permission(P.SIGNINS_VIEW))],
    )  # fmt: skip
    def list_sign_ins(limit: int = 100, auth: AuthService = Depends(get_auth)) -> list[SignInOut]:
        return [
            SignInOut(
                occurred_at=e.occurred_at, email=e.email, method=e.method.value,
                outcome=e.outcome.value, ip=e.ip, detail=e.detail,
            )
            for e in auth.recent_events(limit)
        ]  # fmt: skip

    return router
