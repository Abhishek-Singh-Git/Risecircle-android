"""Thin REST router for S10 registration and email OTP verification."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.core.http.boundary import write_key
from app.core.limits.ingress import ingress
from app.domains.identity.service import register_account, send_otp, verify_otp
from app.domains.identity.wire import (
    AcceptedResponse,
    OtpSendRequest,
    RegisterRequest,
    VerifyRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=202, response_model=AcceptedResponse)
async def register(
    request: Request,
    payload: RegisterRequest,
    idempotency_key: Annotated[UUID, Depends(write_key)],
) -> AcceptedResponse:
    admission = request.app.state.admission
    ip = ingress(request, admission._trusted)
    await register_account(request.app.state.database, admission, ip, payload, idempotency_key)
    return AcceptedResponse()


@router.post("/otp/send", status_code=202, response_model=AcceptedResponse)
async def otp_send(request: Request, payload: OtpSendRequest) -> AcceptedResponse:
    admission = request.app.state.admission
    ip = ingress(request, admission._trusted)
    await send_otp(request.app.state.database, admission, ip, payload)
    return AcceptedResponse()


@router.post("/verify", status_code=204)
async def verify(request: Request, payload: VerifyRequest) -> None:
    await verify_otp(request.app.state.database, payload)
