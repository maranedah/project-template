"""Google sign-in (OIDC authorization-code flow).

Endpoints and keys come from `{issuer}/.well-known/openid-configuration` (Google serves it
at https://accounts.google.com). The id_token is always verified (signature, issuer,
audience, expiry, nonce). The account is matched by the `email` claim, which must carry
`email_verified: true`: an unverified address is never trusted. An optional allow-list of
Google Workspace domains (`hd` claim) restricts sign-in to those organisations; with an
empty list any Google account whose e-mail matches an existing user can sign in.
Off at runtime until `APP_GOOGLE_CLIENT_ID` is set.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from urllib.parse import urlencode

import httpx

from app.domain.auth import IdentityRejectedError, OidcIdentity
from app.domain.errors import ConnectorError
from app.infrastructure.auth.oidc import JwksVerifier, join
from app.infrastructure.connectors.http import HttpClient

SCOPE = "openid profile email"
DEFAULT_ISSUER = "https://accounts.google.com"


class GoogleProvider:
    name = "google"
    method = "google"

    def __init__(
        self, *, client_id: str, client_secret: str, issuer: str = DEFAULT_ISSUER,
        allowed_domains: Iterable[str] = (), transport: httpx.BaseTransport | None = None,
    ) -> None:  # fmt: skip
        self._issuer = (issuer or DEFAULT_ISSUER).rstrip("/")
        self._client_id = client_id
        self._client_secret = client_secret
        self._domains = frozenset(d.strip().lower() for d in allowed_domains if d.strip())
        self._http = HttpClient(connector_name="Google", transport=transport)
        self._jwks = JwksVerifier(self._http, "google")
        self._conf: dict[str, Any] | None = None

    def discovery(self) -> dict[str, Any]:
        """Discovery document (cached once it is complete). Raises ConnectorError if unreachable."""
        if self._conf is None:
            conf = self._http.parse_json(self._http.get(join(self._issuer, ".well-known/openid-configuration")))
            for key in ("authorization_endpoint", "token_endpoint", "jwks_uri", "issuer"):
                if not isinstance(conf.get(key), str):
                    raise ConnectorError(f"Google: discovery document lacks {key}")
            self._conf = conf
        return self._conf

    def authorization_url(self, *, redirect_uri: str, state: str, nonce: str) -> str:
        params = {"response_type": "code", "scope": SCOPE, "client_id": self._client_id,
                  "redirect_uri": redirect_uri, "state": state, "nonce": nonce,
                  "access_type": "online", "prompt": "select_account"}  # fmt: skip
        if len(self._domains) == 1:  # a UI hint only; the id_token `hd` claim is what is enforced
            params["hd"] = next(iter(self._domains))
        return f"{self.discovery()['authorization_endpoint']}?{urlencode(params)}"

    def identify(self, *, code: str, redirect_uri: str, state: str, nonce: str) -> OidcIdentity:
        conf = self.discovery()
        response = self._http.post(
            conf["token_endpoint"],
            data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                  "client_id": self._client_id, "client_secret": self._client_secret},
            return_4xx=True,
        )  # fmt: skip
        if response.status_code >= 400:
            raise IdentityRejectedError(f"google: token_rejected: http {response.status_code}")
        tokens = self._http.parse_json(response)
        claims = self._jwks.verify(
            tokens.get("id_token"), jwks_uri=conf["jwks_uri"], audience=self._client_id,
            issuer=str(conf["issuer"]), nonce=nonce,
        )  # fmt: skip
        email = str(claims.get("email") or "").strip().lower()
        if not email or "@" not in email:
            raise IdentityRejectedError("google: no_email_claim")
        # Google sends a real bool but has historically sent the string "true" too; any
        # other value (including a missing claim) is unverified.
        if claims.get("email_verified") not in (True, "true"):
            raise IdentityRejectedError("google: email_not_verified")
        hd = str(claims.get("hd") or "").strip().lower()
        if self._domains and hd not in self._domains:
            raise IdentityRejectedError(f"google: domain_not_allowed: {hd or 'no hd'}")
        return OidcIdentity("google", email, None, str(claims.get("name") or email), str(claims.get("sub", "")))

    def logout_url(self, redirect: str) -> str | None:
        return None  # Google keeps its own session by design; sign-out ends the app session only
