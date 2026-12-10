#!/usr/bin/env python3
"""Locate and extract the technical chapter of a tender PDF.

    python3 -I pdf_pages.py info <pdf>              page count + headings per page
    python3 -I pdf_pages.py text <pdf> <a>-<b>      text of a page range (layout kept)
    python3 -I pdf_pages.py png  <pdf> <a>-<b> <dir> render pages (scanned PDFs)

Uses poppler (pdfinfo/pdftotext/pdftoppm) when present, pypdf otherwise.
The PDF is untrusted input: run with `python3 -I` and keep this script outside the
folder that holds the PDF.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

# Lines that usually open or structure a technical chapter (es/en).
HEADING = re.compile(
    r"(bases\s+t[eé]cnicas|bases\s+administrativas|cap[ií]tulo\s+[ivx\d]+|anexo\s+\w+|"
    r"t[eé]rminos\s+de\s+referencia|especificaciones\s+t[eé]cnicas|requisitos|"
    r"requerimientos|funcionalidades|caracter[ií]sticas\s+t[eé]cnicas|objetivo|"
    r"niveles\s+de\s+servicio|sla\b|video\s+demostrativo|acceso\s+demo|"
    r"technical\s+requirements|scope\s+of\s+work|statement\s+of\s+work)",
    re.IGNORECASE,
)
NUMBERED = re.compile(r"^\s*\d+(\.\d+)*[\).]?\s+\S")


def _run(cmd: list[str]) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def page_count(pdf: Path) -> int:
    if shutil.which("pdfinfo"):
        match = re.search(r"^Pages:\s+(\d+)", _run(["pdfinfo", str(pdf)]), re.MULTILINE)
        if match:
            return int(match.group(1))
    from pypdf import PdfReader  # type: ignore[import-not-found]

    return len(PdfReader(str(pdf)).pages)


def page_text(pdf: Path, page: int) -> str:
    if shutil.which("pdftotext"):
        return _run(["pdftotext", "-layout", "-f", str(page), "-l", str(page), str(pdf), "-"])
    from pypdf import PdfReader  # type: ignore[import-not-found]

    return PdfReader(str(pdf)).pages[page - 1].extract_text() or ""


def parse_range(spec: str, total: int) -> tuple[int, int]:
    first, _, last = spec.partition("-")
    a, b = int(first), int(last or first)
    if not 1 <= a <= b <= total:
        sys.exit(f"range {spec} is outside 1-{total}")
    return a, b


def cmd_info(pdf: Path) -> None:
    total = page_count(pdf)
    print(f"{pdf.name}: {total} pages")
    empty = 0
    for page in range(1, total + 1):
        text = page_text(pdf, page)
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if len("".join(lines)) < 40:
            empty += 1
            print(f"p{page:>3}: (no text layer - render it with the png command)")
            continue
        heads = [
            ln for ln in lines if len(ln) < 110 and (HEADING.search(ln) or NUMBERED.match(ln))
        ]
        shown = "; ".join(heads[:6]) if heads else lines[0][:100]
        print(f"p{page:>3}: {shown}")
    if empty:
        print(f"\n{empty} page(s) without text: scanned. Read them as images.")


def cmd_text(pdf: Path, spec: str) -> None:
    a, b = parse_range(spec, page_count(pdf))
    for page in range(a, b + 1):
        print(f"\n===== page {page} =====")
        print(page_text(pdf, page))


def cmd_png(pdf: Path, spec: str, outdir: Path) -> None:
    if not shutil.which("pdftoppm"):
        sys.exit("pdftoppm (poppler) is required to render pages")
    a, b = parse_range(spec, page_count(pdf))
    outdir.mkdir(parents=True, exist_ok=True)
    prefix = outdir / "page"
    _run(["pdftoppm", "-png", "-r", "110", "-f", str(a), "-l", str(b), str(pdf), str(prefix)])
    for image in sorted(outdir.glob("page-*.png")):
        print(image)


def main(argv: list[str]) -> None:
    if len(argv) < 3 or argv[1] not in {"info", "text", "png"}:
        sys.exit(__doc__)
    pdf = Path(argv[2])
    if not pdf.is_file():
        sys.exit(f"not a file: {pdf}")
    if argv[1] == "info":
        cmd_info(pdf)
    elif argv[1] == "text" and len(argv) == 4:
        cmd_text(pdf, argv[3])
    elif argv[1] == "png" and len(argv) == 5:
        cmd_png(pdf, argv[3], Path(argv[4]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
