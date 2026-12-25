"""REST router for versioned accountability contracts and hidden apps."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import Actor, authorize
from app.domains.consent import service
from app.domains.consent.wire import (
    ContractCreateRequest,
    ContractDecisionRequest,
    ContractListResponse,
    ContractReplaceRequest,
    ContractView,
    HiddenAppsPutRequest,
    HiddenAppsResponse,
)

router = APIRouter(tags=["consent"])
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
_CONSENT_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.post(
    "/circles/{circle_id}/contracts",
    status_code=201,
    response_model=ContractView,
    responses=_CONSENT_ERRORS,
)
async def post_contract(
    request: Request,
    circle_id: UUID,
    payload: ContractCreateRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> ContractView:
    return await service.offer_contract(
        _database(request), actor=actor, circle_id=circle_id, payload=payload
    )


@router.get(
    "/me/contracts",
    status_code=200,
    response_model=ContractListResponse,
    responses=_CONSENT_ERRORS,
)
async def get_my_contracts(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> ContractListResponse:
    return await service.list_my_contracts(_database(request), actor=actor)


@router.post(
    "/contracts/{contract_id}/accept",
    status_code=200,
    response_model=ContractView,
    responses=_CONSENT_ERRORS,
)
async def accept_contract(
    request: Request,
    contract_id: UUID,
    payload: ContractDecisionRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> ContractView:
    return await service.decide_contract(
        _database(request), actor=actor, contract_id=contract_id, payload=payload, accept=True
    )


@router.post(
    "/contracts/{contract_id}/decline",
    status_code=200,
    response_model=ContractView,
    responses=_CONSENT_ERRORS,
)
async def decline_contract(
    request: Request,
    contract_id: UUID,
    payload: ContractDecisionRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> ContractView:
    return await service.decide_contract(
        _database(request), actor=actor, contract_id=contract_id, payload=payload, accept=False
    )


@router.post(
    "/contracts/{contract_id}/revoke",
    status_code=200,
    response_model=ContractView,
    responses=_CONSENT_ERRORS,
)
async def revoke_contract(
    request: Request,
    contract_id: UUID,
    actor: Annotated[Actor, Depends(authorize)],
) -> ContractView:
    return await service.revoke_contract(_database(request), actor=actor, contract_id=contract_id)


@router.post(
    "/contracts/{contract_id}/replace",
    status_code=200,
    response_model=ContractView,
    responses=_CONSENT_ERRORS,
)
async def replace_contract(
    request: Request,
    contract_id: UUID,
    payload: ContractReplaceRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> ContractView:
    return await service.replace_contract(
        _database(request), actor=actor, contract_id=contract_id, payload=payload
    )


@router.get(
    "/me/hidden-apps",
    status_code=200,
    response_model=HiddenAppsResponse,
    responses=_CONSENT_ERRORS,
)
async def get_hidden_apps(
    request: Request,
    actor: Annotated[Actor, Depends(authorize)],
) -> HiddenAppsResponse:
    return await service.get_hidden_apps(_database(request), actor=actor)


@router.put(
    "/me/hidden-apps",
    status_code=200,
    response_model=HiddenAppsResponse,
    responses=_CONSENT_ERRORS,
)
async def put_hidden_apps(
    request: Request,
    payload: HiddenAppsPutRequest,
    actor: Annotated[Actor, Depends(authorize)],
) -> HiddenAppsResponse:
    return await service.put_hidden_apps(_database(request), actor=actor, payload=payload)
