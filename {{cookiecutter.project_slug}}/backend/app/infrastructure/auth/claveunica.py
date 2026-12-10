"""ClaveÚnica (the State's OpenID Connect), authorization-code flow.

Contract from the "Manual de Integración de ClaveÚnica" (paths keep their trailing "/"):
authorize `GET /openid/authorize/` (scope `openid run name`), token `POST /openid/token/`,
userinfo `POST /openid/userinfo/` -> `{sub, RolUnico:{numero, DV, tipo}, name:{nombres, apellidos}}`,
logout `GET /api/v1/accounts/app/logout?redirect=`. The identity is ALWAYS the RUN from
userinfo (check digit validated), never `sub`. The id_token, when present, is verified too
(`APP_CLAVEUNICA_VERIFY_ID_TOKEN`). Off at runtime until `APP_CLAVEUNICA_CLIENT_ID` is set.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import httpx

from app.domain.auth import IdentityRejectedError, OidcIdentity
from app.domain.errors import ConnectorError
from app.domain.identity import run_from_rol_unico
from app.infrastructure.auth.oidc import JwksVerifier
from app.infrastructure.connectors.http import HttpClient

SCOPE = "openid run name"
PATH_AUTHORIZE = "/openid/authorize/"
PATH_TOKEN = "/openid/token/"
PATH_USERINFO = "/openid/userinfo/"
PATH_JWKS = "/openid/jwks"
PATH_LOGOUT = "/api/v1/accounts/app/logout"


class ClaveUnicaProvider:
    name = "claveunica"
    method = "claveunica"

    def __init__(
        self, *, base_url: str, client_id: str, client_secret: str, public_base_url: str = "",
        verify_id_token: bool = True, transport: httpx.BaseTransport | None = None,
    ) -> None:  # fmt: skip
        self._base = base_url.rstrip("/")
        self._public = (public_base_url or base_url).rstrip("/")
        self._client_id = client_id
        self._client_secret = client_secret
        self._verify = verify_id_token
        # No retries: an authorization code is single use.
        self._http = HttpClient(connector_name="ClaveÚnica", max_attempts=1, transport=transport)
        self._jwks = JwksVerifier(self._http, "claveunica")

    def authorization_url(self, *, redirect_uri: str, state: str, nonce: str) -> str:
        query = urlencode(
            {"client_id": self._client_id, "response_type": "code", "scope": SCOPE,
             "redirect_uri": redirect_uri, "state": state, "nonce": nonce}
        )  # fmt: skip
        return f"{self._public}{PATH_AUTHORIZE}?{query}"

    def logout_url(self, redirect: str) -> str | None:
        """Mandatory: the ClaveÚnica session lasts 60 s, so the app sends the browser here on
        sign-out and after a rejected sign-in (the redirect must be registered with them)."""
        return f"{self._public}{PATH_LOGOUT}?{urlencode({'redirect': redirect})}"

    def identify(self, *, code: str, redirect_uri: str, state: str, nonce: str) -> OidcIdentity:
        response = self._http.post(
            f"{self._base}{PATH_TOKEN}",
            data={"client_id": self._client_id, "client_secret": self._client_secret,
                  "redirect_uri": redirect_uri, "grant_type": "authorization_code",
                  "code": code, "state": state},
            return_4xx=True,
        )  # fmt: skip
        if response.status_code >= 400:
            if _error(response) == "invalid_client":  # our credentials, not the person's problem
                raise ConnectorError("ClaveÚnica: client_id o client_secret rechazados")
            raise IdentityRejectedError(f"claveunica: token_rejected: {_error(response)}")
        tokens = self._http.parse_json(response)
        access_token = tokens.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise IdentityRejectedError("claveunica: no_access_token")
        claims: dict[str, Any] | None = None
        if self._verify and isinstance(tokens.get("id_token"), str):
            claims = self._jwks.verify(
                tokens["id_token"], jwks_uri=f"{self._base}{PATH_JWKS}", audience=self._client_id,
                issuer=f"{self._base}/openid", nonce=nonce,
            )  # fmt: skip
        info = self._http.parse_json(
            self._http.post(f"{self._base}{PATH_USERINFO}", headers={"Authorization": f"Bearer {access_token}"})
        )
        sub = str(info.get("sub") or "")
        if claims is not None and claims.get("sub") and sub and str(claims["sub"]) != sub:
            raise IdentityRejectedError("claveunica: sub_mismatch")
        rol = info.get("RolUnico")
        if not isinstance(rol, dict):
            raise IdentityRejectedError("claveunica: no_rol_unico")
        if str(rol.get("tipo") or "").strip().upper() != "RUN":
            raise IdentityRejectedError("claveunica: not_a_run")
        run = run_from_rol_unico(rol.get("numero"), rol.get("DV"))
        if run is None:
            raise IdentityRejectedError("claveunica: invalid_run")
        raw = info.get("name")
        parts = raw if isinstance(raw, dict) else {}
        words = [str(w) for key in ("nombres", "apellidos") for w in (parts.get(key) or []) if isinstance(w, str)]
        return OidcIdentity("claveunica", None, run, " ".join(words) or run, sub)


def _error(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"http_{response.status_code}"
    if isinstance(body, dict) and isinstance(body.get("error"), str):
        return str(body["error"])[:60]
    return f"http_{response.status_code}"
