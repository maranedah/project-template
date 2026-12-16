"""Every route is explicitly public, authenticated-only, or carries a known permission.

A new endpoint cannot ship unguarded: it fails here until it gets a `require_permission`
guard or is listed (on purpose) in PUBLIC / AUTHENTICATED_ONLY. The walk reads the real
app's routes and each route's dependency tree (router-level guards included), so it also
covers routers included lazily.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import pytest

from app.domain.permissions import PERMISSIONS
from app.infrastructure.api.tasks import build_tasks_router
from app.infrastructure.auth.deps import current_principal, guard_permissions
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" %}
from tests.auth.oidc_support import build_oidc_app
from tests.auth.support import make_harness
{%- else %}
from tests.auth.support import build_app
{%- endif %}

KNOWN_CODES = {p.code for p in PERMISSIONS}

# Reachable without a session: probes, the sign-in flow, and the token-guarded task hook.
PUBLIC = {
    ("GET", "/health"),
    ("GET", "/api/auth/providers"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/logout"),
    ("POST", "/api/auth/password-reset/request"),
    ("POST", "/api/auth/set-password"),
    ("POST", "/tasks/periodic/{cadence}"),
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" %}
    ("GET", "/api/auth/{provider}/start"),
    ("GET", "/api/auth/{provider}/callback"),
{%- endif %}
}

# Any signed-in user, no specific permission (e.g. "who am I"). Keep this list tiny.
AUTHENTICATED_ONLY = {("GET", "/api/auth/me")}


def _flat(routes: Any) -> Iterator[Any]:
    for r in routes:
        # Newer FastAPI versions may hand back lazy included routers.
        if hasattr(r, "effective_candidates"):
            yield from _flat(r.effective_candidates())
        elif hasattr(r, "routes") and not hasattr(r, "dependant"):
            yield from _flat(r.routes)
        else:
            yield r


def _calls(dependant: Any) -> list[Any]:
    out: list[Any] = []
    for d in dependant.dependencies:
        out.append(d.call)
        out.extend(_calls(d))
    return out


def _routes() -> list[tuple[str, str, frozenset[str], bool]]:
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" %}
    client, _ = build_oidc_app(make_harness(), {})
{%- else %}
    client, _ = build_app()
{%- endif %}
    app = client.app
    app.include_router(build_tasks_router(cast(Any, None), "token"))  # type: ignore[attr-defined]
    rows = []
    for r in _flat(app.routes):  # type: ignore[attr-defined]
        dependant = getattr(r, "dependant", None)
        path = getattr(r, "path", "")
        if dependant is None or not path:
            continue  # openapi/docs routes
        calls = _calls(dependant)
        perms: frozenset[str] = frozenset().union(*(guard_permissions(c) for c in calls))
        for method in sorted(r.methods or []):
            rows.append((method, path, perms, current_principal in calls))
    return rows


ROUTES = _routes()


def test_walk_found_routes() -> None:
    assert len(ROUTES) >= 10


@pytest.mark.parametrize(("method", "path", "perms", "authed"), ROUTES)
def test_every_route_is_public_authenticated_or_permissioned(
    method: str, path: str, perms: frozenset[str], authed: bool
) -> None:
    if (method, path) in PUBLIC:
        assert not perms, f"{method} {path} is listed PUBLIC but carries a permission guard"
        return
    if perms:
        assert perms <= KNOWN_CODES, f"{method} {path} requires unknown codes {perms - KNOWN_CODES}"
        return
    assert (method, path) in AUTHENTICATED_ONLY, (
        f"{method} {path} has no permission guard: add Depends(require_permission(P.X)) "
        "or list it deliberately in PUBLIC / AUTHENTICATED_ONLY"
    )
    assert authed, f"{method} {path} is listed AUTHENTICATED_ONLY but has no session guard"


def test_allow_lists_have_no_stale_entries() -> None:
    present = {(m, p) for m, p, _, _ in ROUTES}
    assert (PUBLIC | AUTHENTICATED_ONLY) <= present
