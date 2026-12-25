"""Public /v1 authorized inbox and notification preference routes."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.notifications import service
from app.domains.notifications.wire import (
    InboxListResponse,
    NotificationPrefsResponse,
    NotificationPrefUpdateRequest,
)

router = APIRouter(tags=["notifications"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    404: {"$ref": "#/components/responses/missing"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_NOTIF_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.get("/inbox", status_code=200, response_model=InboxListResponse, responses=_NOTIF_ERRORS)
async def list_inbox(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=256)] = None,
) -> InboxListResponse:
    return await service.list_inbox(_database(request), actor=actor, limit=limit, cursor=cursor)


@router.post("/inbox/{item_id}/read", status_code=204, responses=_NOTIF_ERRORS)
async def mark_inbox_read(
    request: Request,
    item_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> Response:
    await service.mark_inbox_read(_database(request), actor=actor, item_id=item_id)
    return Response(status_code=204)


@router.get(
    "/me/notification-preferences",
    status_code=200,
    response_model=NotificationPrefsResponse,
    responses=_NOTIF_ERRORS,
)
async def get_preferences(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> NotificationPrefsResponse:
    return await service.get_preferences(_database(request), actor=actor)


@router.put(
    "/me/notification-preferences",
    status_code=200,
    response_model=NotificationPrefsResponse,
    responses=_NOTIF_ERRORS,
)
async def update_preferences(
    request: Request,
    payload: NotificationPrefUpdateRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> NotificationPrefsResponse:
    return await service.update_preferences(_database(request), actor=actor, payload=payload)
