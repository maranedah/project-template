"""`DatabaseDumper` with `pg_dump` (custom format, restorable with `pg_restore`).

The password travels in PGPASSWORD, never on the command line. The client major version must
equal the server's (a dump made by a newer pg_dump does not restore on an older server): the
backend image installs postgresql-client-16 to match the compose `db` image.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from sqlalchemy.engine import make_url

from app.domain.errors import ConnectorError

TIMEOUT_SECONDS = 3600


class PgDumpDumper:
    def __init__(self, database_url: str) -> None:
        self._url = make_url(database_url)

    def dump(self, destination: Path) -> None:
        url = self._url
        env = {**os.environ, "PGPASSWORD": url.password or ""}
        cmd = [
            "pg_dump", "--format=custom", "--compress=6", "--no-owner", "--no-privileges",
            "--host", url.host or "localhost",
            "--port", str(url.port or 5432),
            "--username", url.username or "",
            "--dbname", url.database or "",
            "--file", str(destination),
        ]  # fmt: skip
        try:
            result = subprocess.run(
                cmd, env=env, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ConnectorError(f"pg_dump no se pudo ejecutar: {exc}", code="backup_pg_dump") from exc
        if result.returncode != 0:
            raise ConnectorError(
                f"pg_dump terminó con error: {result.stderr.strip()[:500]}", code="backup_pg_dump"
            )
        listing = subprocess.run(
            ["pg_restore", "--list", str(destination)],
            capture_output=True, text=True, timeout=300, check=False,
        )
        if listing.returncode != 0:
            raise ConnectorError(
                "El respaldo generado no se puede leer con pg_restore.", code="backup_unreadable"
            )
