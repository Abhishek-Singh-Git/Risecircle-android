"""Reusable auditable case-authorization port scoped by explicit assignment."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class AdminIdentity:
    session_id: UUID
    admin_principal_id: UUID
    csrf_token: str
    display_name: str
    roles: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AssignedCase:
    case_ref: UUID
    case_kind: str
    status: str
    assigned_at: datetime


@dataclass(frozen=True, slots=True)
class CaseAccessDecision:
    allowed: bool
    case_ref: UUID
    case_kind: str | None
    status: str | None


class CaseAuthorizationPort(Protocol):
    async def list_assigned(
        self,
        session: AsyncSession,
        admin: AdminIdentity,
    ) -> list[AssignedCase]: ...

    async def authorize_case(
        self,
        session: AsyncSession,
        admin: AdminIdentity,
        case_ref: UUID,
        *,
        action: str,
    ) -> CaseAccessDecision: ...

    async def record_audit(
        self,
        session: AsyncSession,
        admin: AdminIdentity,
        *,
        action: str,
        case_ref: UUID | None,
        outcome: str,
        reason: str,
    ) -> UUID: ...


class PostgresCaseAuthorizationPort:
    """Enforces assignment-scoped case visibility and append-only access audits."""

    async def list_assigned(
        self,
        session: AsyncSession,
        admin: AdminIdentity,
    ) -> list[AssignedCase]:
        rows = (
            await session.execute(
                text(
                    "SELECT case_ref, case_kind, status, assigned_at "
                    "FROM admin.list_assigned_cases(:p_admin_id)"
                ),
                {"p_admin_id": admin.admin_principal_id},
            )
        ).all()
        await self.record_audit(
            session,
            admin,
            action="case.list",
            case_ref=None,
            outcome="allowed",
            reason="assigned_scope",
        )
        return [
            AssignedCase(
                case_ref=row.case_ref,
                case_kind=str(row.case_kind),
                status=str(row.status),
                assigned_at=row.assigned_at,
            )
            for row in rows
        ]

    async def authorize_case(
        self,
        session: AsyncSession,
        admin: AdminIdentity,
        case_ref: UUID,
        *,
        action: str,
    ) -> CaseAccessDecision:
        row = (
            await session.execute(
                text(
                    "SELECT allowed, case_kind, status "
                    "FROM admin.authorize_case_access("
                    ":p_admin_id, :p_session_id, :p_case_ref, :p_action)"
                ),
                {
                    "p_admin_id": admin.admin_principal_id,
                    "p_session_id": admin.session_id,
                    "p_case_ref": case_ref,
                    "p_action": action,
                },
            )
        ).one()
        return CaseAccessDecision(
            allowed=bool(row.allowed),
            case_ref=case_ref,
            case_kind=str(row.case_kind) if row.case_kind is not None else None,
            status=str(row.status) if row.status is not None else None,
        )

    async def record_audit(
        self,
        session: AsyncSession,
        admin: AdminIdentity,
        *,
        action: str,
        case_ref: UUID | None,
        outcome: str,
        reason: str,
    ) -> UUID:
        audit_id = (
            await session.execute(
                text(
                    "SELECT admin.record_case_audit("
                    ":p_admin_id, :p_session_id, :p_action, :p_case_ref, :p_outcome, :p_reason)"
                ),
                {
                    "p_admin_id": admin.admin_principal_id,
                    "p_session_id": admin.session_id,
                    "p_action": action,
                    "p_case_ref": case_ref,
                    "p_outcome": outcome,
                    "p_reason": reason[:120],
                },
            )
        ).scalar_one()
        if not isinstance(audit_id, UUID):
            raise RuntimeError("invalid audit id")
        return audit_id
