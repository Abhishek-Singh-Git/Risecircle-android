from __future__ import annotations

import hashlib
import secrets
from base64 import b64encode
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.adapters.storage import S3StorageAdapter, build_storage_adapter
from app.core.config import ConfigurationError, Environment


def _clear_storage_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "RISE_LOCAL_PROOF_DIR",
        "STORAGE_ADAPTER",
        "STORAGE_BUCKET",
        "STORAGE_ENDPOINT_URL",
        "STORAGE_REGION",
        "AWS_REGION",
        "STORAGE_KMS_KEY_ID",
        "STORAGE_ACCESS_KEY_ID",
        "AWS_ACCESS_KEY_ID",
        "STORAGE_SECRET_ACCESS_KEY",
        "AWS_SECRET_ACCESS_KEY",
    ):
        monkeypatch.delenv(key, raising=False)


def test_stage_and_prod_optional_unset_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_storage_env(monkeypatch)
    assert build_storage_adapter(Environment.STAGE, required=False) is None
    assert build_storage_adapter(Environment.PROD, required=False) is None
    with pytest.raises(ConfigurationError):
        build_storage_adapter(Environment.STAGE, required=True)
    with pytest.raises(ConfigurationError):
        build_storage_adapter(Environment.PROD, required=True)


@pytest.mark.parametrize("bad_adapter", ["local", "memory", "gcs"])
def test_stage_and_prod_reject_local_or_unknown_adapter(
    monkeypatch: pytest.MonkeyPatch, bad_adapter: str
) -> None:
    _clear_storage_env(monkeypatch)
    monkeypatch.setenv("STORAGE_ADAPTER", bad_adapter)
    with pytest.raises(ConfigurationError):
        build_storage_adapter(Environment.STAGE, required=False)
    with pytest.raises(ConfigurationError):
        build_storage_adapter(Environment.PROD, required=True)


def test_stage_rejects_local_proof_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_storage_env(monkeypatch)
    monkeypatch.setenv("RISE_LOCAL_PROOF_DIR", str(Path.cwd()))
    with pytest.raises(ConfigurationError):
        build_storage_adapter(Environment.STAGE, required=False)


def test_r2_endpoint_and_auto_region_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_storage_env(monkeypatch)
    monkeypatch.setenv("STORAGE_BUCKET", "risecircle-stage-proofs")
    monkeypatch.setenv("STORAGE_REGION", "auto")
    # auto without custom endpoint rejected
    with pytest.raises(ConfigurationError):
        build_storage_adapter(Environment.STAGE, required=True)

    # insecure or loopback endpoint rejected
    for bad_url in (
        "http://acct.r2.cloudflarestorage.com",
        "https://127.0.0.1:9000",
        "https://localhost:9000",
        "https://user:pass@acct.r2.cloudflarestorage.com",
    ):
        monkeypatch.setenv("STORAGE_ENDPOINT_URL", bad_url)
        with pytest.raises(ConfigurationError):
            build_storage_adapter(Environment.STAGE, required=True)

    monkeypatch.setenv("STORAGE_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")
    # missing keys rejected when custom endpoint is configured
    with pytest.raises(ConfigurationError):
        build_storage_adapter(Environment.STAGE, required=True)

    monkeypatch.setenv("STORAGE_ACCESS_KEY_ID", secrets.token_hex(8))
    # unpaired key rejected
    with pytest.raises(ConfigurationError):
        build_storage_adapter(Environment.STAGE, required=True)

    monkeypatch.setenv("STORAGE_SECRET_ACCESS_KEY", secrets.token_hex(16))
    with patch("app.adapters.storage.s3.boto3.client") as client_mock:
        adapter = build_storage_adapter(Environment.STAGE, required=True)
    assert isinstance(adapter, S3StorageAdapter)
    client_mock.assert_called_once()
    kwargs = client_mock.call_args.kwargs
    assert kwargs["endpoint_url"] == "https://acct.r2.cloudflarestorage.com"
    assert kwargs["region_name"] == "auto"


def test_prod_aws_requires_kms_and_sets_sse_kms_on_sanitized_put(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_storage_env(monkeypatch)
    monkeypatch.setenv("STORAGE_BUCKET", "risecircle-prod-proofs")
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    with pytest.raises(ConfigurationError):
        build_storage_adapter(Environment.PROD, required=True)

    monkeypatch.setenv("STORAGE_KMS_KEY_ID", "alias/risecircle-proofs")
    fake_client = MagicMock()
    fake_client.generate_presigned_url.return_value = "https://s3.example/put"
    with patch("app.adapters.storage.s3.boto3.client", return_value=fake_client):
        adapter = build_storage_adapter(Environment.PROD, required=True)
    assert isinstance(adapter, S3StorageAdapter)

    payload = b"clean-image-bytes"
    adapter.put_sanitized_bytes(key="sanitized/u/a/1", data=payload, content_type="image/jpeg")
    put_kwargs = fake_client.put_object.call_args.kwargs
    assert put_kwargs["ServerSideEncryption"] == "aws:kms"
    assert put_kwargs["SSEKMSKeyId"] == "alias/risecircle-proofs"

    digest_b64 = b64encode(hashlib.sha256(payload).digest()).decode("ascii")
    signed = adapter.sign_conditional_put(
        key="quarantine/u/a/1",
        content_type="image/jpeg",
        content_length=len(payload),
        sha256_b64=digest_b64,
    )
    assert signed.required_headers == {
        "Content-Type": "image/jpeg",
        "Content-Length": str(len(payload)),
        "x-amz-checksum-sha256": digest_b64,
        "If-None-Match": "*",
    }
