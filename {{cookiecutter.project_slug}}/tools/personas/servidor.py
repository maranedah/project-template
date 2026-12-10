"""One shared headless Chrome, one isolated browser context per persona.

Runs in the background (``persona.py`` starts it on demand), holds every persona's
context alive between CLI calls and answers JSON lines on a unix socket.
Chrome's CDP endpoint is written to <state dir>/endpoint (config.py).
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import os
import re
import sys
import time
from pathlib import Path

from playwright.async_api import Browser, BrowserContext, Page, async_playwright

from config import CFG, RAIZ

DIR = CFG.dir
SOCK = DIR / "ctl.sock"
BASE = CFG.base
LISTO = CFG.listo
TIMEOUT = 20_000
ESPERA = contextvars.ContextVar("espera", default=8.0)  # seconds to find a control
CHROME = CFG.chrome


def ronda_vigente() -> str:
    rondas = sorted(CFG.salida.glob("ronda-*"), key=lambda p: int(p.name[6:] or 0))
    return rondas[-1].name if rondas else "ronda-1"


class Persona:
    def __init__(self, id: str, ctx: BrowserContext, page: Page, ronda: str, base: str):
        self.id, self.ctx, self.page, self.base = id, ctx, page, base
        self.dir = CFG.salida / ronda / "capturas" / id
        self.n = 0
        self.errores: list[str] = []
        self.lock = asyncio.Lock()
        page.on("pageerror", lambda e: self.errores.append(f"js: {e}"[:200]))
        page.on("response", lambda r: self.errores.append(f"{r.status} {r.url}"[:200])
                if r.status >= 500 else None)


personas: dict[str, Persona] = {}
browser: Browser


def candidatos(p: Page, objetivo: str, *, campo: bool = False):
    """Locators to try, in the suite's order: data-testid, css/id, Spanish text/label."""
    c = [p.locator(f'[data-testid="{objetivo}"]')]
    if re.search(r"[#.\[>:=/]|^[a-z]+\s", objetivo) or objetivo.startswith(("css=", "text=")):
        c.append(p.locator(objetivo))
    if campo:
        c += [p.get_by_label(objetivo), p.get_by_placeholder(objetivo), p.locator(f'[name="{objetivo}"]')]
    else:
        for exacto in (True, False):  # an exact name beats a substring («Información sobre X»)
            c += [p.get_by_role(r, name=objetivo, exact=exacto) for r in ("button", "link", "tab")]
            c += [p.get_by_label(objetivo, exact=exacto), p.get_by_text(objetivo, exact=exacto)]
    return c


async def resolver(p: Page, objetivo: str, *, campo: bool = False):
    fin = time.monotonic() + ESPERA.get()
    while True:
        for loc in candidatos(p, objetivo, campo=campo):
            try:
                n = await loc.count()
                for i in range(min(n, 5)):
                    if await loc.nth(i).is_visible():
                        return loc.nth(i)
            except Exception:
                continue
        if time.monotonic() > fin:
            raise LookupError(f"no encuentro «{objetivo}»")
        await asyncio.sleep(0.25)


async def esperar_lista(p: Page) -> None:
    try:
        await p.wait_for_selector(LISTO, state="attached", timeout=TIMEOUT)
    except Exception:
        pass


async def estado(P: Persona, **extra) -> dict:
    p = P.page
    return {"ok": True, "url": p.url.replace(P.base, "") or "/", "titulo": await p.title(),
            "errores": len(P.errores), **extra}


