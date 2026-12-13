"""Private admin safety moderation queue routes (/admin/cases/safety/*)."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException
from starlette.templating import Jinja2Templates

from app.admin.config import AdminSettings
from app.admin.router import _apply_headers, _require_admin, _verify_csrf
from app.core.audit.port import PostgresCaseAuthorizationPort
from app.core.db.runtime import Database

_TEMPLATES = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))
_VALID_ACTIONS = frozenset({"restrict_content", "restrict_access", "dismiss", "escalate"})


def build_safety_admin_router(settings: AdminSettings) -> APIRouter:
    router = APIRouter(prefix="/admin/cases/safety", include_in_schema=False)
    audit_port = PostgresCaseAuthorizationPort()

    @router.get("")
    async def safety_queue(request: Request) -> Response:
        admin = await _require_admin(request, settings)
        db: Database = request.app.state.database
        async with db.transaction() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT report_id, kind, target_id, reason, status, "
                        "escalation_due_at, created_at "
                        "FROM safety.list_assigned_safety_cases(:p_admin_id)"
                    ),
                    {"p_admin_id": admin.admin_principal_id},
                )
            ).all()
            await audit_port.record_audit(
                session,
                admin,
                action="safety.queue.list",
                case_ref=None,
                outcome="allowed",
                reason="assigned_scope",
            )
        if "application/json" in request.headers.get("accept", ""):
            return _apply_headers(
                JSONResponse(
                    {
                        "cases": [
                            {
                                "report_id": str(r.report_id),
                                "kind": str(r.kind),
                                "target_id": str(r.target_id),
                                "reason": str(r.reason),
                                "status": str(r.status),
                                "escalation_due_at": r.escalation_due_at.isoformat(),
                            }
                            for r in rows
                        ]
                    }
                )
            )
        return _apply_headers(
            _TEMPLATES.TemplateResponse(
                request,
                "safety_queue.html",
                {"admin": admin, "cases": rows},
            )
        )

    @router.get("/{report_id}")
    async def safety_case_detail(request: Request, report_id: UUID) -> Response:
        admin = await _require_admin(request, settings)
        db: Database = request.app.state.database
        async with db.transaction() as session:
            decision = await audit_port.authorize_case(
                session, admin, report_id, action="safety.case.view"
            )
            if not decision.allowed:
                raise HTTPException(403, detail="safety_case_not_assigned")
            row = (
                await session.execute(
                    text(
                        "SELECT report_id, kind, target_id, reason, status, "
                        "escalation_due_at, created_at "
                        "FROM safety.get_assigned_safety_case(:p_admin_id, :p_report_id)"
                    ),
                    {"p_admin_id": admin.admin_principal_id, "p_report_id": report_id},
                )
            ).first()
        if row is None:
            raise HTTPException(404, detail="safety_case_not_found")
        return _apply_headers(
            _TEMPLATES.TemplateResponse(
                request,
                "safety_case.html",
                {"admin": admin, "item": row},
            )
        )

    @router.post("/{report_id}/action")
    async def safety_case_action(request: Request, report_id: UUID) -> Response:
        admin = await _require_admin(request, settings)
        await _verify_csrf(request, admin)

        action = ""
        reason = ""
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("application/json"):
            body = await request.json()
            if isinstance(body, dict):
                action = str(body.get("action", "")).strip()
                reason = str(body.get("reason", "")).strip()
        elif content_type.startswith("application/x-www-form-urlencoded"):
            form = await request.form()
            action = str(form.get("action", "")).strip()
            reason = str(form.get("reason", "")).strip()

        if action not in _VALID_ACTIONS or not (1 <= len(reason) <= 500):
            raise HTTPException(422, detail="invalid_moderation_action")

        db: Database = request.app.state.database
        async with db.transaction() as session:
            row = (
                await session.execute(
                    text(
                        "SELECT applied, new_status FROM safety.apply_moderation_action("
                        ":p_admin_id, :p_session_id, :p_report_id, :p_action, :p_reason)"
                    ),
                    {
                        "p_admin_id": admin.admin_principal_id,
                        "p_session_id": admin.session_id,
                        "p_report_id": report_id,
                        "p_action": action,
                        "p_reason": reason,
                    },
                )
            ).one()
        if not bool(row.applied):
            raise HTTPException(403, detail="safety_case_not_assigned")
        return _apply_headers(
            JSONResponse(
                {
                    "report_id": str(report_id),
                    "action": action,
                    "status": str(row.new_status),
                }
            )
        )

    return router
