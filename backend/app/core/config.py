"""Validate process configuration without importing a service or loading secret files."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGE = "stage"
    PROD = "prod"


class ConfigurationError(ValueError):
    """Messages identify the setting, never the supplied value."""


@dataclass(frozen=True, slots=True)
class Settings:
    environment: Environment
    app_secret: str | None = field(repr=False)


def load_settings(source: Mapping[str, str] | None = None) -> Settings:
    """Read a fresh snapshot. No mode or secret is inferred from the host."""
    values = os.environ if source is None else source
    mode = values.get("APP_ENV")
    if mode is None or mode not in Environment:
        raise ConfigurationError("APP_ENV must be local, test, stage or prod")

    environment = Environment(mode)
    secret = values.get("APP_SECRET")
    if environment is Environment.PROD or secret is not None:
        # Require a 32-byte hex value and reject repeated filler, even if correctly sized.
        if (
            secret is None
            or not re.fullmatch(r"[0-9a-fA-F]{64}", secret)
            or re.fullmatch(r"(.+)\1+", secret, re.IGNORECASE)
        ):
            raise ConfigurationError("APP_SECRET requires a generated 32-byte hex secret")

    return Settings(environment, secret)
