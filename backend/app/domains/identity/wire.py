"""Strict request and response DTOs for S10 registration and email verification."""

from typing import Annotated, Literal

from pydantic import Field, field_validator

from app.core.http.wire import DTO


class RegisterRequest(DTO):
    email: Annotated[str, Field(min_length=3, max_length=254)]
    password: str = Field(min_length=15, max_length=128)
    display_name: Annotated[str, Field(min_length=1, max_length=50)]
    zone: Annotated[str, Field(min_length=1, max_length=64)]
    terms_version: Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[a-zA-Z0-9._-]+$")]
    adult_confirmed: Literal[True]

    @field_validator("display_name")
    @classmethod
    def _non_blank_display_name(cls, value: str) -> str:
        trimmed = value.strip()
        if not 1 <= len(trimmed) <= 50:
            raise ValueError("invalid display_name")
        return trimmed


class OtpSendRequest(DTO):
    email: Annotated[str, Field(min_length=3, max_length=254)]
    purpose: Literal["register_verify"]


class VerifyRequest(DTO):
    email: Annotated[str, Field(min_length=3, max_length=254)]
    code: Annotated[str, Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")]


class AcceptedResponse(DTO):
    status: Literal["accepted"] = "accepted"
