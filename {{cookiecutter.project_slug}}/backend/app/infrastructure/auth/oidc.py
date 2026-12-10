"""Shared OIDC pieces: id_token verification against a provider's JWKS, signed state cookie.

Verification uses python-jose. The JWKS is cached and refreshed once when an unknown `kid`
shows up (key rotation). Any failure raises IdentityRejectedError and closes the sign-in.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from jose import JWTError, jwt

from app.domain.auth import IdentityRejectedError
from app.domain.errors import ConnectorError
from app.infrastructure.connectors.http import HttpClient

ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "ES256"]
STATE_TTL_SECONDS = 600


def join(base: str, path: str) -> str:
    return f"{base.rstrip('/')}/{path.lstrip('/')}"


class JwksVerifier:
    def __init__(self, http: HttpClient, provider: str) -> None:
        self._http = http
        self._provider = provider
        self._keys: dict[str, dict[str, Any]] = {}

    def _key(self, kid: str | None, jwks_uri: str) -> dict[str, Any]:
        if kid not in self._keys:
            try:
                jwks = self._http.parse_json(self._http.get(jwks_uri))
            except ConnectorError as exc:
                raise IdentityRejectedError(f"{self._provider}: jwks_unavailable: {exc}") from exc
            self._keys = {str(k.get("kid")): k for k in jwks.get("keys", []) if isinstance(k, dict)}
        if kid not in self._keys:
            raise IdentityRejectedError(f"{self._provider}: unknown_kid")
        return self._keys[str(kid)]

    def verify(
        self, id_token: object, *, jwks_uri: str, audience: str, issuer: str | None, nonce: str
    ) -> dict[str, Any]:
        """Signature, audience, expiry, issuer (when given) and nonce. Returns the claims."""
        if not isinstance(id_token, str) or not id_token:
            raise IdentityRejectedError(f"{self._provider}: no_id_token")
        try:
            kid = jwt.get_unverified_header(id_token).get("kid")
            claims: dict[str, Any] = jwt.decode(
                id_token, self._key(kid, jwks_uri), algorithms=ALGORITHMS, audience=audience,
                issuer=issuer, options={"verify_at_hash": False, "verify_iss": issuer is not None},
            )  # fmt: skip
        except JWTError as exc:
            raise IdentityRejectedError(f"{self._provider}: id_token_invalid: {exc}") from exc
        if claims.get("nonce") != nonce:
            raise IdentityRejectedError(f"{self._provider}: nonce_mismatch")
        return claims


# ── signed state cookie (binds state + nonce to the browser and to one provider) ──
@dataclass(frozen=True)
class StateCookie:
    provider: str
    state: str
    nonce: str
    next_path: str | None


def _sign(secret: str, body: str) -> str:
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


def pack_state(secret: str, cookie: StateCookie) -> str:
    payload = {"p": cookie.provider, "s": cookie.state, "n": cookie.nonce, "r": cookie.next_path,
               "e": int(time.time()) + STATE_TTL_SECONDS}  # fmt: skip
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    return f"{body}.{_sign(secret, body)}"


def unpack_state(secret: str, value: str | None, *, provider: str) -> StateCookie | None:
    """None when missing, forged, expired or issued for another provider."""
    if not value or "." not in value:
        return None
    body, signature = value.rsplit(".", 1)
    if not hmac.compare_digest(signature, _sign(secret, body)):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(body.encode()))
        if data["p"] != provider or int(data["e"]) < time.time():
            return None
        return StateCookie(data["p"], data["s"], data["n"], data.get("r"))
    except (ValueError, KeyError, TypeError):
        return None


def safe_next(path: str | None) -> str | None:
    """A same-origin relative path or None (anti open-redirect)."""
    if not path or len(path) > 2048 or not path.startswith("/") or path.startswith("//"):
        return None
    if "\\" in path or any(c.isspace() or ord(c) < 0x20 or ord(c) == 0x7F for c in path):
        return None
    parts = urlsplit(path)
    if parts.scheme or parts.netloc or parts.path.startswith(("/api/", "/login")):
        return None
    return path
