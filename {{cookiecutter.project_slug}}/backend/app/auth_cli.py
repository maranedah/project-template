"""Auth CLI (a wiring root, like composition.py and worker.py).

    python -m app.auth_cli create-admin --email you@example.com [--name "Your Name"]

The password comes from --password, the ADMIN_PASSWORD env var or a prompt (never echoed).
Running it again for the same e-mail resets that account's password and makes it an admin.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from app.composition import build_auth_service, build_engine
from app.domain.errors import DomainError
from app.domain.models import ValidationError
from app.settings import load_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.auth_cli")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin", help="create (or reset) an administrator account")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", default="Administrador")
    admin.add_argument("--password", default=os.environ.get("ADMIN_PASSWORD"))
    args = parser.parse_args(argv)

    password = args.password or getpass.getpass("Password: ")
    settings = load_settings()
    service = build_auth_service(settings, build_engine(settings))
    try:
        user = service.create_admin(args.email, args.name, password)
    except (ValidationError, DomainError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"admin ready: {user.email}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
