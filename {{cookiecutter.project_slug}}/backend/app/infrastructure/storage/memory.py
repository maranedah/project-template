"""In-memory twin of the S3 adapter, for tests and offline runs."""

from __future__ import annotations

import threading
from pathlib import Path
from urllib.parse import quote

from app.domain.errors import NotFoundError
from app.domain.files import MAX_PRESIGN_SECONDS, StoredFile, sha256_hex, validate_key


class InMemoryFileStorage:
    def __init__(self) -> None:
        self._objects: dict[str, tuple[bytes, str]] = {}
        self._lock = threading.Lock()

    def put(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> StoredFile:
        validate_key(key)
        with self._lock:
            self._objects[key] = (data, content_type)
        return StoredFile(key=key, sha256=sha256_hex(data), size=len(data), content_type=content_type)

    def put_file(
        self, key: str, path: Path, content_type: str = "application/octet-stream"
    ) -> StoredFile:
        return self.put(key, path.read_bytes(), content_type)

    def get(self, key: str) -> bytes:
        validate_key(key)
        with self._lock:
            found = self._objects.get(key)
        if found is None:
            raise NotFoundError(f"No existe el archivo {key}.")
        return found[0]

    def get_to_file(self, key: str, path: Path) -> None:
        path.write_bytes(self.get(key))

    def exists(self, key: str) -> bool:
        validate_key(key)
        with self._lock:
            return key in self._objects

    def delete(self, key: str) -> None:
        validate_key(key)
        with self._lock:
            self._objects.pop(key, None)

    def presigned_url(self, key: str, *, seconds: int, filename: str) -> str:
        if not self.exists(key):
            raise NotFoundError(f"No existe el archivo {key}.")
        seconds = min(seconds, MAX_PRESIGN_SECONDS)
        return f"memory://{key}?expires_in={seconds}&filename={quote(filename, safe='')}"

    def keys(self) -> list[str]:
        with self._lock:
            return sorted(self._objects)
