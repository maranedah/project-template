"""Fake identity provider for local development and e2e: Microsoft Entra ID, Google and
ClaveÚnica in one small service. NOT a real IdP: the screens say so, any password is accepted, and the
signing key is generated at start-up. It speaks the real protocols (discovery, JWKS, RS256
id_tokens, single-use codes), so the backend runs the same verification path as in production.

URLs (the backend reaches the INTERNAL base, the browser the PUBLIC one):

  Entra ID   issuer  {INTERNAL}/entra/{tenant}/v2.0
    GET  /entra/{tenant}/v2.0/.well-known/openid-configuration
    GET  /entra/{tenant}/discovery/v2.0/keys
    GET  /entra/{tenant}/oauth2/v2.0/authorize     screen: e-mail (or ?login_hint=)
    POST /entra/{tenant}/oauth2/v2.0/token
  Google     issuer  {INTERNAL}/google (the app's APP_GOOGLE_ISSUER)
    GET  /google/.well-known/openid-configuration
    GET  /google/oauth2/v3/certs
    GET  /google/o/oauth2/v2/auth                  screen: e-mail (or ?login_hint=)
    POST /google/token
    id_token carries email_verified=true and, for a non-gmail.com address, hd=<domain>;
    an address whose local part starts with "unverified." gets email_verified=false.
  ClaveÚnica  base {INTERNAL}/claveunica (same paths and shapes as accounts.claveunica.gob.cl)
    GET  /claveunica/openid/authorize/             screen: RUN + clave (any non-empty clave)
    POST /claveunica/openid/token/
    POST /claveunica/openid/userinfo/              {sub, RolUnico:{numero, DV, tipo}, name}
    GET  /claveunica/api/v1/accounts/app/logout?redirect=   counted in /claveunica/_state
    GET  /claveunica/openid/.well-known/openid-configuration, /claveunica/openid/jwks

Settings: FAKE_OIDC_INTERNAL_URL (default http://fake-oidc:9100), FAKE_OIDC_PUBLIC_URL
(default http://localhost:9100), FAKE_OIDC_TENANT_ID (default fake-tenant).
"""

from __future__ import annotations

import hashlib
import html
import os
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from jose import jwk, jwt

app = FastAPI(title="fake-oidc", version="1.0.0")

INTERNAL = os.environ.get("FAKE_OIDC_INTERNAL_URL", "http://fake-oidc:9100").rstrip("/")
PUBLIC = os.environ.get("FAKE_OIDC_PUBLIC_URL", "http://localhost:9100").rstrip("/")
TENANT = os.environ.get("FAKE_OIDC_TENANT_ID", "fake-tenant")
ENTRA_ISSUER = f"{INTERNAL}/entra/{TENANT}/v2.0"
GOOGLE_ISSUER = f"{INTERNAL}/google"
CU_ISSUER = f"{INTERNAL}/claveunica/openid"

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_KID = f"fake-{secrets.token_hex(4)}"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIVATE_PEM = _KEY.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()
_PUBLIC_PEM = (
    _KEY.public_key()
    .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    .decode()
)
_JWK = {**jwk.construct(_PUBLIC_PEM, algorithm="RS256").to_dict(), "kid": _KID, "use": "sig", "alg": "RS256"}


@dataclass
class _Grant:
    provider: str
    subject: str  # e-mail (entra, google) or canonical RUN "12345678-5" (claveunica)
    nonce: str
    client_id: str
    redirect_uri: str
    name: str
    email_verified: bool = True
    hd: str = ""


_CODES: dict[str, _Grant] = {}
_TOKENS: dict[str, _Grant] = {}
_STATE = {"logouts": 0}


def _check_digit(body: int) -> str:
    total, factor = 0, 2
    for digit in reversed(str(body)):
        total += int(digit) * factor
        factor = 2 if factor == 7 else factor + 1
    rest = 11 - total % 11
    return "0" if rest == 11 else "K" if rest == 10 else str(rest)


def _parse_run(text: str) -> tuple[int, str] | None:
    compact = re.sub(r"[.\s-]", "", text).upper()
    if len(compact) < 2 or not compact[:-1].isdigit():
        return None
    body = int(compact[:-1])
    return (body, compact[-1]) if body and compact[-1] == _check_digit(body) else None


def _sign(claims: dict[str, object]) -> str:
    return jwt.encode(claims, _PRIVATE_PEM, algorithm="RS256", headers={"kid": _KID})


