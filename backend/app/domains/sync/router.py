"""REST router for GET /v1/sync stream recovery."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.sync.service import read_sync
from app.domains.sync.wire import SyncResponse

router = APIRouter(tags=["sync"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    403: {"$ref": "#/components/responses/forbidden"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_SYNC_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.get("/sync", status_code=200, response_model=SyncResponse, responses=_SYNC_ERRORS)
async def get_sync(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
    stream: Annotated[str, Query(min_length=10, max_length=64)],
    cursor: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> SyncResponse:
    return await read_sync(
        _database(request), actor=actor, stream=stream, cursor=cursor, limit=limit
    )
