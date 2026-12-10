"""Run the real OIDC adapters against the fake IdP (fakes/fake-oidc) in-process."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient

from app.application.auth_oidc import OidcSignIn
from app.domain.auth import OidcProvider
from app.infrastructure.auth.routes_oidc import build_oidc_router
from tests.auth.support import Harness, build_app

FAKE_MAIN = Path(__file__).resolve().parents[3] / "fakes" / "fake-oidc" / "main.py"


def load_fake() -> TestClient:
    spec = importlib.util.spec_from_file_location("fake_oidc_main", FAKE_MAIN)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up
    spec.loader.exec_module(module)
    return TestClient(module.app, base_url="http://fake-oidc:9100", follow_redirects=False)


class FakeTransport(httpx.BaseTransport):
    """httpx transport that answers from the fake IdP app (what the backend sees on the network)."""

    def __init__(self, fake: TestClient) -> None:
        self._fake = fake

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        reply = self._fake.request(
            request.method, f"{url.path}?{url.query.decode()}" if url.query else url.path,
            content=request.read(), headers={k: v for k, v in request.headers.items() if k != "host"},
        )  # fmt: skip
        return httpx.Response(reply.status_code, headers=reply.headers, content=reply.content)


def build_oidc_app(
    harness: Harness, providers: dict[str, OidcProvider]
) -> tuple[TestClient, OidcSignIn]:
    oidc = OidcSignIn(harness.auth, harness.users, providers)
    router = build_oidc_router(
        oidc, cookie_secure=False, public_base_url="http://app.test", state_secret="test-secret"
    )
    client, _ = build_app(harness, oidc=oidc, extra_routers=(router,))
    client.follow_redirects = False
    return client, oidc


def _path(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.path}?{parts.query}" if parts.query else parts.path


def browser_flow(
    app: TestClient, fake: TestClient, provider: str, form: dict[str, str], *, next_path: str = "/"
) -> str:
    """Start -> IdP screen -> submit -> callback. Returns the final Location of the app."""
    start = app.get(f"/api/auth/{provider}/start", params={"next": next_path})
    assert start.status_code == 302, start.text
    authorize = _path(start.headers["location"])
    screen = fake.get(authorize)
    assert screen.status_code == 200, screen.text
    query = {k: v[0] for k, v in parse_qs(urlsplit(start.headers["location"]).query).items()}
    hidden = {k: query.get(k, "") for k in ("redirect_uri", "state", "client_id", "nonce")}
    approve = fake.post(
        urlsplit(authorize).path, data={**hidden, **form},
        headers={"content-type": "application/x-www-form-urlencoded"},
    )  # fmt: skip
    assert approve.status_code == 302, approve.text
    callback = app.get(_path(approve.headers["location"]))
    assert callback.status_code == 302, callback.text
    return callback.headers["location"]
