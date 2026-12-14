"""REST router for S49 one-time proof viewing and hard purge."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.adapters.storage import StoragePort
from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.media.view import service
from app.domains.media.view.wire import ViewGrantResponse

router = APIRouter(tags=["media"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    403: {"$ref": "#/components/responses/forbidden"},
    404: {"$ref": "#/components/responses/not_found"},
    409: {"$ref": "#/components/responses/conflict"},
    410: {"$ref": "#/components/responses/gone"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_VIEW_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code in {410, 429}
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
    "/attempts/{attempt_id}/view-grants",
    status_code=201,
    response_model=ViewGrantResponse,
    responses=_VIEW_ERRORS,
)
async def post_create_view_grant(
    request: Request,
    attempt_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> ViewGrantResponse:
    sid = request.scope.get("verified_session")
    session_id = sid if isinstance(sid, UUID) else UUID(int=0)
    return await service.create_view_grant(
        _database(request),
        actor=actor,
        attempt_id=attempt_id,
        session_id=session_id,
    )


@router.get(
    "/media/view/{opaque}",
    status_code=200,
    responses=_VIEW_ERRORS,
)
async def get_media_view(
    request: Request,
    opaque: str,
    actor: Annotated[Actor, Depends(authorize)],
) -> Response:
    if "range" in request.headers:
        raise HTTPException(status_code=403, detail="range_requests_forbidden")
    data, mime_type = await service.redeem_view_stream(
        _database(request),
        _storage(request),
        actor=actor,
        opaque=opaque,
    )
    return Response(
        content=data,
        media_type=mime_type,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, private",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/views/{grant_id}/confirm",
    status_code=204,
    responses=_VIEW_ERRORS,
)
async def post_confirm_view(
    request: Request,
    grant_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> Response:
    await service.confirm_view_and_purge(
        _database(request),
        _storage(request),
        actor=actor,
        grant_id=grant_id,
    )
    return Response(status_code=204)
