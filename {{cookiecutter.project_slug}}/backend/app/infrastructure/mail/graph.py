"""`Mailer` over Microsoft Graph `sendMail` with application (client-credentials) auth.

* `GraphToken`: token from `{login}/{tenant}/oauth2/v2.0/token`, cached until a minute
  before it expires (per process, behind a lock). No MSAL.
* `GraphClient`: calls `https://graph.microsoft.com/v1.0`; a 401 invalidates the token and
  retries once, a 429 waits `Retry-After` (capped) and retries, so Graph throttling does
  not silently drop a message.
* `GraphMailer`: `POST /users/{sender}/sendMail`. Needs the `Mail.Send` application
  permission, scoped to the sender mailbox with Exchange RBAC (scripts/provision/graph.sh).

The client secret and the token never reach an error message or a log.
"""

from __future__ import annotations

import base64
import json
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote

import httpx

from app.domain.errors import ConnectorError
from app.domain.mail import MailMessage
from app.infrastructure.connectors.http import HttpClient

GRAPH_SCOPE = "https://graph.microsoft.com/.default"
INLINE_ATTACHMENTS_MAX_BYTES = 3 * 1024 * 1024  # Graph accepts ~4 MB per request, base64 included
_MARGIN_S = 60.0
_MAX_THROTTLE_WAIT_S = 30.0


class GraphToken:
    def __init__(
        self,
        *,
        login_url: str,
        tenant: str,
        client_id: str,
        client_secret: str,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._url = f"{login_url.rstrip('/')}/{quote(tenant, safe='')}/oauth2/v2.0/token"
        self._client_id, self._secret = client_id, client_secret
        self._clock = clock
        self._lock = threading.Lock()
        self._token: str | None = None
        self._expires = 0.0
        self._http = HttpClient(connector_name="Entra ID (token)", transport=transport)

    def get(self) -> str:
        with self._lock:
            if self._token is not None and self._clock() < self._expires - _MARGIN_S:
                return self._token
            resp = self._http.post(
                self._url,
                data={
                    "client_id": self._client_id,
                    "client_secret": self._secret,
                    "grant_type": "client_credentials",
                    "scope": GRAPH_SCOPE,
                },
                return_4xx=True,
            )
            body = self._http.parse_json(resp)
            if resp.status_code >= 400 or "access_token" not in body:
                code = str(body.get("error") or resp.status_code)
                detail = str(body.get("error_description") or "").split("\r\n")[0][:200]
                if self._secret:
                    detail = detail.replace(self._secret, "***")
                raise ConnectorError(f"Microsoft Graph: no application token ({code}: {detail})")
            self._token = str(body["access_token"])
            self._expires = self._clock() + float(body.get("expires_in") or 3599)
            return self._token

    def invalidate(self) -> None:
        with self._lock:
            self._token = None

    def close(self) -> None:
        self._http.close()


def token_roles(token: str) -> set[str]:
    """Application roles in a Graph access token (unverified decode, for diagnostics only)."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return {str(r) for r in claims.get("roles", [])}
    except (IndexError, ValueError):
        return set()


class GraphClient:
    def __init__(
        self,
        *,
        api_url: str,
        token: GraphToken,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api = api_url.rstrip("/")
        self._token = token
        self._sleep = sleep
        self._http = HttpClient(connector_name="Microsoft Graph", transport=transport, timeout=timeout)

    @property
    def token(self) -> GraphToken:
        return self._token

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any | None = None,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        refreshed, throttled = False, 0
        while True:
            auth = {"Authorization": f"Bearer {self._token.get()}", **(headers or {})}
            resp = self._http.request(
                method, f"{self._api}{path}", json=json, params=params, headers=auth, return_4xx=True
            )
            if resp.status_code == 401 and not refreshed:
                self._token.invalidate()  # revoked or rotated: one new token, once
                refreshed = True
                continue
            if resp.status_code == 429 and throttled < 3:
                throttled += 1
                self._sleep(min(_retry_after(resp), _MAX_THROTTLE_WAIT_S))
                continue
            if resp.status_code >= 400:
                raise ConnectorError(
                    f"Microsoft Graph: {method} {path.split('?')[0]} -> {resp.status_code} "
                    f"{_graph_error(resp)}"
                )
            return resp

    def close(self) -> None:
        self._http.close()
        self._token.close()


def _retry_after(resp: httpx.Response) -> float:
    try:
        return max(1.0, float(resp.headers.get("Retry-After", "2")))
    except ValueError:
        return 2.0


def _graph_error(resp: httpx.Response) -> str:
    try:
        error = resp.json().get("error") or {}
        return f"{error.get('code', '')}: {str(error.get('message', ''))[:200]}"
    except (ValueError, AttributeError):
        return resp.text[:200]


def user_path(upn: str) -> str:
    return f"/users/{quote(upn, safe='@')}"


class GraphMailer:
    def __init__(
        self,
        client: GraphClient,
        *,
        sender: str,
        inline_max_bytes: int = INLINE_ATTACHMENTS_MAX_BYTES,
    ) -> None:
        self._client, self._sender, self._max = client, sender, inline_max_bytes

    def send(self, message: MailMessage) -> None:
        if sum(len(a.content) for a in message.attachments) > self._max:
            raise ConnectorError(
                f"Microsoft Graph: attachments exceed {self._max // (1024 * 1024)} MB "
                "(store the file and mail a link instead)"
            )
        body: dict[str, Any] = {
            "subject": message.subject,
            "body": {"contentType": "HTML" if message.html else "Text",
                     "content": message.html or message.text},
            "toRecipients": [_recipient(a) for a in message.to],
        }  # fmt: skip
        if message.cc:
            body["ccRecipients"] = [_recipient(a) for a in message.cc]
        if message.headers:
            body["internetMessageHeaders"] = [{"name": n, "value": v} for n, v in message.headers]
        if message.attachments:
            body["attachments"] = [
                {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "name": a.filename,
                    "contentType": a.media_type,
                    "contentBytes": base64.b64encode(a.content).decode("ascii"),
                }
                for a in message.attachments
            ]
        self._client.request(
            "POST",
            f"{user_path(self._sender)}/sendMail",
            json={"message": body, "saveToSentItems": True},
        )


def _recipient(address: str) -> dict[str, Any]:
    return {"emailAddress": {"address": address}}
