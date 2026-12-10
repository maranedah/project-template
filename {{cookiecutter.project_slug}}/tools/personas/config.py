"""Project settings of the persona harness: env vars (or repo-root `.env`), stdlib only.

Everything project-specific lives here; the other scripts read `CFG`. Variables are
documented in `.env.example` (section "Persona harness").
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
AQUI = Path(__file__).resolve().parent
PREFIJO = "PERSONA_"


def leer_dotenv(ruta: Path) -> dict[str, str]:
    """PERSONA_* pairs of a .env file (no export, quotes stripped); {} if missing."""
    if not ruta.is_file():
        return {}
    out: dict[str, str] = {}
    for linea in ruta.read_text().splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        k, _, v = linea.partition("=")
        k = k.strip()
        if k.startswith(PREFIJO):
            out[k] = v.strip().strip("'\"")
    return out


@dataclass(frozen=True)
class Config:
    base: str
    espacio: str            # namespace of the state dir and the browser lock
    dir: Path               # socket, pid, log of the shared Chrome
    lock: Path              # flock file serialising heavy browser jobs
    salida: Path            # screenshots/downloads: <salida>/<ronda>/capturas/<persona>/
    chrome: str
    locale: str
    timezone: str
    login_ruta: str
    sel_email: str
    sel_clave: str
    sel_enviar: str
    sel_error: str
    destino_login: str      # URL glob after login; "" = any path other than login_ruta
    listo: str              # CSS: the page finished rendering
    clave: str              # default password of demo users
    dominio: str            # e-mail domain appended to bare usernames
    ola: Path               # wave definition (JSON)
    contenedores: tuple[str, ...]


def cargar(env: dict[str, str] | None = None, dotenv: Path | None = None) -> Config:
    e = {**leer_dotenv(dotenv if dotenv is not None else RAIZ / ".env"),
         **{k: v for k, v in (os.environ if env is None else env).items() if k.startswith(PREFIJO)}}
    g = lambda k, d="": e.get(PREFIJO + k, d)  # noqa: E731
    espacio = g("NAMESPACE", "pgm")
    puerto = (env or os.environ).get("APP_FRONTEND_PORT") or leer_dotenv_clave("APP_FRONTEND_PORT", "3100")
    chrome = g("CHROME") or next(
        (p for n in ("google-chrome", "chromium", "chromium-browser") if (p := shutil.which(n))), "")
    return Config(
        base=g("BASE", f"http://localhost:{puerto}").rstrip("/"),
        espacio=espacio,
        dir=Path(g("DIR", f"/tmp/{espacio}-personas")),
        lock=Path(g("LOCK", f"/tmp/{espacio}-browser.lock")),
        salida=Path(g("OUT_DIR", str(RAIZ / "frontend/e2e/screenshots/personas"))),
        chrome=chrome,
        locale=g("LOCALE", "es-CL"),
        timezone=g("TIMEZONE", "America/Santiago"),
        login_ruta=g("LOGIN_PATH", "/login"),
        sel_email=g("SEL_EMAIL", '[data-testid="login-email"]'),
        sel_clave=g("SEL_PASSWORD", '[data-testid="login-password"]'),
        sel_enviar=g("SEL_SUBMIT", '[data-testid="login-submit"]'),
        sel_error=g("SEL_ERROR", '[data-testid="login-error"]'),
        destino_login=g("LANDING_GLOB", ""),
        listo=g("READY_SELECTOR", '[data-view-ready="true"]'),
        clave=g("PASSWORD", ""),
        dominio=g("EMAIL_DOMAIN", "example.com"),
        ola=Path(g("WAVE_FILE", str(AQUI / "wave.json"))),
        contenedores=tuple(x.strip() for x in g("CONTAINERS").split(",") if x.strip()),
    )


def leer_dotenv_clave(clave: str, defecto: str) -> str:
    """One non-PERSONA key of the repo `.env` (only the port is needed)."""
    ruta = RAIZ / ".env"
    if ruta.is_file():
        for linea in ruta.read_text().splitlines():
            k, _, v = linea.partition("=")
            if k.strip() == clave and v.strip():
                return v.strip().strip("'\"")
    return defecto


CFG = cargar()
