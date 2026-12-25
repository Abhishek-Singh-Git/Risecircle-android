"""Environment-aware object storage adapter factory (local vs S3/R2)."""

from __future__ import annotations

import os
import re
from urllib.parse import urlparse

from app.adapters.storage.local import configured_storage
from app.adapters.storage.s3 import S3StorageAdapter, StoragePort
from app.core.config import ConfigurationError, Environment, load_settings

_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
_REGION_RE = re.compile(r"^[a-z]{2}(?:-[a-z0-9]+){1,3}$")


def _validate_endpoint(raw: str) -> str:
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host or host in {"localhost", "127.0.0.1", "::1"}:
        raise ConfigurationError("STORAGE_ENDPOINT_URL must be a non-local HTTPS URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ConfigurationError("STORAGE_ENDPOINT_URL must not contain credentials or query")
    return raw.rstrip("/")


def _build_s3_adapter(mode: Environment) -> S3StorageAdapter:
    bucket = (os.getenv("STORAGE_BUCKET") or "").strip()
    if not bucket or not _BUCKET_RE.fullmatch(bucket):
        raise ConfigurationError("STORAGE_BUCKET is required and must be a valid bucket name")

    endpoint_raw = (os.getenv("STORAGE_ENDPOINT_URL") or "").strip()
    endpoint_url = _validate_endpoint(endpoint_raw) if endpoint_raw else None

    region = (os.getenv("STORAGE_REGION") or os.getenv("AWS_REGION") or "").strip()
    if region == "auto":
        if endpoint_url is None:
            raise ConfigurationError("STORAGE_REGION=auto requires STORAGE_ENDPOINT_URL")
    elif not region or not _REGION_RE.fullmatch(region):
        raise ConfigurationError("STORAGE_REGION or AWS_REGION must be a valid region")

    kms_key_id = (os.getenv("STORAGE_KMS_KEY_ID") or "").strip() or None
    if mode is Environment.PROD and endpoint_url is None and kms_key_id is None:
        raise ConfigurationError("STORAGE_KMS_KEY_ID is required in prod without custom endpoint")

    access_key = (
        os.getenv("STORAGE_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY_ID") or ""
    ).strip() or None
    secret_key = (
        os.getenv("STORAGE_SECRET_ACCESS_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY") or ""
    ).strip() or None
    if (access_key is None) != (secret_key is None):
        raise ConfigurationError("S3 access key and secret key must be provided together")
    if endpoint_url is not None and (access_key is None or secret_key is None):
        raise ConfigurationError(
            "STORAGE_ACCESS_KEY_ID and STORAGE_SECRET_ACCESS_KEY required with STORAGE_ENDPOINT_URL"
        )

    return S3StorageAdapter(
        bucket=bucket,
        endpoint_url=endpoint_url,
        region_name=region,
        access_key_id=access_key,
        secret_access_key=secret_key,
        kms_key_id=kms_key_id,
    )


def build_storage_adapter(
    environment: Environment | None = None,
    *,
    required: bool = False,
) -> StoragePort | None:
    """Return configured StoragePort or None when optional and unset in stage/prod."""
    mode = environment or load_settings().environment
    adapter_raw = os.getenv("STORAGE_ADAPTER")
    adapter = adapter_raw.strip().lower() if adapter_raw is not None else None

    if mode in {Environment.LOCAL, Environment.TEST}:
        if adapter == "s3":
            return _build_s3_adapter(mode)
        if adapter is not None and adapter not in {"local"}:
            raise ConfigurationError("invalid STORAGE_ADAPTER")
        local = configured_storage()
        if local is None and required:
            raise ConfigurationError("RISE_LOCAL_PROOF_DIR is required")
        return local

    if os.getenv("RISE_LOCAL_PROOF_DIR"):
        raise ConfigurationError("RISE_LOCAL_PROOF_DIR disabled outside local/test")
    if adapter in {"local", "memory"}:
        raise ConfigurationError("local proof storage disabled outside local/test")
    if adapter is not None and adapter != "s3":
        raise ConfigurationError("invalid STORAGE_ADAPTER")

    has_bucket = bool((os.getenv("STORAGE_BUCKET") or "").strip())
    if not has_bucket and adapter is None:
        if required:
            raise ConfigurationError("STORAGE_BUCKET is required outside local/test")
        return None
    return _build_s3_adapter(mode)
