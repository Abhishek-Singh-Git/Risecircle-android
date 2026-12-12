import secrets
import traceback

import pytest

from app.core.config import ConfigurationError, load_settings


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        " ",
        "changeme",
        "default",
        "local",
        "test",
        "secret",
        "${APP_SECRET}",
        "0" * 64,
        "deadbeef" * 8,
        "aB" * 32,
        "g" * 64,
        "f" * 63,
        "f" * 65,
    ],
)
def test_reject_production_defaults(value: str | None) -> None:
    values = {"APP_ENV": "prod"}
    if value is not None:
        values["APP_SECRET"] = value
    with pytest.raises(ConfigurationError, match="APP_SECRET"):
        load_settings(values)


@pytest.mark.parametrize("key", ["APP_ENV", "APP_SECRET"])
def test_redacted_denial(
    key: str, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    marker = "invalid-" + secrets.token_hex(16)
    with pytest.raises(ConfigurationError) as exc:
        load_settings({"APP_ENV": "prod", key: marker})
    output = capsys.readouterr()
    assert key in str(exc.value)
    assert marker not in "".join(traceback.format_exception(exc.value))
    assert marker not in output.out + output.err + caplog.text


def test_secret_never_in_display(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    secret = secrets.token_hex(32)
    settings = load_settings({"APP_ENV": "prod", "APP_SECRET": secret})
    assert secret not in repr(settings)
    assert secret not in str(settings)
    output = capsys.readouterr()
    assert secret not in output.out + output.err + caplog.text
