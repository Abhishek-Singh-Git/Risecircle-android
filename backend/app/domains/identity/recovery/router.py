"""Thin FastAPI routes for S12 password recovery."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.limits.ingress import ingress
from app.core.limits.service import Admission
from app.domains.identity.recovery import service
from app.domains.identity.recovery.wire import (
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PasswordResetVerifyRequest,
    ResetGrantResponse,
)
from app.domains.identity.wire import AcceptedResponse

router = APIRouter(tags=["recovery"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_RECOVERY_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _runtime(request: Request) -> tuple[Database, Admission]:
    db = getattr(request.app.state, "database", None)
    admission = getattr(request.app.state, "admission", None)
    if not isinstance(db, Database) or not isinstance(admission, Admission):
        raise HTTPException(503)
    return db, admission


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post(
    "/auth/password/request",
    status_code=202,
    response_model=AcceptedResponse,
    responses=_RECOVERY_ERRORS,
)
async def password_request(
    request: Request,
    payload: PasswordResetRequest,
) -> AcceptedResponse:
    db, admission = _runtime(request)
    ip = ingress(request, admission._trusted)  # noqa: SLF001
    await service.request_reset(db, admission, ip, payload)
    return AcceptedResponse()


@router.post(
    "/auth/password/verify",
    status_code=200,
    response_model=ResetGrantResponse,
    responses=_RECOVERY_ERRORS,
)
async def password_verify(
    request: Request,
    payload: PasswordResetVerifyRequest,
) -> ResetGrantResponse:
    db, admission = _runtime(request)
    ip = ingress(request, admission._trusted)  # noqa: SLF001
    return await service.verify_reset_otp(db, admission, ip, payload)


@router.post(
    "/auth/password/confirm",
    status_code=204,
    responses=_RECOVERY_ERRORS,
)
async def password_confirm(
    request: Request,
    payload: PasswordResetConfirmRequest,
) -> Response:
    await service.confirm_reset(_database(request), payload)
    return Response(status_code=204)