async def _form(request: Request) -> dict[str, str]:
    raw = parse_qs((await request.body()).decode(), keep_blank_values=True)
    return {k: v[0] for k, v in raw.items()}


def _page(title: str, label: str, field: str, action: str, hidden: dict[str, str],
          value: str = "", error: str = "", password: bool = False) -> HTMLResponse:  # fmt: skip
    inputs = "".join(f'<input type="hidden" name="{k}" value="{html.escape(v)}">' for k, v in hidden.items())
    clave = (
        '<label for="idp-clave">Clave</label><input id="idp-clave" name="clave" type="password" '
        'data-testid="idp-clave" value="testing">'
        if password
        else ""
    )
    err = f'<p class="err" data-testid="idp-error">{html.escape(error)}</p>' if error else ""
    body = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>{title}</title>
<style>body{{font-family:system-ui,sans-serif;background:#f3f4f6}}main{{max-width:380px;margin:10vh auto;
background:#fff;border:1px solid #d1d5db;border-radius:8px;padding:24px}}.sim{{background:#fef3c7;
border:1px solid #f59e0b;padding:8px;border-radius:6px;font-size:13px}}label{{display:block;margin:12px 0 4px;
font-weight:600}}input[type=text],input[type=email],input[type=password]{{width:100%;padding:8px;box-sizing:border-box}}
.err{{color:#b91c1c}}button{{margin-top:16px;padding:8px 14px}}</style></head><body>
<main data-testid="idp-page"><p class="sim" data-testid="idp-simulated">Proveedor de identidad simulado
para desarrollo. No es el servicio real ni pide su clave real.</p><h1>{title}</h1>
<form method="post" action="{action}">{inputs}<label for="idp-id">{label}</label>
<input id="idp-id" name="{field}" type="text" value="{html.escape(value)}" required autofocus
data-testid="idp-id">{clave}{err}
<button type="submit" name="action" value="cancel" formnovalidate data-testid="idp-cancel">Cancelar</button>
<button type="submit" name="action" value="continue" data-testid="idp-continue">Continuar</button>
</form></main></body></html>"""
    return HTMLResponse(body, status_code=400 if error else 200)


def _back(redirect_uri: str, **params: str) -> RedirectResponse:
    sep = "&" if "?" in redirect_uri else "?"
    return RedirectResponse(f"{redirect_uri}{sep}{urlencode(params)}", status_code=302)


def _hidden(q: dict[str, str]) -> dict[str, str]:
    return {k: q.get(k, "") for k in ("redirect_uri", "state", "client_id", "nonce")}


def _require_http(url: str) -> None:
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="invalid redirect_uri")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "fake-oidc"}


# ── Entra ID ────────────────────────────────────────────────────────────────
@app.get("/entra/{tenant}/v2.0/.well-known/openid-configuration")
def entra_discovery(tenant: str) -> dict[str, object]:
    return {
        "issuer": ENTRA_ISSUER,
        # The browser follows this one; the backend uses the others on the internal URL.
        "authorization_endpoint": f"{PUBLIC}/entra/{TENANT}/oauth2/v2.0/authorize",
        "token_endpoint": f"{INTERNAL}/entra/{TENANT}/oauth2/v2.0/token",
        "jwks_uri": f"{INTERNAL}/entra/{TENANT}/discovery/v2.0/keys",
        "response_types_supported": ["code"],
        "id_token_signing_alg_values_supported": ["RS256"],
    }


@app.get("/entra/{tenant}/discovery/v2.0/keys")
def entra_keys(tenant: str) -> dict[str, object]:
    return {"keys": [_JWK]}


@app.get("/entra/{tenant}/oauth2/v2.0/authorize", response_class=HTMLResponse)
def entra_authorize(tenant: str, redirect_uri: str, state: str = "", client_id: str = "",
                    nonce: str = "", login_hint: str = "") -> HTMLResponse:  # fmt: skip
    _require_http(redirect_uri)
    q = {"redirect_uri": redirect_uri, "state": state, "client_id": client_id, "nonce": nonce}
    return _page("Iniciar sesión (Entra ID simulado)", "Correo institucional", "email",
                 f"/entra/{TENANT}/oauth2/v2.0/authorize", _hidden(q), login_hint)  # fmt: skip


@app.post("/entra/{tenant}/oauth2/v2.0/authorize", response_model=None)
async def entra_approve(tenant: str, request: Request) -> RedirectResponse | HTMLResponse:
    f = await _form(request)
    _require_http(f.get("redirect_uri", ""))
    if f.get("action") == "cancel":
        return _back(f["redirect_uri"], error="access_denied", state=f.get("state", ""))
    email = f.get("email", "").strip().lower()
    if not _EMAIL.match(email):
        return _page("Iniciar sesión (Entra ID simulado)", "Correo institucional", "email",
                     f"/entra/{TENANT}/oauth2/v2.0/authorize", _hidden(f), f.get("email", ""),
                     "Escriba su correo completo.")  # fmt: skip
    code = secrets.token_urlsafe(16)
    name = email.split("@")[0].replace(".", " ").title()
    _CODES[code] = _Grant("entra", email, f.get("nonce", ""), f.get("client_id", ""), f["redirect_uri"], name)
    return _back(f["redirect_uri"], code=code, state=f.get("state", ""))


@app.post("/entra/{tenant}/oauth2/v2.0/token")
async def entra_token(tenant: str, request: Request) -> JSONResponse:
    return _token(await _form(request), "entra")


# ── Google ──────────────────────────────────────────────────────────────────
_GOOGLE_TITLE = "Iniciar sesión (Google simulado)"


@app.get("/google/.well-known/openid-configuration")
def google_discovery() -> dict[str, object]:
    return {
        "issuer": GOOGLE_ISSUER,
        "authorization_endpoint": f"{PUBLIC}/google/o/oauth2/v2/auth",
        "token_endpoint": f"{INTERNAL}/google/token",
        "jwks_uri": f"{INTERNAL}/google/oauth2/v3/certs",
        "response_types_supported": ["code"],
        "id_token_signing_alg_values_supported": ["RS256"],
    }


@app.get("/google/oauth2/v3/certs")
def google_keys() -> dict[str, object]:
    return {"keys": [_JWK]}


@app.get("/google/o/oauth2/v2/auth", response_class=HTMLResponse)
def google_authorize(redirect_uri: str, state: str = "", client_id: str = "", nonce: str = "",
                     login_hint: str = "") -> HTMLResponse:  # fmt: skip
    _require_http(redirect_uri)
    q = {"redirect_uri": redirect_uri, "state": state, "client_id": client_id, "nonce": nonce}
    return _page(_GOOGLE_TITLE, "Correo de Google", "email", "/google/o/oauth2/v2/auth", _hidden(q), login_hint)


@app.post("/google/o/oauth2/v2/auth", response_model=None)
async def google_approve(request: Request) -> RedirectResponse | HTMLResponse:
    f = await _form(request)
    _require_http(f.get("redirect_uri", ""))
    if f.get("action") == "cancel":
        return _back(f["redirect_uri"], error="access_denied", state=f.get("state", ""))
    email = f.get("email", "").strip().lower()
    if not _EMAIL.match(email):
        return _page(_GOOGLE_TITLE, "Correo de Google", "email", "/google/o/oauth2/v2/auth",
                     _hidden(f), f.get("email", ""), "Escriba su correo completo.")  # fmt: skip
    local, domain = email.split("@", 1)
    code = secrets.token_urlsafe(16)
    _CODES[code] = _Grant(
        "google", email, f.get("nonce", ""), f.get("client_id", ""), f["redirect_uri"],
        local.replace(".", " ").title(), email_verified=not local.startswith("unverified."),
        hd="" if domain == "gmail.com" else domain,
    )  # fmt: skip
    return _back(f["redirect_uri"], code=code, state=f.get("state", ""))


@app.post("/google/token")
async def google_token(request: Request) -> JSONResponse:
    return _token(await _form(request), "google")


# ── ClaveÚnica ──────────────────────────────────────────────────────────────
@app.get("/claveunica/openid/.well-known/openid-configuration")
def cu_discovery() -> dict[str, object]:
    return {"issuer": CU_ISSUER, "jwks_uri": f"{CU_ISSUER}/jwks",
            "authorization_endpoint": f"{PUBLIC}/claveunica/openid/authorize/",
            "token_endpoint": f"{INTERNAL}/claveunica/openid/token/"}  # fmt: skip


@app.get("/claveunica/openid/jwks")
def cu_keys() -> dict[str, object]:
    return {"keys": [_JWK]}


@app.get("/claveunica/_state")
def cu_state() -> dict[str, int]:
    """Test hook: how many times the app sent a browser through ClaveÚnica's logout."""
    return dict(_STATE)


@app.get("/claveunica/openid/authorize/", response_class=HTMLResponse)
def cu_authorize(redirect_uri: str = "", state: str = "", client_id: str = "", nonce: str = "",
                 response_type: str = "code", scope: str = "") -> HTMLResponse:  # fmt: skip
    if response_type != "code" or "openid" not in scope.split() or not state or not client_id:
        raise HTTPException(status_code=400, detail="CLIENT_ID_ERROR: invalid authorize request")
    _require_http(redirect_uri)
    q = {"redirect_uri": redirect_uri, "state": state, "client_id": client_id, "nonce": nonce}
    return _page("ClaveÚnica (simulada)", "RUN", "run", "/claveunica/openid/authorize/",
                 _hidden(q), "", password=True)  # fmt: skip


@app.post("/claveunica/openid/authorize/", response_model=None)
async def cu_approve(request: Request) -> RedirectResponse | HTMLResponse:
    f = await _form(request)
    _require_http(f.get("redirect_uri", ""))
    if f.get("action") == "cancel":
        return _back(f["redirect_uri"], error="access_denied", state=f.get("state", ""))
    run = _parse_run(f.get("run", ""))
    if run is None or not f.get("clave"):
        return _page("ClaveÚnica (simulada)", "RUN", "run", "/claveunica/openid/authorize/",
                     _hidden(f), f.get("run", ""), "RUN o clave inválidos.", password=True)  # fmt: skip
    code = secrets.token_urlsafe(24)[:32]
    _CODES[code] = _Grant("claveunica", f"{run[0]}-{run[1]}", f.get("nonce", ""), f.get("client_id", ""),
                          f["redirect_uri"], f"Persona {run[0]}")  # fmt: skip
    return _back(f["redirect_uri"], code=code, state=f.get("state", ""))


@app.post("/claveunica/openid/token/")
async def cu_token(request: Request) -> JSONResponse:
    return _token(await _form(request), "claveunica")


@app.post("/claveunica/openid/userinfo/")
def cu_userinfo(authorization: str = Header(default="")) -> dict[str, object]:
    grant = _TOKENS.get(authorization.removeprefix("Bearer ").strip())
    if grant is None or grant.provider != "claveunica":
        raise HTTPException(status_code=401, detail="invalid token")
    number, dv = grant.subject.split("-")
    return {
        "sub": hashlib.sha256(grant.subject.encode()).hexdigest()[:24],
        "RolUnico": {"numero": int(number), "DV": dv, "tipo": "RUN"},
        "name": {"nombres": ["Persona"], "apellidos": [f"Prueba {number}"]},
    }


@app.get("/claveunica/api/v1/accounts/app/logout", response_model=None)
def cu_logout(redirect: str = "") -> RedirectResponse | JSONResponse:
    _STATE["logouts"] += 1
    if redirect.startswith(("http://", "https://")):
        return RedirectResponse(redirect, status_code=302)
    return JSONResponse(content=None, status_code=204)


# ── shared token endpoint ───────────────────────────────────────────────────
def _token(f: dict[str, str], provider: str) -> JSONResponse:
    grant = _CODES.pop(f.get("code", ""), None)  # single use
    if grant is None or grant.provider != provider:
        return JSONResponse({"error": "invalid_grant"}, status_code=400)
    if f.get("redirect_uri") and f["redirect_uri"] != grant.redirect_uri:
        return JSONResponse({"error": "invalid_grant", "error_description": "redirect_uri"}, status_code=400)
    now = int(time.time())
    client_id = f.get("client_id") or grant.client_id
    claims: dict[str, object] = {"aud": client_id, "iat": now, "nbf": now, "exp": now + 3600, "nonce": grant.nonce}
    if provider == "entra":
        claims |= {"iss": ENTRA_ISSUER, "sub": hashlib.sha256(grant.subject.encode()).hexdigest()[:32],
                   "name": grant.name, "email": grant.subject, "preferred_username": grant.subject,
                   "tid": TENANT, "amr": ["pwd"]}  # fmt: skip
    elif provider == "google":
        claims |= {"iss": GOOGLE_ISSUER, "sub": hashlib.sha256(grant.subject.encode()).hexdigest()[:21],
                   "name": grant.name, "email": grant.subject, "email_verified": grant.email_verified}  # fmt: skip
        if grant.hd:
            claims["hd"] = grant.hd
    else:
        claims |= {"iss": CU_ISSUER, "sub": hashlib.sha256(grant.subject.encode()).hexdigest()[:24]}
    access = secrets.token_urlsafe(24)
    _TOKENS[access] = grant
    return JSONResponse({"access_token": access, "token_type": "Bearer", "expires_in": 3600,
                         "id_token": _sign(claims)})  # fmt: skip
