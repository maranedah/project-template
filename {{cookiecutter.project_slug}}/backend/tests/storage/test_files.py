"""File storage: key rules, the use cases and the in-memory twin."""

import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from app.application.backup import BackupService
from app.application.files import FileService
from app.domain.errors import NotFoundError
from app.domain.files import (
    InvalidStorageKeyError,
    content_key,
    sha256_hex,
    validate_key,
)
from app.infrastructure.storage.memory import InMemoryFileStorage


class KeyTests(unittest.TestCase):
    def test_valid_keys(self) -> None:
        self.assertEqual(validate_key("tenant/abc"), "tenant/abc")

    def test_invalid_keys(self) -> None:
        for key in ["", "/abs", "a//b", "a/../b", "a/./b", "x" * 1025, "a/"]:
            with self.subTest(key=key), self.assertRaises(InvalidStorageKeyError):
                validate_key(key)

    def test_content_key_is_namespace_and_hash(self) -> None:
        self.assertEqual(content_key("org-1", b"hello"), f"org-1/{sha256_hex(b'hello')}")


class InMemoryStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.storage = InMemoryFileStorage()

    def test_put_get_exists_delete(self) -> None:
        stored = self.storage.put("a/b", b"data", "text/plain")
        self.assertEqual((stored.size, stored.sha256), (4, sha256_hex(b"data")))
        self.assertTrue(self.storage.exists("a/b"))
        self.assertEqual(self.storage.get("a/b"), b"data")
        self.storage.delete("a/b")
        self.storage.delete("a/b")  # deleting twice is not an error
        self.assertFalse(self.storage.exists("a/b"))

    def test_get_missing_is_not_found(self) -> None:
        with self.assertRaises(NotFoundError):
            self.storage.get("a/missing")

    def test_files_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "in", Path(tmp) / "out"
            source.write_bytes(b"payload")
            self.storage.put_file("k/v", source)
            self.storage.get_to_file("k/v", target)
            self.assertEqual(target.read_bytes(), b"payload")

    def test_presigned_url_names_the_download(self) -> None:
        self.storage.put("k/v", b"x")
        url = self.storage.presigned_url("k/v", seconds=10**9, filename="informe final.pdf")
        self.assertIn("informe%20final.pdf", url)
        self.assertIn("expires_in=604800", url)  # capped at 7 days


class FileServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.storage = InMemoryFileStorage()
        self.service = FileService(self.storage)

    def test_same_bytes_are_stored_once(self) -> None:
        first = self.service.store("org", b"same", "text/plain")
        second = self.service.store("org", b"same", "text/plain")
        self.assertEqual(first.key, second.key)
        self.assertEqual(self.storage.keys(), [first.key])
        self.assertEqual(self.service.read(first.key), b"same")

    def test_namespaces_do_not_share_objects(self) -> None:
        a = self.service.store("org-a", b"same", "text/plain")
        b = self.service.store("org-b", b"same", "text/plain")
        self.assertNotEqual(a.key, b.key)

    def test_remove(self) -> None:
        stored = self.service.store("org", b"x", "text/plain")
        self.service.remove(stored.key)
        self.assertFalse(self.storage.exists(stored.key))


class _FakeDumper:
    def __init__(self) -> None:
        self.calls = 0

    def dump(self, destination: Path) -> None:
        self.calls += 1
        destination.write_bytes(b"PGDMP-fake")


class BackupServiceTests(unittest.TestCase):
    def test_dump_is_stored_under_a_timestamped_key(self) -> None:
        storage, dumper = InMemoryFileStorage(), _FakeDumper()
        moment = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)
        service = BackupService(dumper, storage, prefix="/backups/", clock=lambda: moment)
        result = service.run()
        self.assertEqual(result.key, "backups/20260304T050607Z.dump")
        self.assertEqual(storage.get(result.key), b"PGDMP-fake")
        self.assertEqual((result.size, dumper.calls), (10, 1))
        self.assertEqual(result.sha256, sha256_hex(b"PGDMP-fake"))


if __name__ == "__main__":
    unittest.main()
