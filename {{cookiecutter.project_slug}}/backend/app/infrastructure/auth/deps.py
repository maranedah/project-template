"""FastAPI glue: cookie names, the current principal and `require_permission`.

The composition root calls `install(app, auth)` once; every dependency below reads the
service from `app.state`, so routers never import concrete adapters.
"""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, FastAPI, Request, Response

from app.application.auth import AuthService, SignedIn
from app.domain.errors import AuthenticationError, PermissionDeniedError
from app.domain.identity import Principal

SESSION_COOKIE = "session"


def install(app: FastAPI, auth: AuthService, oidc: object | None = None) -> None:
    app.state.auth = auth
    app.state.oidc = oidc


def get_auth(request: Request) -> AuthService:
    service: AuthService = request.app.state.auth
    return service


def client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else None)


def current_principal(request: Request, auth: AuthService = Depends(get_auth)) -> Principal:
    principal = auth.authenticate(request.cookies.get(SESSION_COOKIE))
    if principal is None:
        raise AuthenticationError("Debe iniciar sesión.", code="not_authenticated")
    return principal


def require_permission(code: str) -> Callable[..., Principal]:
    """Dependency factory: `Depends(require_permission(P.ITEMS_VIEW))`. 401 without a valid
    session, 403 when the session lacks the permission."""

    def dependency(principal: Principal = Depends(current_principal)) -> Principal:
        if not principal.can(code):
            raise PermissionDeniedError("No tiene permiso para esta acción.", code="permission_denied")
        return principal

    # Introspectable by tests/auth/test_route_permissions.py (route -> permission coverage).
    dependency.permissions = frozenset({code})  # type: ignore[attr-defined]
    return dependency


def guard_permissions(dependency: object) -> frozenset[str]:
    """The permission codes a guard dependency requires (empty if it is not a guard)."""
    codes: frozenset[str] = getattr(dependency, "permissions", frozenset())
    return codes


def set_session_cookie(response: Response, signed: SignedIn, *, secure: bool) -> None:
    from datetime import UTC, datetime

    max_age = max(1, int((signed.expires_at - datetime.now(UTC)).total_seconds()))
    response.set_cookie(
        SESSION_COOKIE, signed.token, max_age=max_age, httponly=True, secure=secure,
        samesite="lax", path="/",
    )  # fmt: skip
