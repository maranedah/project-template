"""Microsoft Entra ID (OIDC authorization-code flow).

Endpoints and keys come from `{authority}/v2.0/.well-known/openid-configuration`. The
id_token is always verified (signature, issuer, audience, expiry, nonce, tenant). The
account is matched by e-mail: first present claim of `email`, `preferred_username`, `upn`.
Off at runtime until `APP_ENTRA_CLIENT_ID` is set.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import httpx

from app.domain.auth import IdentityRejectedError, OidcIdentity
from app.domain.errors import ConnectorError
from app.infrastructure.auth.oidc import JwksVerifier, join
from app.infrastructure.connectors.http import HttpClient

SCOPE = "openid profile email"
EMAIL_CLAIMS = ("email", "preferred_username", "upn")


class EntraProvider:
    name = "entra"
    method = "entra"

    def __init__(
        self, *, authority: str, client_id: str, client_secret: str, tenant_id: str = "",
        transport: httpx.BaseTransport | None = None,
    ) -> None:  # fmt: skip
        self._authority = authority.rstrip("/")
        self._client_id = client_id
        self._client_secret = client_secret
        self._tenant = tenant_id.strip().lower()
        self._http = HttpClient(connector_name="Entra ID", transport=transport)
        self._jwks = JwksVerifier(self._http, "entra")
        self._conf: dict[str, Any] | None = None

    def discovery(self) -> dict[str, Any]:
        """Discovery document (cached once it is complete). Raises ConnectorError if unreachable."""
        if self._conf is None:
            conf = self._http.parse_json(self._http.get(join(self._authority, ".well-known/openid-configuration")))
            for key in ("authorization_endpoint", "token_endpoint", "jwks_uri", "issuer"):
                if not isinstance(conf.get(key), str):
                    raise ConnectorError(f"Entra ID: discovery document lacks {key}")
            self._conf = conf
        return self._conf

    def authorization_url(self, *, redirect_uri: str, state: str, nonce: str) -> str:
        query = urlencode(
            {"response_type": "code", "scope": SCOPE, "client_id": self._client_id,
             "redirect_uri": redirect_uri, "state": state, "nonce": nonce}
        )  # fmt: skip
        return f"{self.discovery()['authorization_endpoint']}?{query}"

    def identify(self, *, code: str, redirect_uri: str, state: str, nonce: str) -> OidcIdentity:
        conf = self.discovery()
        response = self._http.post(
            conf["token_endpoint"],
            data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                  "client_id": self._client_id, "client_secret": self._client_secret},
            return_4xx=True,
        )  # fmt: skip
        if response.status_code >= 400:
            raise IdentityRejectedError(f"entra: token_rejected: http {response.status_code}")
        tokens = self._http.parse_json(response)
        issuer = str(conf["issuer"])
        template = "{tenantid}" in issuer  # multi-tenant authority (common / organizations)
        claims = self._jwks.verify(
            tokens.get("id_token"), jwks_uri=conf["jwks_uri"], audience=self._client_id,
            issuer=None if template else issuer, nonce=nonce,
        )  # fmt: skip
        tid = str(claims.get("tid") or "").lower()
        if template:
            if not self._tenant:
                raise IdentityRejectedError("entra: tenant_not_configured")
            if claims.get("iss") != issuer.replace("{tenantid}", tid):
                raise IdentityRejectedError("entra: issuer_mismatch")
        if self._tenant and tid != self._tenant:
            raise IdentityRejectedError(f"entra: tenant_mismatch: {tid or 'no tid'}")
        email = next((str(claims[c]) for c in EMAIL_CLAIMS if claims.get(c)), None)
        if not email or "@" not in email:
            raise IdentityRejectedError("entra: no_email_claim")
        return OidcIdentity("entra", email.strip().lower(), None, str(claims.get("name") or email), str(claims.get("sub", "")))

    def logout_url(self, redirect: str) -> str | None:
        return None  # Entra keeps its own session by design; sign-out ends the app session only
