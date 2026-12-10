#!/usr/bin/env python3
"""CLI of the persona harness: one action per call, state kept by the shared server.
Settings: tools/personas/config.py (PERSONA_* variables in .env.example).

  persona.py abrir --persona P-03 --usuario admin [--movil]
  persona.py -p P-03 ir /items | click <texto|testid|selector> | escribir <campo> <texto>
  persona.py -p P-03 elegir <campo> <opción> | subir <archivo> | captura <nombre>
  persona.py -p P-03 texto | descargar <texto|testid> | cerrar
  persona.py servidor iniciar|parar|estado
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import cliente


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("-p", "--persona", default=os.environ.get("PERSONA"))
    sub = ap.add_subparsers(dest="op", required=True)
    a = sub.add_parser("abrir")
    a.add_argument("--usuario", required=True)
    a.add_argument("--movil", action="store_true")
    a.add_argument("--ronda")
    a.add_argument("--clave")
    a.add_argument("--base")
    sub.add_parser("ir").add_argument("ruta")
    k = sub.add_parser("click")
    k.add_argument("objetivo")
    e = sub.add_parser("escribir")
    e.add_argument("campo")
    e.add_argument("texto")
    el = sub.add_parser("elegir")
    el.add_argument("campo")
    el.add_argument("opcion")
    s = sub.add_parser("subir")
    s.add_argument("archivo")
    s.add_argument("campo", nargs="?")
    c = sub.add_parser("captura")
    c.add_argument("nombre")
    c.add_argument("--viewport", action="store_true", help="solo la parte visible")
    sub.add_parser("texto").add_argument("--max", type=int, default=4000)
    d = sub.add_parser("descargar")
    d.add_argument("objetivo")
    sub.add_parser("cerrar")
    for sp in (k, e, el, s, d):
        sp.add_argument("--opcional", action="store_true", help="si el control no existe, sigue sin error")
    sv = sub.add_parser("servidor")
    sv.add_argument("accion", choices=["iniciar", "parar", "estado"])
    # allow `-p` after the subcommand too
    args, resto = ap.parse_known_args()
    if resto[:1] == ["-p"] or resto[:1] == ["--persona"]:
        args.persona = resto[1]
    cmd = {k: v for k, v in vars(args).items() if v is not None}
    if args.op == "servidor":
        if args.accion == "iniciar":
            cliente.iniciar()
        elif args.accion == "parar" and cliente.activo():
            cliente.llamar({"op": "parar"})
        print(json.dumps(cliente.llamar({"op": "ping"}) if cliente.activo() else {"activo": False}))
        return 0
    if not args.persona:
        sys.exit("falta --persona (o la variable PERSONA)")
    cliente.iniciar()
    res = cliente.llamar(cmd)
    texto = res.pop("texto", None)
    print(json.dumps(res, ensure_ascii=False))
    if texto is not None:
        print(texto)
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
