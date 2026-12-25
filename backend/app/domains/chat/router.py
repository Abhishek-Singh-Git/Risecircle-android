"""REST router for circle chat messages and reactions."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.chat import service
from app.domains.chat.wire import (
    MessageCreateRequest,
    MessageListResponse,
    MessageView,
    ReactionPutRequest,
    ReactionSummaryResponse,
)

router = APIRouter(tags=["chat"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    403: {"$ref": "#/components/responses/forbidden"},
    404: {"$ref": "#/components/responses/missing"},
    409: {"$ref": "#/components/responses/conflict"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_CHAT_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.get(
    "/circles/{circle_id}/messages",
    status_code=200,
    response_model=MessageListResponse,
    responses=_CHAT_ERRORS,
)
async def get_circle_messages(
    request: Request,
    circle_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
    limit: Annotated[int, Query(ge=1, le=50)] = 30,
    cursor: Annotated[str | None, Query(max_length=256)] = None,
) -> MessageListResponse:
    return await service.list_messages(
        _database(request), actor=actor, circle_id=circle_id, limit=limit, cursor=cursor
    )


@router.post(
    "/circles/{circle_id}/messages",
    status_code=201,
    response_model=MessageView,
    responses=_CHAT_ERRORS,
)
async def post_circle_message(
    request: Request,
    circle_id: UUID,
    payload: MessageCreateRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> MessageView:
    return await service.send_message(
        _database(request), actor=actor, circle_id=circle_id, payload=payload
    )


@router.delete("/messages/{message_id}", status_code=204, responses=_CHAT_ERRORS)
async def delete_message(
    request: Request,
    message_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> Response:
    await service.delete_message(_database(request), actor=actor, message_id=message_id)
    return Response(status_code=204)


@router.put(
    "/messages/{message_id}/reaction",
    status_code=200,
    response_model=ReactionSummaryResponse,
    responses=_CHAT_ERRORS,
)
async def put_message_reaction(
    request: Request,
    message_id: UUID,
    payload: ReactionPutRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> ReactionSummaryResponse:
    return await service.put_reaction(
        _database(request), actor=actor, message_id=message_id, payload=payload
    )


@router.delete(
    "/messages/{message_id}/reaction",
    status_code=200,
    response_model=ReactionSummaryResponse,
    responses=_CHAT_ERRORS,
)
async def delete_message_reaction(
    request: Request,
    message_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> ReactionSummaryResponse:
    return await service.delete_reaction(_database(request), actor=actor, message_id=message_id)
