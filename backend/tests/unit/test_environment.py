import secrets
from dataclasses import FrozenInstanceError

import pytest

from app.core.config import ConfigurationError, Environment, load_settings


@pytest.mark.parametrize("mode", ["local", "test", "stage", "prod"])
def test_explicit_environment(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    values = {"APP_ENV": mode}
    if mode == "prod":
        values["APP_SECRET"] = secrets.token_hex(32)
    settings = load_settings(values)
    assert settings.environment is Environment(mode)
    assert settings.app_secret == values.get("APP_SECRET")
    with pytest.raises(FrozenInstanceError):
        settings.environment = Environment.LOCAL  # type: ignore[misc]


def test_no_ambient_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    with pytest.raises(ConfigurationError, match="APP_ENV"):
        load_settings({})


def test_process_reload(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_SECRET", raising=False)
    monkeypatch.setenv("APP_ENV", "stage")
    initial = load_settings()
    monkeypatch.setenv("APP_ENV", "test")
    assert load_settings().environment is Environment.TEST
    assert initial.environment is Environment.STAGE
    monkeypatch.delenv("APP_ENV")
    with pytest.raises(ConfigurationError, match="APP_ENV"):
        load_settings()
