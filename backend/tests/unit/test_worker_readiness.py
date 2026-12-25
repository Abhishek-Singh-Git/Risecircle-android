from __future__ import annotations

import json
import secrets
from unittest.mock import patch

import pytest

from app.adapters.storage import S3StorageAdapter
from app.core.config import ConfigurationError
from app.jobs.__main__ import validate_worker_readiness


def _base_stage_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "DB_MIGRATOR_PASSWORD",
        "POSTGRES_PASSWORD",
        "DB_API_PASSWORD",
        "RISE_LOCAL_PROOF_DIR",
        "STORAGE_ADAPTER",
        "STORAGE_BUCKET",
        "STORAGE_ENDPOINT_URL",
        "STORAGE_REGION",
        "STORAGE_KMS_KEY_ID",
        "STORAGE_ACCESS_KEY_ID",
        "STORAGE_SECRET_ACCESS_KEY",
        "AWS_REGION",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "MAIL_ADAPTER",
        "RESEND_API_KEY",
        "MAIL_FROM",
        "FCM_ADAPTER",
        "FCM_SERVICE_ACCOUNT_JSON",
        "APP_SECRET",
        "LIMIT_HMAC_KEY",
        "OTP_HMAC_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APP_ENV", "stage")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("DB_HOST", "db.example.com")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_WORKER_PASSWORD", secrets.token_hex(16))


def _valid_fcm_json() -> str:
    return json.dumps(
        {
            "project_id": "risecircle-stage",
            "client_email": "fcm@risecircle-stage.iam.gserviceaccount.com",
            "private_key": "-----BEGIN PRIVATE KEY-----\nDUMMY\n-----END PRIVATE KEY-----\n",
        }
    )


def test_worker_rejects_privileged_or_api_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_stage_env(monkeypatch)
    for bad in ("DB_MIGRATOR_PASSWORD", "POSTGRES_PASSWORD", "DB_API_PASSWORD"):
        monkeypatch.setenv(bad, secrets.token_hex(8))
        with pytest.raises(RuntimeError, match="isolated"):
            validate_worker_readiness("scheduler")
        monkeypatch.delenv(bad)


def test_stage_requires_app_secret_and_worker_password(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_stage_env(monkeypatch)
    monkeypatch.delenv("APP_SECRET")
    with pytest.raises(ConfigurationError):
        validate_worker_readiness("scheduler")

    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.delenv("DB_WORKER_PASSWORD")
    with pytest.raises(ConfigurationError):
        validate_worker_readiness("scheduler")


def test_stage_scheduler_allows_missing_storage_mail_fcm(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_stage_env(monkeypatch)
    assert validate_worker_readiness("scheduler") is None


def test_stage_worker_validates_otp_storage_mail_and_fcm(monkeypatch: pytest.MonkeyPatch) -> None:
    _base_stage_env(monkeypatch)
    # Missing OTP_HMAC_KEY fails fast
    with pytest.raises(ConfigurationError, match="OTP_HMAC_KEY"):
        validate_worker_readiness("worker")

    # Duplicate OTP_HMAC_KEY matching APP_SECRET fails
    monkeypatch.setenv("OTP_HMAC_KEY", __import__("os").environ["APP_SECRET"])
    with pytest.raises(ConfigurationError, match="OTP_HMAC_KEY"):
        validate_worker_readiness("worker")

    # Distinct valid OTP_HMAC_KEY passes OTP check; next fails on missing storage
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    with pytest.raises(ConfigurationError):
        validate_worker_readiness("worker")

    monkeypatch.setenv("STORAGE_BUCKET", "risecircle-stage-proofs")
    monkeypatch.setenv("STORAGE_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")
    monkeypatch.setenv("STORAGE_REGION", "auto")
    monkeypatch.setenv("STORAGE_ACCESS_KEY_ID", secrets.token_hex(8))
    monkeypatch.setenv("STORAGE_SECRET_ACCESS_KEY", secrets.token_hex(16))

    # Missing mail fails
    monkeypatch.setenv("MAIL_ADAPTER", "smtp")
    with patch("app.adapters.storage.s3.boto3.client"):
        with pytest.raises(ConfigurationError):
            validate_worker_readiness("worker")

    monkeypatch.setenv("MAIL_ADAPTER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", secrets.token_hex(16))
    monkeypatch.setenv("MAIL_FROM", "noreply@example.com")

    # Fake FCM fails
    monkeypatch.setenv("FCM_ADAPTER", "fake")
    with patch("app.adapters.storage.s3.boto3.client"):
        with pytest.raises(ConfigurationError):
            validate_worker_readiness("worker")

    monkeypatch.setenv("FCM_ADAPTER", "http_v1")
    monkeypatch.setenv("FCM_SERVICE_ACCOUNT_JSON", _valid_fcm_json())
    with patch("app.adapters.storage.s3.boto3.client"):
        storage = validate_worker_readiness("worker")
    assert isinstance(storage, S3StorageAdapter)
