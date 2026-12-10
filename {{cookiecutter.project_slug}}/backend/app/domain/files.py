"""File storage: the port, its value types and the key layout rules.

The port is object-store shaped (key -> bytes), so the same code runs on MinIO locally,
GCS (S3 interoperability API with HMAC keys) or AWS S3. Adapters: app.infrastructure.storage.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from app.domain.errors import DomainError

MAX_KEY_LENGTH = 1024
# Longest presigned URL validity S3 and GCS both accept.
MAX_PRESIGN_SECONDS = 7 * 86_400


class InvalidStorageKeyError(DomainError):
    code = "invalid_storage_key"


@dataclass(frozen=True, slots=True)
class StoredFile:
    key: str
    sha256: str
    size: int
    content_type: str


class FileStorage(Protocol):
    """Private object store. Keys are `/`-separated paths (see `content_key`); an object is
    never public: hand a browser a `presigned_url`, never a bucket URL.

    Failures raise `ConnectorError` (service unreachable, denied) or `NotFoundError`
    (`get` of a missing key); no boto3/botocore exception crosses this port.
    """

    def put(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> StoredFile: ...

    def put_file(
        self, key: str, path: Path, content_type: str = "application/octet-stream"
    ) -> StoredFile:
        """Like `put` from a file on disk, read in blocks: memory does not grow with size."""
        ...

    def get(self, key: str) -> bytes: ...

    def get_to_file(self, key: str, path: Path) -> None:
        """Write the object to `path` in blocks, without loading it in memory."""
        ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None:
        """Delete the object; deleting a missing key is not an error."""
        ...

    def presigned_url(self, key: str, *, seconds: int, filename: str) -> str:
        """Time-limited GET URL (at most `MAX_PRESIGN_SECONDS`) that downloads as `filename`.
        Whoever holds the URL can download the object: hand it only to someone who may see it."""
        ...


class DatabaseDumper(Protocol):
    """Writes a restorable dump of the application database to a local file."""

    def dump(self, destination: Path) -> None: ...


@dataclass(frozen=True, slots=True)
class BackupResult:
    key: str
    size: int
    sha256: str
    created_at: datetime


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_key(key: str) -> str:
    """Reject keys that are empty, absolute, too long or climb out with `..`."""
    parts = key.split("/")
    if (
        not key
        or len(key) > MAX_KEY_LENGTH
        or key.startswith("/")
        or any(part in {"", ".", ".."} for part in parts)
    ):
        raise InvalidStorageKeyError(f"Clave de archivo inválida: {key!r}")
    return key


def content_key(namespace: str, data: bytes) -> str:
    """Content-addressed key `<namespace>/<sha256>`: storing the same bytes twice under the
    same namespace writes one object. Use the owner (tenant, project) as namespace."""
    return validate_key(f"{namespace}/{sha256_hex(data)}")
