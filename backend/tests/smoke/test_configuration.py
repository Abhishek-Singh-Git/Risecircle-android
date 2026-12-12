"""Exercise the actual process environment and the checked-in configuration fixture."""

import json
import secrets
from pathlib import Path

import pytest

from app.core.config import ConfigurationError, Environment, load_settings

FIXTURE = Path(__file__).resolve().parents[3] / "quality/fixtures/environment.json"


def test_configuration_smoke(monkeypatch: pytest.MonkeyPatch) -> None:
    cases = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert cases["valid"] == ["local", "test", "stage", "prod"]
    assert set(cases["valid"]) == set(Environment)
    assert {"", "production", "PROD", "prod "}.issubset(cases["invalid"])

    monkeypatch.delenv("APP_SECRET", raising=False)
    for mode in cases["valid"]:
        monkeypatch.setenv("APP_ENV", mode)
        if mode == "prod":
            with pytest.raises(ConfigurationError, match="APP_SECRET"):
                load_settings()
            monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
        assert load_settings().environment is Environment(mode)

    for invalid in cases["invalid"]:
        monkeypatch.setenv("APP_ENV", invalid)
        with pytest.raises(ConfigurationError, match="APP_ENV"):
            load_settings()
