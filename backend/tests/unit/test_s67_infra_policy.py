"""S67 offline infrastructure, Dockerfile, and staging workflow policy assertions."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_backend_dockerfile_hardened() -> None:
    text = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.12.16-slim-bookworm" in text
    assert "ghcr.io/astral-sh/uv:0.13.15" in text
    assert "uv sync --frozen --no-dev" in text
    assert "USER 10001:10001" in text
    assert "STOPSIGNAL SIGTERM" in text
    assert "HEALTHCHECK" in text
    assert "--timeout-graceful-shutdown" in text


def test_terraform_d22_and_security_policies() -> None:
    tf_dir = ROOT / "ops" / "terraform"
    combined = "\n".join(p.read_text(encoding="utf-8") for p in sorted(tf_dir.glob("*.tf")))

    # D22 approved defaults
    assert 'default     = "ap-south-1"' in combined
    assert 'default     = "Abhishek Singh"' in combined
    assert "default     = 100" in combined
    assert "threshold                  = 50" in combined
    assert "threshold                  = 80" in combined
    assert "threshold                  = 100" in combined

    # Security invariants
    assert "enable_key_rotation     = true" in combined
    assert 'image_tag_mutability = "IMMUTABLE"' in combined
    assert "scan_on_push = true" in combined
    assert "block_public_acls       = true" in combined
    assert "block_public_policy     = true" in combined
    assert 'status = "Disabled"' in combined  # no proof-media versioning per S67/D21
    assert "storage_encrypted               = true" in combined
    assert "publicly_accessible             = false" in combined
    assert 'engine_version                  = "17.6"' in combined
    for workload in ("api", "worker", "scheduler", "admin", "media-validator", "migrator"):
        assert f'"{workload}"' in combined

    # Zero hardcoded credentials
    lowered = combined.lower()
    assert "aws_access_key_id" not in lowered
    assert "aws_secret_access_key" not in lowered


def test_stage_workflow_is_offline_only() -> None:
    wf = (ROOT / ".github" / "workflows" / "stage.yml").read_text(encoding="utf-8")
    code_only = "\n".join(line for line in wf.splitlines() if not line.lstrip().startswith("#"))
    assert "workflow_dispatch:" in code_only
    assert "contents: read" in code_only
    assert "terraform init -backend=false" in code_only
    assert "terraform validate" in code_only
    assert "terraform apply" not in code_only
    assert "docker push" not in code_only
