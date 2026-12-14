"""REST router for S46 private proof upload authorization."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.adapters.storage import StoragePort
from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.media.intents import service
from app.domains.media.intents.wire import (
    UploadConfirmResponse,
    UploadIntentRequest,
    UploadIntentResponse,
    UploadStatusResponse,
)

router = APIRouter(tags=["media"])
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
_MEDIA_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


def _storage(request: Request) -> StoragePort:
    storage = getattr(request.app.state, "storage", None)
    if storage is None:
        raise HTTPException(503)
    return storage  # type: ignore[no-any-return]


@router.post(
    "/attempts/{attempt_id}/uploads",
    status_code=201,
    response_model=UploadIntentResponse,
    responses=_MEDIA_ERRORS,
)
async def post_create_upload_intent(
    request: Request,
    attempt_id: UUID,
    payload: UploadIntentRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> UploadIntentResponse:
    return await service.create_upload_intent(
        _database(request),
        _storage(request),
        actor=actor,
        attempt_id=attempt_id,
        payload=payload,
    )


@router.post(
    "/uploads/{intent_id}/confirm",
    status_code=202,
    response_model=UploadConfirmResponse,
    responses=_MEDIA_ERRORS,
)
async def post_confirm_upload(
    request: Request,
    intent_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> UploadConfirmResponse:
    return await service.confirm_upload_intent(
        _database(request),
        _storage(request),
        actor=actor,
        intent_id=intent_id,
    )


@router.get(
    "/uploads/{intent_id}",
    status_code=200,
    response_model=UploadStatusResponse,
    responses=_MEDIA_ERRORS,
)
async def get_upload_status(
    request: Request,
    intent_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> UploadStatusResponse:
    return await service.get_upload_status(
        _database(request),
        actor=actor,
        intent_id=intent_id,
    )
