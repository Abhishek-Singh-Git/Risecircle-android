"""Consent contract lifecycle, replacement, revocation, and hidden-apps services."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import text

from app.core.db.runtime import Database
from app.core.security.context import Actor, scoped
from app.domains.consent.wire import (
    ALL_CONSENT_SCOPES,
    ConsentScope,
    ContractCreateRequest,
    ContractDecisionRequest,
    ContractListResponse,
    ContractReplaceRequest,
    ContractView,
    HiddenAppsPutRequest,
    HiddenAppsResponse,
    TimeoutConditions,
)

_MAX_EXPIRY_DAYS = 30
_PKG_RE = re.compile(r"^[a-zA-Z0-9._-]{3,160}$")


def _validate_expiry_and_conditions(
    expires_at: datetime,
    scopes: list[ConsentScope],
    conditions: TimeoutConditions | None,
) -> dict[str, object]:
    now = datetime.now(UTC)
    if expires_at <= now or expires_at > now + timedelta(days=_MAX_EXPIRY_DAYS):
        raise HTTPException(422)
    if "timeout" in scopes and conditions is None:
        raise HTTPException(422)
    if conditions is not None:
        return conditions.model_dump()
    return {}


def _scopes_map(enabled: Sequence[str] | set[str]) -> dict[ConsentScope, bool]:
    enabled_set = set(enabled)
    return {s: (s in enabled_set) for s in ALL_CONSENT_SCOPES}


async def offer_contract(
    db: Database,
    *,
    actor: Actor,
    circle_id: UUID,
    payload: ContractCreateRequest,
) -> ContractView:
    cond_dict = _validate_expiry_and_conditions(
        payload.expires_at, payload.scopes, payload.conditions
    )
    cid = uuid4()
    async with scoped(db, actor, "consent.contract.offer", cid) as session:
        row = (
            await session.execute(
                text(
                    "SELECT outcome, id, version, state, created_at, updated_at "
                    "FROM consent.offer_contract("
                    ":p_id, :p_circle, :p_doer, :p_helper, :p_scopes, "
                    "CAST(:p_cond AS jsonb), :p_exp)"
                ),
                {
                    "p_id": cid,
                    "p_circle": circle_id,
                    "p_doer": actor.subject,
                    "p_helper": payload.helper_id,
                    "p_scopes": list(dict.fromkeys(payload.scopes)),
                    "p_cond": json.dumps(cond_dict),
                    "p_exp": payload.expires_at,
                },
            )
        ).one()
    if row.outcome == "self_grant":
        raise HTTPException(422)
    if row.outcome == "forbidden":
        raise HTTPException(403)
    if row.outcome == "conflict":
        raise HTTPException(409)
    return ContractView(
        id=row.id,
        circle_id=circle_id,
        doer_id=actor.subject,
        helper_id=payload.helper_id,
        version=int(row.version),
        state=str(row.state),
        scopes=_scopes_map(payload.scopes),
        conditions=payload.conditions,
        expires_at=payload.expires_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def list_my_contracts(db: Database, *, actor: Actor) -> ContractListResponse:
    async with scoped(db, actor, "consent.contract.list", actor.subject) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, circle_id, doer_id, helper_id, version, state, "
                    "conditions, expires_at, created_at, updated_at, enabled_scopes "
                    "FROM consent.list_for_actor(:p_actor)"
                ),
                {"p_actor": actor.subject},
            )
        ).all()
    items = [
        ContractView(
            id=r.id,
            circle_id=r.circle_id,
            doer_id=r.doer_id,
            helper_id=r.helper_id,
            version=int(r.version),
            state=str(r.state),
            scopes=_scopes_map(list(r.enabled_scopes or [])),
            conditions=TimeoutConditions.model_validate(r.conditions) if r.conditions else None,
            expires_at=r.expires_at,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]
    return ContractListResponse(items=items)


async def decide_contract(
    db: Database,
    *,
    actor: Actor,
    contract_id: UUID,
    payload: ContractDecisionRequest,
    accept: bool,
) -> ContractView:
    async with scoped(db, actor, "consent.contract.decide", contract_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT outcome FROM consent.decide_contract("
                    ":p_id, :p_helper, :p_ver, :p_accept)"
                ),
                {
                    "p_id": contract_id,
                    "p_helper": actor.subject,
                    "p_ver": payload.version,
                    "p_accept": accept,
                },
            )
        ).one()
    if row.outcome == "not_found":
        raise HTTPException(404)
    if row.outcome == "forbidden":
        raise HTTPException(403)
    if row.outcome == "conflict":
        raise HTTPException(409)
    all_contracts = await list_my_contracts(db, actor=actor)
    for item in all_contracts.items:
        if item.id == contract_id:
            return item
    raise HTTPException(404)


async def revoke_contract(
    db: Database,
    *,
    actor: Actor,
    contract_id: UUID,
) -> ContractView:
    async with scoped(db, actor, "consent.contract.revoke", contract_id) as session:
        row = (
            await session.execute(
                text("SELECT outcome FROM consent.revoke_contract(:p_id, :p_actor)"),
                {"p_id": contract_id, "p_actor": actor.subject},
            )
        ).one()
    if row.outcome == "not_found":
        raise HTTPException(404)
    all_contracts = await list_my_contracts(db, actor=actor)
    for item in all_contracts.items:
        if item.id == contract_id:
            return item
    raise HTTPException(404)


async def replace_contract(
    db: Database,
    *,
    actor: Actor,
    contract_id: UUID,
    payload: ContractReplaceRequest,
) -> ContractView:
    cond_dict = _validate_expiry_and_conditions(
        payload.expires_at, payload.scopes, payload.conditions
    )
    async with scoped(db, actor, "consent.contract.replace", contract_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT outcome FROM consent.replace_contract("
                    ":p_id, :p_doer, :p_ver, :p_scopes, CAST(:p_cond AS jsonb), :p_exp)"
                ),
                {
                    "p_id": contract_id,
                    "p_doer": actor.subject,
                    "p_ver": payload.version,
                    "p_scopes": list(dict.fromkeys(payload.scopes)),
                    "p_cond": json.dumps(cond_dict),
                    "p_exp": payload.expires_at,
                },
            )
        ).one()
    if row.outcome == "not_found":
        raise HTTPException(404)
    if row.outcome == "forbidden":
        raise HTTPException(403)
    if row.outcome == "conflict":
        raise HTTPException(409)
    all_contracts = await list_my_contracts(db, actor=actor)
    for item in all_contracts.items:
        if item.id == contract_id:
            return item
    raise HTTPException(404)


async def get_hidden_apps(db: Database, *, actor: Actor) -> HiddenAppsResponse:
    async with scoped(db, actor, "consent.hidden_apps.read", actor.subject) as session:
        rows = (
            await session.execute(
                text("SELECT package_name FROM consent.get_hidden_apps(:p_owner)"),
                {"p_owner": actor.subject},
            )
        ).all()
    return HiddenAppsResponse(packages=[str(r.package_name) for r in rows])


async def put_hidden_apps(
    db: Database,
    *,
    actor: Actor,
    payload: HiddenAppsPutRequest,
) -> HiddenAppsResponse:
    cleaned: list[str] = []
    seen: set[str] = set()
    for pkg in payload.packages:
        p = pkg.strip()
        if not _PKG_RE.fullmatch(p):
            raise HTTPException(422)
        if p not in seen:
            seen.add(p)
            cleaned.append(p)
    async with scoped(db, actor, "consent.hidden_apps.write", actor.subject) as session:
        await session.execute(
            text("SELECT consent.set_hidden_apps(:p_owner, :p_pkgs)"),
            {"p_owner": actor.subject, "p_pkgs": cleaned},
        )
    return HiddenAppsResponse(packages=cleaned)
