"""File use cases: content-addressed uploads and temporary download links."""

from __future__ import annotations

from app.domain.files import FileStorage, StoredFile, content_key, validate_key


class FileService:
    def __init__(self, storage: FileStorage) -> None:
        self._storage = storage

    def store(self, namespace: str, data: bytes, content_type: str) -> StoredFile:
        """Store `data` under `<namespace>/<sha256>`; identical bytes are written once."""
        key = content_key(namespace, data)
        if self._storage.exists(key):
            # Same key means same bytes: skip the upload, report what is already there.
            return StoredFile(
                key=key,
                sha256=key.rsplit("/", 1)[1],
                size=len(data),
                content_type=content_type,
            )
        return self._storage.put(key, data, content_type)

    def read(self, key: str) -> bytes:
        return self._storage.get(validate_key(key))

    def download_url(self, key: str, *, filename: str, seconds: int = 300) -> str:
        return self._storage.presigned_url(validate_key(key), seconds=seconds, filename=filename)

    def remove(self, key: str) -> None:
        self._storage.delete(validate_key(key))