async def ejecutar(cmd: dict) -> dict:
    op, id = cmd["op"], cmd.get("persona")
    if op == "ping":
        return {"ok": True, "personas": sorted(personas), "pid": os.getpid()}
    if op == "parar":
        asyncio.get_running_loop().call_later(0.2, lambda: os._exit(0))
        return {"ok": True}
    if op == "abrir":
        if id in personas:
            await personas.pop(id).ctx.close()
        movil = cmd.get("movil")
        base = cmd.get("base") or BASE
        ctx = await browser.new_context(
            ignore_https_errors=True, locale=CFG.locale, timezone_id=CFG.timezone,
            viewport={"width": 390, "height": 844} if movil else {"width": 1440, "height": 900},
            is_mobile=bool(movil), has_touch=bool(movil), device_scale_factor=2 if movil else 1,
            accept_downloads=True)
        ctx.set_default_timeout(TIMEOUT)
        P = Persona(id, ctx, await ctx.new_page(), cmd.get("ronda") or ronda_vigente(), base)
        personas[id] = P
        usuario = cmd["usuario"]
        correo = usuario if "@" in usuario else f"{usuario}@{CFG.dominio}"
        clave = cmd.get("clave") or CFG.clave
        t0 = time.monotonic()
        for intento in range(2):
            await P.page.goto(base + CFG.login_ruta)
            await P.page.fill(CFG.sel_email, correo)
            await P.page.fill(CFG.sel_clave, clave)
            await P.page.click(CFG.sel_enviar)
            try:
                if CFG.destino_login:
                    await P.page.wait_for_url(CFG.destino_login, timeout=TIMEOUT)
                else:
                    await P.page.wait_for_url(
                        lambda u: not u.split("?")[0].rstrip("/").endswith(CFG.login_ruta.rstrip("/")),
                        timeout=TIMEOUT)
                break
            except Exception:
                if intento:
                    msg = await P.page.locator(CFG.sel_error).all_inner_texts()
                    return {"ok": False, "error": f"ingreso fallido: {msg or P.page.url}"}
                await asyncio.sleep(5)
        await esperar_lista(P.page)
        return await estado(P, ms=round((time.monotonic() - t0) * 1000))
    P = personas.get(id)
    if P is None:
        return {"ok": False, "error": f"{id} no tiene sesión: usa «abrir» primero"}
    async with P.lock:
        p = P.page
        if op == "cerrar":
            await P.ctx.close()
            personas.pop(id, None)
            return {"ok": True}
        if op == "ir":
            ruta = cmd["ruta"]
            t0 = time.monotonic()
            r = await p.goto(ruta if ruta.startswith("http") else P.base + ruta)
            await esperar_lista(p)
            ms = round((time.monotonic() - t0) * 1000)
            return await estado(P, ms=ms, http=r.status if r else None)
        if op == "click":
            loc = await resolver(p, cmd["objetivo"])
            antes = p.url
            enlace = await loc.evaluate("e => { const a = e.closest('a[href]'); return !!a && !a.target && "
                                        "!a.hasAttribute('download') && !a.getAttribute('href').startsWith('#') }")
            t0 = time.monotonic()
            await loc.click()
            if enlace:
                try:
                    await p.wait_for_url(lambda u: u != antes, timeout=TIMEOUT)
                    await esperar_lista(p)
                except Exception:
                    pass
            else:
                await asyncio.sleep(0.25)  # dialog, tab or menu opening
            return await estado(P, ms=round((time.monotonic() - t0) * 1000))
        if op == "escribir":
            await (await resolver(p, cmd["campo"], campo=True)).fill(cmd["texto"])
            try:
                await p.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                pass
            return await estado(P)
        if op == "elegir":
            loc = await resolver(p, cmd["campo"], campo=True)
            if await loc.evaluate("e => e.tagName") == "SELECT":
                await loc.select_option(label=cmd["opcion"])
            else:
                await loc.click()
                await p.get_by_role("option", name=cmd["opcion"]).first.click()
            return await estado(P)
        if op == "subir":
            arch = str(Path(cmd["archivo"]).resolve())
            campo = cmd.get("campo")
            loc = (await resolver(p, campo, campo=True)) if campo else p.locator('input[type="file"]').first
            await loc.set_input_files(arch)
            return await estado(P)
        if op == "captura":
            P.dir.mkdir(parents=True, exist_ok=True)
            P.n += 1
            nombre = re.sub(r"[^\w.-]+", "-", cmd["nombre"]).strip("-")
            f = P.dir / f"{P.n:02d}-{nombre}.png"
            await p.screenshot(path=str(f), full_page=not cmd.get("viewport"))
            return await estado(P, archivo=str(f.relative_to(RAIZ)))
        if op == "texto":
            main = p.locator("main").first
            loc = main if await main.count() else p.locator("body")
            txt = await loc.inner_text()
            txt = re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", txt)).strip()
            mx = int(cmd.get("max") or 4000)
            return await estado(P, texto=txt[:mx] + (f"\n[... {len(txt) - mx} caracteres más]" if len(txt) > mx else ""))
        if op == "descargar":
            d = P.dir / "descargas"
            d.mkdir(parents=True, exist_ok=True)
            loc = await resolver(p, cmd["objetivo"])
            async with p.expect_download(timeout=TIMEOUT) as info:
                await loc.click()
            dl = await info.value
            f = d / dl.suggested_filename
            await dl.save_as(f)
            return await estado(P, archivo=str(f.relative_to(RAIZ)), bytes=f.stat().st_size)
    return {"ok": False, "error": f"operación desconocida {op}"}


async def atender(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
    try:
        cmd = json.loads(await r.readline())
        ESPERA.set(1.5 if cmd.get("opcional") else 8.0)
        try:
            res = await ejecutar(cmd)
        except LookupError as e:
            res = ({"ok": True, "omitido": True} if cmd.get("opcional")
                   else {"ok": False, "error": f"LookupError: {e}"})
        except Exception as e:  # reported to the persona, never crashes the server
            res = {"ok": False, "error": f"{type(e).__name__}: {str(e).splitlines()[0][:300]}"}
        w.write((json.dumps(res, ensure_ascii=False) + "\n").encode())
        await w.drain()
    finally:
        w.close()


async def main() -> None:
    global browser
    DIR.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        if not CHROME:
            sys.exit("no hay Chrome: instala google-chrome/chromium o fija PERSONA_CHROME")
        browser = await pw.chromium.launch(
            executable_path=CHROME, headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", f"--lang={CFG.locale}",
                  "--remote-debugging-port=0", "--ignore-certificate-errors"])
        (DIR / "endpoint").write_text(await _cdp_endpoint())
        (DIR / "pid").write_text(str(os.getpid()))
        SOCK.unlink(missing_ok=True)
        srv = await asyncio.start_unix_server(atender, path=str(SOCK))
        print("listo", SOCK, flush=True)
        async with srv:
            await srv.serve_forever()


async def _cdp_endpoint() -> str:
    """ws endpoint of the Chrome playwright launched (from DevToolsActivePort)."""
    import psutil
    me = psutil.Process()
    for _ in range(50):
        for c in me.children(recursive=True):
            try:
                cl = c.cmdline()
            except psutil.Error:
                continue
            if cl and "chrome" in cl[0] and "--type=" not in " ".join(cl):
                d = next((a.split("=", 1)[1] for a in cl if a.startswith("--user-data-dir=")), "")
                f = Path(d) / "DevToolsActivePort"
                if f.exists():
                    port, path = f.read_text().split("\n")[:2]
                    return f"ws://127.0.0.1:{port}{path}"
        await asyncio.sleep(0.1)
    return ""


if __name__ == "__main__":
    asyncio.run(main())
    sys.exit(0)
