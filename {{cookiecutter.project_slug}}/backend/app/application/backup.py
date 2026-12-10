"""Database backup: dump the database and keep the dump in the storage bucket."""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from app.domain.files import BackupResult, DatabaseDumper, FileStorage

BACKUP_CONTENT_TYPE = "application/octet-stream"


class BackupService:
    """`run()` writes `<prefix>/<UTC timestamp>.dump`. Retention is the bucket's job
    (lifecycle rule), not the app's: see docs/03-technical/05-deployment/03-backup-restore.md."""

    def __init__(
        self,
        dumper: DatabaseDumper,
        storage: FileStorage,
        *,
        prefix: str = "backups",
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._dumper = dumper
        self._storage = storage
        self._prefix = prefix.strip("/")
        self._clock = clock

    def key_for(self, moment: datetime) -> str:
        return f"{self._prefix}/{moment.astimezone(UTC):%Y%m%dT%H%M%SZ}.dump"

    def run(self) -> BackupResult:
        moment = self._clock()
        key = self.key_for(moment)
        with tempfile.TemporaryDirectory(prefix="backup-") as tmp:
            dump = Path(tmp) / "db.dump"
            self._dumper.dump(dump)
            stored = self._storage.put_file(key, dump, BACKUP_CONTENT_TYPE)
        return BackupResult(key=key, size=stored.size, sha256=stored.sha256, created_at=moment)
