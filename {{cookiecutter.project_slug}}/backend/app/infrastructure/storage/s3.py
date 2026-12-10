"""`FileStorage` over the S3 API (boto3): MinIO locally, Google Cloud Storage through its
interoperability API (HMAC keys), AWS S3 or any S3-compatible service.

- Objects are never given an ACL: they inherit the bucket's private policy (Public Access
  Prevention on GCS, Block Public Access on AWS). Browsers get presigned URLs.
- Every `put_object` carries `Content-MD5`, which AWS, GCS and MinIO verify. Multipart
  uploads (`put_file`) are followed by a size check.
- With a custom endpoint (MinIO, GCS) boto3's "flexible" checksums (`x-amz-checksum-*`,
  `aws-chunked` bodies) are sent only when an operation requires them: GCS rejects them.
- `public_endpoint`: host used to sign download URLs when the browser reaches the store at
  a different address than the backend does (compose: `minio:9000` vs `localhost:<port>`).
"""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.domain.errors import ConnectorError, NotFoundError
from app.domain.files import MAX_PRESIGN_SECONDS, StoredFile, validate_key

BLOCK = 8 * 1024 * 1024
_MISSING = {"404", "NoSuchKey", "NotFound"}


class S3FileStorage:
    def __init__(
        self,
        *,
        bucket: str,
        endpoint: str | None,
        access_key: str | None,
        secret_key: str | None,
        region: str,
        public_endpoint: str | None = None,
    ) -> None:
        self._bucket = bucket
        endpoint = endpoint or None
        checksums: Literal["when_supported", "when_required"] = (
            "when_required" if endpoint else "when_supported"
        )
        config = Config(
            signature_version="s3v4",
            s3={"addressing_style": "path" if endpoint else "virtual"},
            retries={"max_attempts": 3, "mode": "standard"},
            request_checksum_calculation=checksums,
            response_checksum_validation=checksums,
        )
        # No keys: boto3's default chain (IAM role, profile, AWS_* variables).
        credentials: dict[str, Any] = (
            {"aws_access_key_id": access_key, "aws_secret_access_key": secret_key}
            if access_key
            else {}
        )
        self._client: Any = boto3.client(
            "s3", endpoint_url=endpoint, region_name=region, config=config, **credentials
        )
        self._signer: Any = (
            boto3.client(
                "s3", endpoint_url=public_endpoint, region_name=region, config=config, **credentials
            )
            if public_endpoint
            else self._client
        )

    @property
    def bucket(self) -> str:
        return self._bucket

    @property
    def client(self) -> Any:
        """The boto3 client, for the integration check (bucket probes)."""
        return self._client

    def close(self) -> None:
        self._client.close()
        if self._signer is not self._client:
            self._signer.close()

    def put(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> StoredFile:
        validate_key(key)
        md5 = base64.b64encode(hashlib.md5(data, usedforsecurity=False).digest()).decode()
        try:
            self._client.put_object(
                Bucket=self._bucket, Key=key, Body=data, ContentType=content_type, ContentMD5=md5
            )
        except (ClientError, BotoCoreError) as exc:
            raise ConnectorError(f"Almacenamiento: no se pudo guardar el archivo: {exc}") from exc
        return StoredFile(
            key=key, sha256=hashlib.sha256(data).hexdigest(), size=len(data), content_type=content_type
        )

    def put_file(
        self, key: str, path: Path, content_type: str = "application/octet-stream"
    ) -> StoredFile:
        validate_key(key)
        sha = hashlib.sha256()
        with path.open("rb") as handle:
            while block := handle.read(BLOCK):
                sha.update(block)
        size = path.stat().st_size
        try:
            self._client.upload_file(
                str(path),
                self._bucket,
                key,
                ExtraArgs={"ContentType": content_type},
                Config=TransferConfig(multipart_threshold=BLOCK, multipart_chunksize=BLOCK),
            )
            uploaded = self._client.head_object(Bucket=self._bucket, Key=key)
        except (ClientError, BotoCoreError) as exc:
            raise ConnectorError(f"Almacenamiento: no se pudo guardar el archivo: {exc}") from exc
        if uploaded.get("ContentLength") != size:
            self.delete(key)
            raise ConnectorError(
                f"Almacenamiento: el archivo {key} quedó incompleto.", code="storage_incomplete"
            )
        return StoredFile(key=key, sha256=sha.hexdigest(), size=size, content_type=content_type)

    def get(self, key: str) -> bytes:
        validate_key(key)
        try:
            body: bytes = self._client.get_object(Bucket=self._bucket, Key=key)["Body"].read()
        except ClientError as exc:
            raise self._read_error(key, exc) from exc
        except BotoCoreError as exc:
            raise ConnectorError(f"Almacenamiento: no se pudo leer el archivo: {exc}") from exc
        return body

    def get_to_file(self, key: str, path: Path) -> None:
        validate_key(key)
        try:
            self._client.download_file(self._bucket, key, str(path))
        except ClientError as exc:
            raise self._read_error(key, exc) from exc
        except BotoCoreError as exc:
            raise ConnectorError(f"Almacenamiento: no se pudo leer el archivo: {exc}") from exc

    def exists(self, key: str) -> bool:
        validate_key(key)
        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code", "") in _MISSING:
                return False
            raise ConnectorError(f"Almacenamiento: no se pudo consultar el archivo: {exc}") from exc
        except BotoCoreError as exc:
            raise ConnectorError(f"Almacenamiento: no se pudo consultar el archivo: {exc}") from exc
        return True

    def delete(self, key: str) -> None:
        validate_key(key)
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except (ClientError, BotoCoreError) as exc:
            raise ConnectorError(f"Almacenamiento: no se pudo borrar el archivo: {exc}") from exc

    def presigned_url(self, key: str, *, seconds: int, filename: str) -> str:
        validate_key(key)
        disposition = "attachment; filename*=UTF-8''" + quote(filename, safe="")
        try:
            url: str = self._signer.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": key,
                    "ResponseContentDisposition": disposition,
                },
                ExpiresIn=min(seconds, MAX_PRESIGN_SECONDS),
            )
        except (ClientError, BotoCoreError) as exc:
            raise ConnectorError(f"Almacenamiento: no se pudo firmar la URL: {exc}") from exc
        return url

    def _read_error(self, key: str, exc: ClientError) -> Exception:
        if exc.response.get("Error", {}).get("Code", "") in _MISSING:
            return NotFoundError(f"No existe el archivo {key}.")
        return ConnectorError(f"Almacenamiento: no se pudo leer el archivo: {exc}")
