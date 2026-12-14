"""Isolated S36 usage router (NOT mounted on the public release FastAPI app)."""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.core.db.runtime import Database
from app.core.security.context import Actor, authorize, scoped
from app.domains.usage.service import get_contract_usage_projection, upsert_usage_day
from app.domains.usage.wire import PeerUsageSummaryOut, UsageDayIngestOut, UsageDayPutIn


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


def isolated_usage_router() -> APIRouter:
    """Test-only router; release builds exclude these routes until P1."""
    router = APIRouter(prefix="/v1", tags=["usage-isolated"])

    @router.put("/me/usage-days/{local_date}", response_model=UsageDayIngestOut)
    async def put_usage_day(
        local_date: date,
        body: UsageDayPutIn,
        request: Request,
        response: Response,
        actor: Annotated[Actor, Depends(authorize)],
    ) -> UsageDayIngestOut:
        response.headers["Cache-Control"] = "no-store"
        async with scoped(_database(request), actor, "usage.write", actor.subject) as session:
            return await upsert_usage_day(
                session, owner_id=actor.subject, local_date=local_date, payload=body
            )

    @router.get("/contracts/{contract_id}/usage", response_model=PeerUsageSummaryOut)
    async def get_contract_usage(
        contract_id: UUID,
        request: Request,
        response: Response,
        actor: Annotated[Actor, Depends(authorize)],
        local_date: Annotated[date, Query()],
    ) -> PeerUsageSummaryOut:
        response.headers["Cache-Control"] = "no-store"
        async with scoped(_database(request), actor, "usage.read", contract_id) as session:
            return await get_contract_usage_projection(
                session,
                actor_id=actor.subject,
                contract_id=contract_id,
                local_date=local_date,
            )

    return router
