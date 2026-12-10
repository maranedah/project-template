"""OIDC routes: `/api/auth/{provider}/start` and `/api/auth/{provider}/callback`.

The browser is bound to the flow by a signed, HttpOnly cookie holding `state`, `nonce` and
the provider; the callback only proceeds when the cookie, the provider in the path and the
`state` query parameter all agree. Failures redirect to `/?auth_error=<code>`; for
ClaveÚnica the redirect goes through its mandatory logout first.
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app.application.auth_oidc import OidcSignIn
from app.domain.errors import AuthenticationError, ConnectorError
from app.infrastructure.auth.deps import client_ip, set_session_cookie
from app.infrastructure.auth.oidc import StateCookie, pack_state, safe_next, unpack_state

STATE_COOKIE = "oidc_state"


def build_oidc_router(
    oidc: OidcSignIn, *, cookie_secure: bool, public_base_url: str, state_secret: str
) -> APIRouter:
    router = APIRouter(prefix="/api/auth", tags=["auth-oidc"])
    base = public_base_url.rstrip("/")

    def redirect_uri(provider: str) -> str:
        return f"{base}/api/auth/{provider}/callback"

    def failure(provider: str, code: str) -> RedirectResponse:
        target = f"{base}/?auth_error={quote(code)}"
        logout = oidc.logout_url(provider, target) if provider == "claveunica" else None
        response = RedirectResponse(logout or target, status_code=302)
        response.delete_cookie(STATE_COOKIE, path="/api/auth")
        return response

    @router.get("/{provider}/start")
    def start(provider: str, next: str | None = None) -> RedirectResponse:  # noqa: A002
        started = oidc.start(provider, redirect_uri(provider))
        response = RedirectResponse(started.url, status_code=302)
        cookie = StateCookie(provider, started.state, started.nonce, safe_next(next))
        response.set_cookie(
            STATE_COOKIE, pack_state(state_secret, cookie), max_age=600, httponly=True,
            secure=cookie_secure, samesite="lax", path="/api/auth",
        )  # fmt: skip
        return response

    @router.get("/{provider}/callback")
    def callback(
        provider: str, request: Request, code: str = "", state: str = "", error: str = ""
    ) -> RedirectResponse:
        oidc.provider(provider)  # 404 for an unknown or disabled provider
        bound = unpack_state(state_secret, request.cookies.get(STATE_COOKIE), provider=provider)
        if bound is None or bound.state != state:
            return failure(provider, "oidc_state")
        if error or not code:
            return failure(provider, "oidc_cancelled" if error == "access_denied" else "oidc_failed")
        try:
            signed = oidc.finish(
                provider, code=code, state=state, nonce=bound.nonce, redirect_uri=redirect_uri(provider),
                ip=client_ip(request), user_agent=request.headers.get("user-agent"),
            )  # fmt: skip
        except AuthenticationError as exc:
            return failure(provider, exc.code)
        except ConnectorError:
            return failure(provider, "oidc_unavailable")
        response = RedirectResponse(f"{base}{bound.next_path or '/'}", status_code=302)
        response.delete_cookie(STATE_COOKIE, path="/api/auth")
        set_session_cookie(response, signed, secure=cookie_secure)
        return response

    return router
