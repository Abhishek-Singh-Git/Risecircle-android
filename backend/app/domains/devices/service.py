"""Device installation binding and revocation services."""

from __future__ import annotations

import re
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text

from app.core.db.runtime import Database
from app.core.security.context import SessionContext, scoped
from app.domains.devices.security import encrypt_token, token_fingerprint
from app.domains.devices.wire import DeviceBindingResponse, DeviceBindRequest

_INSTALLATION_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


def validate_installation_id(installation: str) -> str:
    if not _INSTALLATION_RE.fullmatch(installation):
        raise HTTPException(422)
    return installation


async def bind_device(
    db: Database,
    *,
    ctx: SessionContext,
    installation: str,
    payload: DeviceBindRequest,
) -> DeviceBindingResponse:
    inst = validate_installation_id(installation)
    fp = token_fingerprint(payload.token)
    enc = encrypt_token(payload.token)
    async with scoped(db, ctx.actor, "devices.bind", ctx.session_id) as session:
        row = (
            await session.execute(
                text(
                    "SELECT accepted, binding_generation, updated_at "
                    "FROM devices.upsert_binding("
                    ":p_id, :p_principal, :p_session, :p_inst, :p_platform, :p_fp, :p_enc)"
                ),
                {
                    "p_id": uuid4(),
                    "p_principal": ctx.actor.subject,
                    "p_session": ctx.session_id,
                    "p_inst": inst,
                    "p_platform": payload.platform,
                    "p_fp": fp,
                    "p_enc": enc,
                },
            )
        ).one()
    if not bool(row.accepted):
        raise HTTPException(401)
    return DeviceBindingResponse(
        installation_id=inst,
        platform=payload.platform,
        binding_generation=int(row.binding_generation),
        updated_at=row.updated_at,
    )


async def unbind_device(
    db: Database,
    *,
    ctx: SessionContext,
    installation: str,
) -> None:
    inst = validate_installation_id(installation)
    async with scoped(db, ctx.actor, "devices.unbind", ctx.session_id) as session:
        await session.execute(
            text("SELECT devices.unbind_installation(:p_principal, :p_inst)"),
            {"p_principal": ctx.actor.subject, "p_inst": inst},
        )
