"""Auth HTTP routes: sign-in, sign-out, current user, password reset.

Schemas are inline (the HTTP contract), mirrored by frontend/src/api/authTypes.ts.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from app.application.auth import AuthService
from app.domain.identity import AuthMethod, Principal
from app.infrastructure.auth.deps import (
    SESSION_COOKIE,
    client_ip,
    current_principal,
    get_auth,
    set_session_cookie,
)


class LoginIn(BaseModel):
    email: str
    password: str


class MeOut(BaseModel):
    id: int
    email: str
    name: str
    auth_method: str
    roles: list[str]
    permissions: list[str]


class LogoutOut(BaseModel):
    logout_url: str | None = None  # ClaveÚnica requires sending the browser through its logout


class ResetRequestIn(BaseModel):
    email: str


class SetPasswordIn(BaseModel):
    token: str
    password: str


class ProvidersOut(BaseModel):
    password: bool = True
    entra: bool = False
    google: bool = False
    claveunica: bool = False


def me_out(principal: Principal) -> MeOut:
    user = principal.user
    return MeOut(
        id=user.id or 0, email=user.email, name=user.name, auth_method=user.auth_method.value,
        roles=list(principal.role_names), permissions=sorted(principal.permissions),
    )  # fmt: skip


def build_auth_router(*, cookie_secure: bool, public_base_url: str) -> APIRouter:
    router = APIRouter(prefix="/api/auth", tags=["auth"])

    @router.get("/providers", response_model=ProvidersOut)
    def providers(request: Request) -> ProvidersOut:
        oidc = getattr(request.app.state, "oidc", None)
        enabled = set(oidc.enabled()) if oidc is not None else set()
        return ProvidersOut(entra="entra" in enabled, google="google" in enabled, claveunica="claveunica" in enabled)

    @router.post("/login", response_model=MeOut)
    def login(
        payload: LoginIn, request: Request, response: Response, auth: AuthService = Depends(get_auth)
    ) -> MeOut:
        signed = auth.login(
            payload.email, payload.password, ip=client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )  # fmt: skip
        set_session_cookie(response, signed, secure=cookie_secure)
        principal = auth.authenticate(signed.token)
        assert principal is not None
        return me_out(principal)

    @router.post("/logout", response_model=LogoutOut)
    def logout(request: Request, response: Response, auth: AuthService = Depends(get_auth)) -> LogoutOut:
        principal = auth.logout(
            request.cookies.get(SESSION_COOKIE), ip=client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )  # fmt: skip
        response.delete_cookie(SESSION_COOKIE, path="/")
        oidc = getattr(request.app.state, "oidc", None)
        if principal is None or oidc is None or principal.user.auth_method is AuthMethod.PASSWORD:
            return LogoutOut()
        return LogoutOut(logout_url=oidc.logout_url(principal.user.auth_method.value, f"{public_base_url}/"))

    @router.get("/me", response_model=MeOut)
    def me(principal: Principal = Depends(current_principal)) -> MeOut:
        return me_out(principal)

    @router.post("/password-reset/request", status_code=202)
    def reset_request(
        payload: ResetRequestIn, request: Request, auth: AuthService = Depends(get_auth)
    ) -> dict[str, str]:
        auth.request_password_reset(
            payload.email, ip=client_ip(request), user_agent=request.headers.get("user-agent")
        )
        return {"status": "accepted"}  # identical whether or not the account exists

    @router.post("/set-password")
    def set_password(payload: SetPasswordIn, auth: AuthService = Depends(get_auth)) -> dict[str, str]:
        """Redeem a one-time link (reset or invite): token + new password."""
        auth.set_password(payload.token, payload.password)
        return {"status": "ok"}

    return router
