"""S3 adapter without a network: botocore's Stubber answers, signing is local."""

import io
import unittest
from typing import Any

from botocore.exceptions import ClientError
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.domain.errors import ConnectorError, NotFoundError
from app.infrastructure.storage.s3 import S3FileStorage


def _storage(public: str | None = None) -> S3FileStorage:
    return S3FileStorage(
        bucket="bkt",
        endpoint="http://minio:9000",
        access_key="ak",
        secret_key="sk-secret",
        region="us-east-1",
        public_endpoint=public,
    )


class S3AdapterTests(unittest.TestCase):
    def test_put_sends_content_md5_and_reports_hash(self) -> None:
        storage = _storage()
        with Stubber(storage.client) as stub:
            stub.add_response(
                "put_object",
                {},
                {
                    "Bucket": "bkt",
                    "Key": "ns/k",
                    "Body": b"abc",
                    "ContentType": "text/plain",
                    "ContentMD5": "kAFQmDzST7DWlj99KOF/cg==",
                },
            )
            stored = storage.put("ns/k", b"abc", "text/plain")
        self.assertEqual(stored.size, 3)
        self.assertTrue(stored.sha256.startswith("ba7816bf"))

    def test_exists_false_on_404_and_error_otherwise(self) -> None:
        storage = _storage()
        with Stubber(storage.client) as stub:
            stub.add_client_error("head_object", http_status_code=404, service_error_code="404")
            self.assertFalse(storage.exists("ns/k"))
            stub.add_client_error("head_object", http_status_code=403, service_error_code="403")
            with self.assertRaises(ConnectorError):
                storage.exists("ns/k")

    def test_get_returns_body_and_maps_missing_key(self) -> None:
        storage = _storage()
        body: Any = StreamingBody(io.BytesIO(b"hello"), 5)
        with Stubber(storage.client) as stub:
            stub.add_response("get_object", {"Body": body}, {"Bucket": "bkt", "Key": "ns/k"})
            self.assertEqual(storage.get("ns/k"), b"hello")
            stub.add_client_error("get_object", http_status_code=404, service_error_code="NoSuchKey")
            with self.assertRaises(NotFoundError):
                storage.get("ns/k")

    def test_client_errors_never_leak_boto_types(self) -> None:
        storage = _storage()
        with Stubber(storage.client) as stub:
            stub.add_client_error("delete_object", http_status_code=500, service_error_code="X")
            with self.assertRaises(ConnectorError) as raised:
                storage.delete("ns/k")
        self.assertNotIsInstance(raised.exception, ClientError)

    def test_presigned_url_is_signed_for_the_public_host(self) -> None:
        url = _storage(public="http://localhost:9200").presigned_url(
            "ns/k", seconds=60, filename="a b.pdf"
        )
        self.assertTrue(url.startswith("http://localhost:9200/bkt/ns/k?"))
        self.assertIn("X-Amz-Signature=", url)
        self.assertIn("a%2520b.pdf", url)
        self.assertNotIn("sk-secret", url)


if __name__ == "__main__":
    unittest.main()
