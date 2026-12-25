"""REST router for partner availability and assignments."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.partners import service
from app.domains.partners.wire import (
    AssignmentListResponse,
    AvailabilityListResponse,
    AvailabilityPutRequest,
    AvailabilityResponse,
)

router = APIRouter(tags=["partners"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    403: {"$ref": "#/components/responses/forbidden"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_PARTNER_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.get(
    "/me/availability",
    status_code=200,
    response_model=AvailabilityListResponse,
    responses=_PARTNER_ERRORS,
)
async def get_availability(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
    circle_id: Annotated[str | None, Query(max_length=36)] = None,
    local_date: Annotated[date | None, Query(alias="date")] = None,
) -> AvailabilityListResponse:
    return await service.list_availability(
        _database(request), actor=actor, circle_id=circle_id, local_date=local_date
    )


@router.put(
    "/me/availability",
    status_code=200,
    response_model=AvailabilityResponse,
    responses=_PARTNER_ERRORS,
)
async def put_availability(
    request: Request,
    payload: AvailabilityPutRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> AvailabilityResponse:
    return await service.set_availability(_database(request), actor=actor, payload=payload)


@router.get(
    "/me/assignments",
    status_code=200,
    response_model=AssignmentListResponse,
    responses=_PARTNER_ERRORS,
)
async def get_assignments(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> AssignmentListResponse:
    return await service.list_assignments(_database(request), actor=actor)
