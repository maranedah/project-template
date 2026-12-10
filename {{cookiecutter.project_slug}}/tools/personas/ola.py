#!/usr/bin/env python3
"""Scripted load wave: N personas (one browser context each) repeat a typical journey.

Run under the browser lock (path: PERSONA_LOCK, default /tmp/<namespace>-browser.lock):
  flock -w 1800 <lock> tools/personas/.venv/bin/python tools/personas/ola.py -n 10 -d 300

Users and journey come from the wave file (PERSONA_WAVE_FILE, default wave.json; start from
wave.example.json). Read-only: steps that would change data are listed under "saltados" in
the file and never run. Reports Chrome PSS, available RAM, latency, errors,
CPU of PERSONA_CONTAINERS. Aborts if available RAM drops under 2 GB.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import statistics
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil

import cliente
from config import CFG

RONDA = "_ola"
MIN_MB = 2048
def cargar_ola() -> dict:
    if not CFG.ola.is_file():
        raise SystemExit(f"falta el archivo de la ola {CFG.ola}: copia wave.example.json a wave.json")
    return json.loads(CFG.ola.read_text())


OLA = cargar_ola()
USUARIOS = [u["usuario"] for u in OLA["usuarios"]]   # order matters: any prefix is a varied wave
MOVIL = {u["usuario"] for u in OLA["usuarios"] if u.get("movil")}
SALTADOS = OLA.get("saltados", [])
NAV = {s["paso"] for s in OLA["jornada"] if s.get("nav")}


def jornada(u: str) -> list[tuple[str, dict]]:
    sust = {"usuario": u, "fila": "-fila-movil" if u in MOVIL else "-enlace"}
    pasos = []
    for s in OLA["jornada"]:
        cmd = {k: (v.format_map(sust) if isinstance(v, str) else v)
               for k, v in s.items() if k not in ("paso", "nav")}
        pasos.append((s["paso"], cmd))
    return pasos


def pss_mb(pid: int) -> tuple[float, float]:
    """(chrome tree PSS, whole tree PSS incl. python + node driver) in MB."""
    try:
        raiz = psutil.Process(pid)
        todos = [raiz, *raiz.children(recursive=True)]
    except psutil.Error:
        return 0.0, 0.0
    chrome = total = 0.0
    for p in todos:
        try:
            kb = int(re.search(r"Pss:\s+(\d+)", Path(f"/proc/{p.pid}/smaps_rollup").read_text()).group(1))
            total += kb / 1024
            if "chrome" in (p.exe() or ""):
                chrome += kb / 1024
        except (OSError, AttributeError, psutil.Error):
            continue
    return chrome, total


def disponible_mb() -> float:
    for linea in Path("/proc/meminfo").read_text().splitlines():
        if linea.startswith("MemAvailable"):
            return int(linea.split()[1]) / 1024
    return 0.0


def cpu_contenedores() -> dict[str, float]:
    try:
        out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.CPUPerc}}"],
                             capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return {}
    r = {}
    for linea in out.splitlines():
        n, _, c = linea.partition(" ")
        if n in CFG.contenedores:
            r[n] = float(c.strip("%") or 0)
    return r


def pct(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(q * (len(xs) - 1)))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", "--contextos", type=int, default=10)
    ap.add_argument("-d", "--duracion", type=int, default=300, help="segundos")
    ap.add_argument("--pausa", type=float, default=1.0, help="pausa entre pasos (s)")
    ap.add_argument("--base")
    a = ap.parse_args()

    if cliente.activo():
        cliente.llamar({"op": "parar"})
        time.sleep(1.5)
    cliente.iniciar()
    pid = cliente.llamar({"op": "ping"})["pid"]
    fin = time.monotonic() + a.duracion
    parar = threading.Event()
    muestras: list[dict] = []
    lat: list[tuple[str, float, float, bool]] = []   # (paso, ms de navegación, ida y vuelta, es_nav)
    errores: list[str] = []
    omitidos = 0
    lock = threading.Lock()

    def muestrear() -> None:
        while not parar.is_set():
            c, t = pss_mb(pid)
            d = disponible_mb()
            muestras.append({"t": time.monotonic(), "pss_chrome": c, "pss_arbol": t, "disp": d})
            if d < MIN_MB:
                errores.append(f"ABORTADO: RAM disponible {d:.0f} MB < {MIN_MB}")
                parar.set()
            parar.wait(5)

    def cpu() -> None:
        while not parar.is_set():
            muestras.append({"cpu": cpu_contenedores()})

    def persona(i: int) -> None:
        nonlocal omitidos
        u = USUARIOS[i % len(USUARIOS)]
        pid_ = f"W-{i + 1:02d}"
        r = cliente.llamar({"op": "abrir", "persona": pid_, "usuario": u, "movil": u in MOVIL,
                            "ronda": RONDA, **({"base": a.base} if a.base else {})}, 90)
        if not r.get("ok"):
            with lock:
                errores.append(f"{pid_} {u} abrir: {r.get('error')}")
            return
        vistos = 0
        while time.monotonic() < fin and not parar.is_set():
            for paso, cmd in jornada(u):
                if time.monotonic() >= fin or parar.is_set():
                    break
                t0 = time.monotonic()
                try:
                    r = cliente.llamar({**cmd, "persona": pid_}, 90)
                except Exception as e:
                    r = {"ok": False, "error": str(e)}
                rt = (time.monotonic() - t0) * 1000
                with lock:
                    if not r.get("ok"):
                        errores.append(f"{pid_} {u} {paso}: {r.get('error')}")
                    elif r.get("omitido"):
                        omitidos += 1
                    else:
                        lat.append((paso, r.get("ms", 0) or 0, rt, paso in NAV))
                    if r.get("ok") and r.get("errores", 0) > vistos:
                        errores.append(f"{pid_} {u} {paso}: {r['errores'] - vistos} error(es) 5xx/js")
                        vistos = r["errores"]
                time.sleep(a.pausa)
        cliente.llamar({"op": "cerrar", "persona": pid_})

    hilos = [threading.Thread(target=muestrear, daemon=True), threading.Thread(target=cpu, daemon=True)]
    for h in hilos:
        h.start()
    t0 = time.monotonic()
    with ThreadPoolExecutor(a.contextos) as ex:
        list(ex.map(persona, range(a.contextos)))
    dur = time.monotonic() - t0
    parar.set()
    for h in hilos:
        h.join(timeout=35)
    cliente.llamar({"op": "parar"})
    shutil.rmtree(CFG.salida / RONDA, ignore_errors=True)

    ms = [x[1] for x in lat if x[3] and x[1]]
    rt = [x[2] for x in lat]
    pc = [m["pss_chrome"] for m in muestras if "pss_chrome" in m and m["pss_chrome"]]
    pt = [m["pss_arbol"] for m in muestras if "pss_arbol" in m and m["pss_arbol"]]
    dm = [m["disp"] for m in muestras if "disp" in m]
    cp: dict[str, list[float]] = {}
    for m in muestras:
        for k, v in m.get("cpu", {}).items():
            cp.setdefault(k, []).append(v)
    res = {
        "contextos": a.contextos, "duracion_s": round(dur), "pasos": len(lat), "omitidos": omitidos,
        "pss_chrome_mb": {"pico": round(max(pc, default=0)), "media": round(statistics.fmean(pc) if pc else 0)},
        "pss_arbol_mb": {"pico": round(max(pt, default=0)), "media": round(statistics.fmean(pt) if pt else 0)},
        "disponible_min_mb": round(min(dm, default=0)),
        "navegacion_ms": {"p50": round(pct(ms, .5)), "p95": round(pct(ms, .95)), "n": len(ms)},
        "accion_ida_vuelta_ms": {"p50": round(pct(rt, .5)), "p95": round(pct(rt, .95))},
        "por_paso_p50_p95": {p: [round(pct([x[1] or x[2] for x in lat if x[0] == p], .5)),
                                 round(pct([x[1] or x[2] for x in lat if x[0] == p], .95))]
                             for p in dict.fromkeys(x[0] for x in lat)},
        "cpu_pico_pct": {k: max(v) for k, v in cp.items()},
        "errores": len(errores), "detalle_errores": errores[:15],
        "saltados_por_cambiar_datos": SALTADOS,
    }
    Path(cliente.DIR / f"ola-{a.contextos}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print(json.dumps(res, indent=1, ensure_ascii=False))
    return 1 if any("ABORTADO" in e for e in errores) else 0


if __name__ == "__main__":
    raise SystemExit(main())
