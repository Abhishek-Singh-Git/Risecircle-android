"""S3-compatible storage adapter and deterministic test fake for quarantine uploads."""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

import boto3  # type: ignore[import-untyped]
from botocore.client import Config  # type: ignore[import-untyped]
from botocore.exceptions import ClientError  # type: ignore[import-untyped]


@dataclass(frozen=True, slots=True)
class SignedUpload:
    url: str
    required_headers: dict[str, str]


@dataclass(frozen=True, slots=True)
class ObjectMeta:
    size: int
    sha256_b64: str
    content_type: str


class StoragePort(Protocol):
    def sign_conditional_put(
        self,
        *,
        key: str,
        content_type: str,
        content_length: int,
        sha256_b64: str,
        expires_seconds: int = 900,
    ) -> SignedUpload: ...

    def head_object(self, *, key: str) -> ObjectMeta | None: ...

    def delete_object(self, *, key: str) -> None: ...

    def get_quarantine_bytes(self, *, key: str) -> bytes | None: ...

    def put_sanitized_bytes(self, *, key: str, data: bytes, content_type: str) -> None: ...


class S3StorageAdapter:
    """Boto3 S3-compatible quarantine storage adapter (no public ACL or listing)."""

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str | None = None,
        region_name: str = "us-east-1",
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        kms_key_id: str | None = None,
    ) -> None:
        self._bucket = bucket
        self._kms_key_id = kms_key_id
        self._client: Any = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region_name,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            config=Config(signature_version="s3v4"),
        )

    def sign_conditional_put(
        self,
        *,
        key: str,
        content_type: str,
        content_length: int,
        sha256_b64: str,
        expires_seconds: int = 900,
    ) -> SignedUpload:
        params = {
            "Bucket": self._bucket,
            "Key": key,
            "ContentType": content_type,
            "ContentLength": content_length,
            "ChecksumSHA256": sha256_b64,
            "IfNoneMatch": "*",
        }
        url = str(
            self._client.generate_presigned_url(
                ClientMethod="put_object",
                Params=params,
                ExpiresIn=expires_seconds,
                HttpMethod="PUT",
            )
        )
        return SignedUpload(
            url=url,
            required_headers={
                "Content-Type": content_type,
                "Content-Length": str(content_length),
                "x-amz-checksum-sha256": sha256_b64,
                "If-None-Match": "*",
            },
        )

    def head_object(self, *, key: str) -> ObjectMeta | None:
        try:
            resp = self._client.head_object(Bucket=self._bucket, Key=key, ChecksumMode="ENABLED")
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise
        return ObjectMeta(
            size=int(resp["ContentLength"]),
            sha256_b64=str(resp.get("ChecksumSHA256", "")),
            content_type=str(resp.get("ContentType", "")),
        )

    def delete_object(self, *, key: str) -> None:
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in {"404", "NoSuchKey", "NotFound"}:
                return
            raise

    def get_quarantine_bytes(self, *, key: str) -> bytes | None:
        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=key)
            data: bytes = resp["Body"].read()
            return data
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise

    def put_sanitized_bytes(self, *, key: str, data: bytes, content_type: str) -> None:
        b64 = base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")
        kwargs: dict[str, Any] = {
            "Bucket": self._bucket,
            "Key": key,
            "Body": data,
            "ContentType": content_type,
            "ChecksumSHA256": b64,
        }
        if self._kms_key_id:
            kwargs["ServerSideEncryption"] = "aws:kms"
            kwargs["SSEKMSKeyId"] = self._kms_key_id
        self._client.put_object(**kwargs)


class InMemoryStorageAdapter:
    """Provider fake enforcing If-None-Match: *, exact length, checksum, and expiry."""

    def __init__(self) -> None:
        self._signed: dict[str, tuple[dict[str, str], datetime]] = {}
        self._objects: dict[str, tuple[bytes, ObjectMeta]] = {}

    def sign_conditional_put(
        self,
        *,
        key: str,
        content_type: str,
        content_length: int,
        sha256_b64: str,
        expires_seconds: int = 900,
    ) -> SignedUpload:
        headers = {
            "Content-Type": content_type,
            "Content-Length": str(content_length),
            "x-amz-checksum-sha256": sha256_b64,
            "If-None-Match": "*",
        }
        exp = datetime.fromtimestamp(datetime.now(UTC).timestamp() + expires_seconds, tz=UTC)
        self._signed[key] = (headers, exp)
        return SignedUpload(url=f"https://storage.local/quarantine/{key}", required_headers=headers)

    def put_via_signed_url(
        self,
        *,
        key: str,
        body: bytes,
        headers: dict[str, str],
        now: datetime | None = None,
    ) -> int:
        ts = now or datetime.now(UTC)
        signed = self._signed.get(key)
        if signed is None:
            return 403
        expected_headers, exp = signed
        if ts >= exp:
            return 403
        if headers.get("If-None-Match") != "*":
            return 403
        if key in self._objects:
            return 412
        if len(body) != int(expected_headers["Content-Length"]):
            return 400
        actual_b64 = base64.b64encode(hashlib.sha256(body).digest()).decode("ascii")
        if actual_b64 != expected_headers["x-amz-checksum-sha256"]:
            return 400
        if headers.get("x-amz-checksum-sha256") != actual_b64:
            return 400
        self._objects[key] = (
            body,
            ObjectMeta(
                size=len(body),
                sha256_b64=actual_b64,
                content_type=expected_headers["Content-Type"],
            ),
        )
        return 200

    def head_object(self, *, key: str) -> ObjectMeta | None:
        item = self._objects.get(key)
        return item[1] if item is not None else None

    def delete_object(self, *, key: str) -> None:
        self._objects.pop(key, None)

    def read_object(self, *, key: str) -> bytes:
        if key.startswith("quarantine/"):
            raise PermissionError("quarantine_read_forbidden")
        item = self._objects.get(key)
        if item is None:
            raise FileNotFoundError(key)
        return item[0]

    def get_quarantine_bytes(self, *, key: str) -> bytes | None:
        item = self._objects.get(key)
        return item[0] if item is not None else None

    def put_sanitized_bytes(self, *, key: str, data: bytes, content_type: str) -> None:
        b64 = base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")
        self._objects[key] = (
            data,
            ObjectMeta(size=len(data), sha256_b64=b64, content_type=content_type),
        )
