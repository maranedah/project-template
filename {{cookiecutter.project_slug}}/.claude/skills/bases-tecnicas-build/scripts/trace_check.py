#!/usr/bin/env python3
"""Check the compliance matrix before close-out.

    python3 trace_check.py docs/TRAZABILIDAD.md [--spec docs/SPEC.md] [--root .]

The matrix is a markdown table with the columns
    ID | Tipo | Requisito | Pantalla | API | Test | Estado
Reports: rows without a state, rows marked `cumple`/`equivalente` with no screen or no
test, test paths that do not exist, duplicated IDs, and (with --spec) requirement IDs
that appear in the spec but not in the matrix. Exit code 1 when anything is wrong.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ESTADOS = {"cumple", "equivalente", "parcial", "pendiente", "compromiso"}
# IDs such as 3.2-b, 3.10.4-a, D-07, RG-1, 5.1-c
ID_RE = re.compile(r"\b(?:\d+(?:\.\d+)+-[a-z]|[A-Z]{1,3}-\d{1,3})\b")


def rows(matrix: Path) -> list[dict[str, str]]:
    header: list[str] | None = None
    out: list[dict[str, str]] = []
    for line in matrix.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            header = None  # a matrix may be split in several tables, one per section
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = [c.lower() for c in cells]
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        out.append(dict(zip(header, cells, strict=False)))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args()

    problems: list[str] = []
    seen: dict[str, int] = {}
    counts: dict[str, int] = {}
    for row in rows(args.matrix):
        rid = row.get("id", "")
        estado = row.get("estado", "").lower()
        seen[rid] = seen.get(rid, 0) + 1
        counts[estado] = counts.get(estado, 0) + 1
        if estado not in ESTADOS:
            problems.append(f"{rid}: estado '{estado or '(vacío)'}' no es uno de {sorted(ESTADOS)}")
            continue
        if estado in {"cumple", "equivalente"}:
            if row.get("pantalla", "") in {"", "—", "-"}:
                problems.append(f"{rid}: marcado {estado} sin pantalla")
            test = row.get("test", "")
            if test in {"", "—", "-"}:
                problems.append(f"{rid}: marcado {estado} sin test")
            else:
                for path in re.split(r"[,\s]+", test):
                    file = path.split("::")[0]
                    if file and not (args.root / file).exists():
                        problems.append(f"{rid}: test inexistente: {file}")
    problems += [f"{rid}: ID repetido {n} veces" for rid, n in seen.items() if n > 1]

    if args.spec:
        in_spec = set(ID_RE.findall(args.spec.read_text(encoding="utf-8")))
        missing = sorted(in_spec - set(seen))
        problems += [f"{rid}: está en la especificación y no en la matriz" for rid in missing]

    total = sum(counts.values())
    print(f"{total} requisitos: " + ", ".join(f"{k or '(vacío)'}={v}" for k, v in sorted(counts.items())))
    for problem in problems:
        print("  ✗", problem)
    if not problems:
        print("  ✓ matriz consistente")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
