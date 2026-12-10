"""Database backup entrypoint (wiring root, like worker.py).

    python -m app.backup          # dump the database into the storage bucket

Writes `<APP_BACKUP_PREFIX>/<UTC timestamp>.dump` (pg_dump custom format). Schedule it from
Cloud Scheduler / a Cloud Run job; restore and retention: docs/03-technical/05-deployment/03-backup-restore.md.
"""

from __future__ import annotations

import sys

from app.composition import build_backup_service
from app.domain.errors import DomainError
from app.settings import load_settings


def main() -> int:
    try:
        result = build_backup_service(load_settings()).run()
    except DomainError as exc:
        print(f"backup failed: {exc.code}: {exc}", file=sys.stderr)
        return 1
    print(f"backup ok: {result.key} ({result.size} bytes, sha256 {result.sha256})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
