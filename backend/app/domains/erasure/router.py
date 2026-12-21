"""REST router for S64 account deletion preflight, request, and opaque receipt polling."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.erasure import service
from app.domains.erasure.wire import (
    DeletionImpactView,
    DeletionReceiptView,
    DeletionRequest,
)

router = APIRouter(tags=["erasure"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    403: {"$ref": "#/components/responses/forbidden"},
    404: {"$ref": "#/components/responses/not_found"},
    409: {"$ref": "#/components/responses/conflict"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_ERASURE_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.get(
    "/me/deletion-impact",
    status_code=200,
    response_model=DeletionImpactView,
    responses=_ERASURE_ERRORS,
)
async def get_deletion_impact(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> DeletionImpactView:
    return await service.get_deletion_impact(_database(request), actor=actor)


@router.post(
    "/me/deletion",
    status_code=202,
    response_model=DeletionReceiptView,
    responses=_ERASURE_ERRORS,
)
async def request_deletion(
    request: Request,
    body: DeletionRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> DeletionReceiptView:
    return await service.request_account_deletion(_database(request), actor=actor, body=body)


@router.get(
    "/erasure/receipts/{receipt_token}",
    status_code=200,
    response_model=DeletionReceiptView,
    responses=_ERASURE_ERRORS,
)
async def get_erasure_receipt(
    request: Request,
    receipt_token: str,
) -> DeletionReceiptView:
    return await service.get_receipt_status(_database(request), receipt_token=receipt_token)


@router.get(
    "/erasure-status",
    status_code=200,
    response_model=DeletionReceiptView,
    responses=_ERASURE_ERRORS,
)
async def get_erasure_status(
    request: Request,
    response: Response,
    x_erasure_receipt: Annotated[str | None, Header(alias="X-Erasure-Receipt")] = None,
) -> DeletionReceiptView:
    response.headers["Cache-Control"] = "no-store"
    if not x_erasure_receipt or len(request.headers.getlist("x-erasure-receipt")) != 1:
        raise HTTPException(status_code=404, detail="receipt_not_found")
    return await service.get_receipt_status(
        _database(request), receipt_token=x_erasure_receipt.strip()
    )
