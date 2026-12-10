"""Tiny client of servidor.py (stdlib only), shared by persona.py and ola.py."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
from config import AQUI, CFG

DIR = CFG.dir
SOCK = DIR / "ctl.sock"
PY = AQUI / ".venv/bin/python"


def llamar(cmd: dict, timeout: float = 60) -> dict:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    s.connect(str(SOCK))
    s.sendall((json.dumps(cmd) + "\n").encode())
    buf = b""
    while not buf.endswith(b"\n"):
        trozo = s.recv(65536)
        if not trozo:
            break
        buf += trozo
    s.close()
    return json.loads(buf)


def activo() -> bool:
    try:
        llamar({"op": "ping"}, 3)
        return True
    except OSError:
        return False


def iniciar(esperar: float = 30) -> None:
    if activo():
        return
    DIR.mkdir(parents=True, exist_ok=True)
    SOCK.unlink(missing_ok=True)
    log = open(DIR / "servidor.log", "ab")
    subprocess.Popen([str(PY), str(AQUI / "servidor.py")], stdout=log, stderr=log,
                     start_new_session=True)
    fin = time.monotonic() + esperar
    while time.monotonic() < fin:
        if activo():
            return
        time.sleep(0.2)
    sys.exit(f"el servidor de personas no arrancó: ver {DIR / 'servidor.log'}")
