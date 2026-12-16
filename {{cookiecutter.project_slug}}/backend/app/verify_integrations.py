"""Check every configured integration from inside the deployed environment.

    python -m app.verify_integrations [name ...] [layer flags]

Uses the same adapters and settings (APP_*) as the API and the worker. Prints, per
integration, OK / WARN / FAIL / SKIPPED without showing secrets, and exits 1 when any
check fails. Never writes to the database. Run it locally (`make verify-integrations`)
and as a Cloud Run job after each deploy.

Each optional layer contributes one module `app.infrastructure.<layer>.check` with:
    NAME: str
    def add_arguments(parser: argparse.ArgumentParser) -> None   (optional)
    def check(settings: Settings, report: Report, args: argparse.Namespace) -> None
"""

from __future__ import annotations

import argparse
import importlib
import sys
from types import ModuleType

from app.infrastructure.connectors.report import Report
from app.settings import load_settings

# Rendered by cookiecutter: only the layers this project was generated with.
CHECK_MODULES: list[str] = [
{%- if cookiecutter.mail != "none" %}
    "app.infrastructure.mail.check",
{%- endif %}
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" or cookiecutter.use_google == "yes" %}
    "app.infrastructure.auth.check",
{%- endif %}
{%- if cookiecutter.use_storage == "yes" %}
    "app.infrastructure.storage.check",
{%- endif %}
{%- if cookiecutter.use_firmagob == "yes" %}
    "app.infrastructure.signature.check",
{%- endif %}
]


def _load() -> list[ModuleType]:
    return [importlib.import_module(name) for name in CHECK_MODULES]


def main(argv: list[str] | None = None) -> int:
    modules = _load()
    parser = argparse.ArgumentParser(prog="python -m app.verify_integrations")
    parser.add_argument("names", nargs="*", help=f"subset of: {[m.NAME for m in modules]}")
    for module in modules:
        if hasattr(module, "add_arguments"):
            module.add_arguments(parser)
    args = parser.parse_args(argv)
    settings = load_settings()
    report = Report()
    if not modules:
        report.line("SKIPPED", "all", "this project has no external integrations")
    for module in modules:
        if args.names and module.NAME not in args.names:
            continue
        try:
            module.check(settings, report, args)
        except Exception as exc:  # noqa: BLE001 — a crashing check is a failed check, not a traceback
            report.line("FAIL", module.NAME, f"{type(exc).__name__}: {exc}")
    return 1 if report.failures else 0


if __name__ == "__main__":
    sys.exit(main())
