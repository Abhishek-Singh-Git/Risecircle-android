"""Isolated S39 timeouts router (NOT mounted on the public release FastAPI app)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.db.runtime import Database
from app.core.security.context import Actor, authorize, scoped
from app.domains.timeouts.queue.service import cancel_queued_timeout, enqueue_or_activate_timeout
from app.domains.timeouts.service import (
    list_my_timeouts,
    override_timeout_lease,
)
from app.domains.timeouts.wire import (
    TimeoutCreateIn,
    TimeoutLeaseOut,
    TimeoutListOut,
    TimeoutOverrideOut,
)


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


def isolated_timeouts_router() -> APIRouter:
    """Test-only router; release builds exclude these routes until P2."""
    router = APIRouter(prefix="/v1", tags=["timeouts-isolated"])

    @router.post(
        "/contracts/{contract_id}/timeouts", response_model=TimeoutLeaseOut, status_code=201
    )
    async def post_contract_timeout(
        contract_id: UUID,
        body: TimeoutCreateIn,
        request: Request,
        response: Response,
        actor: Annotated[Actor, Depends(authorize)],
    ) -> TimeoutLeaseOut:
        response.headers["Cache-Control"] = "no-store"
        async with scoped(_database(request), actor, "timeouts.create", contract_id) as session:
            return await enqueue_or_activate_timeout(
                session, helper_id=actor.subject, contract_id=contract_id, payload=body
            )

    @router.get("/me/timeouts", response_model=TimeoutListOut)
    async def get_my_timeouts(
        request: Request,
        response: Response,
        actor: Annotated[Actor, Depends(authorize)],
    ) -> TimeoutListOut:
        response.headers["Cache-Control"] = "no-store"
        async with scoped(_database(request), actor, "timeouts.list", actor.subject) as session:
            return await list_my_timeouts(session, actor_id=actor.subject)

    @router.post("/timeouts/{lease_id}/override", response_model=TimeoutOverrideOut)
    async def post_override_timeout(
        lease_id: UUID,
        request: Request,
        response: Response,
        actor: Annotated[Actor, Depends(authorize)],
    ) -> TimeoutOverrideOut:
        response.headers["Cache-Control"] = "no-store"
        async with scoped(_database(request), actor, "timeouts.override", lease_id) as session:
            return await override_timeout_lease(session, doer_id=actor.subject, lease_id=lease_id)

    @router.post("/timeouts/{queue_id}/cancel", status_code=204)
    async def post_cancel_queued_timeout(
        queue_id: UUID,
        request: Request,
        response: Response,
        actor: Annotated[Actor, Depends(authorize)],
    ) -> None:
        response.headers["Cache-Control"] = "no-store"
        async with scoped(_database(request), actor, "timeouts.cancel", queue_id) as session:
            await cancel_queued_timeout(session, actor_id=actor.subject, queue_id=queue_id)

    return router
