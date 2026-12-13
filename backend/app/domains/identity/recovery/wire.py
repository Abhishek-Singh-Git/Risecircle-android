"""Typed DTOs for S12 password recovery endpoints."""

from __future__ import annotations

from pydantic import Field

from app.core.http.wire import DTO


class PasswordResetRequest(DTO):
    email: str = Field(min_length=3, max_length=254)


class PasswordResetVerifyRequest(DTO):
    email: str = Field(min_length=3, max_length=254)
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


class ResetGrantResponse(DTO):
    reset_grant: str = Field(max_length=256)
    expires_in: int = Field(ge=1, le=300)


class PasswordResetConfirmRequest(DTO):
    reset_grant: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=15, max_length=128)
