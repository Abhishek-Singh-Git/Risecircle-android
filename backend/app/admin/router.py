"""Private workforce administration routes (/admin/*). Never mounted on public ingress."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException
from starlette.templating import Jinja2Templates

from app.admin.config import AdminSettings
from app.admin.oidc import (
    OidcUnavailableError,
    OidcVerificationError,
    build_authorization_url,
    exchange_and_verify_id_token,
    generate_pkce_pair,
)
from app.admin.proxy import verify_trusted_proxy
from app.core.audit.port import AdminIdentity, PostgresCaseAuthorizationPort
from app.core.db.runtime import Database

SESSION_COOKIE = "rise_admin_session"
_TEMPLATES = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))
_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; form-action 'self'; "
        "frame-ancestors 'none'; base-uri 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
}


def _digest(key: bytes, token: str) -> bytes:
    return hmac.new(key, token.encode("utf-8"), hashlib.sha256).digest()


def _apply_headers(response: Response) -> Response:
    for header, value in _SECURITY_HEADERS.items():
        response.headers[header] = value
    return response


def _reject_bearer(request: Request) -> None:
    if "authorization" in request.headers:
        raise HTTPException(401, detail="bearer_rejected_on_admin")


async def _require_admin(request: Request, settings: AdminSettings) -> AdminIdentity:
    verify_trusted_proxy(request, settings.trusted_proxies)
    _reject_bearer(request)
    raw_cookie = request.cookies.get(SESSION_COOKIE)
    if not raw_cookie:
        raise HTTPException(401, detail="admin_session_required")
    db: Database = request.app.state.database
    token_digest = _digest(settings.session_hmac_key, raw_cookie)
    async with db.transaction() as session:
        row = (
            await session.execute(
                text(
                    "SELECT session_id, admin_principal_id, csrf_token, display_name, roles "
                    "FROM admin.verify_admin_session(:p_digest)"
                ),
                {"p_digest": token_digest},
            )
        ).first()
    if row is None:
        raise HTTPException(401, detail="admin_session_invalid")
    return AdminIdentity(
        session_id=row.session_id,
        admin_principal_id=row.admin_principal_id,
        csrf_token=str(row.csrf_token),
        display_name=str(row.display_name),
        roles=tuple(str(r) for r in row.roles),
    )


async def _verify_csrf(request: Request, admin: AdminIdentity) -> None:
    supplied = request.headers.get("x-csrf-token")
    if supplied is None:
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("application/x-www-form-urlencoded"):
            form = await request.form()
            raw = form.get("csrf_token")
            supplied = raw if isinstance(raw, str) else None
    if not supplied or not hmac.compare_digest(supplied, admin.csrf_token):
        raise HTTPException(403, detail="csrf_invalid")


def build_admin_router(
    settings: AdminSettings,
    *,
    oidc_transport: httpx.AsyncBaseTransport | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/admin", include_in_schema=False)
    audit_port = PostgresCaseAuthorizationPort()

    @router.get("/login")
    async def admin_login(request: Request) -> Response:
        verify_trusted_proxy(request, settings.trusted_proxies)
        _reject_bearer(request)
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        code_verifier, code_challenge = generate_pkce_pair()
        db: Database = request.app.state.database
        async with db.transaction() as session:
            await session.execute(
                text("SELECT admin.create_oidc_state(:p_digest, :p_nonce, :p_verifier, :p_ttl)"),
                {
                    "p_digest": _digest(settings.session_hmac_key, state),
                    "p_nonce": nonce,
                    "p_verifier": code_verifier,
                    "p_ttl": 300,
                },
            )
        url = build_authorization_url(
            settings,
            state=state,
            nonce=nonce,
            code_challenge=code_challenge,
        )
        return _apply_headers(RedirectResponse(url=url, status_code=302))

    @router.get("/callback")
    async def admin_callback(request: Request, code: str = "", state: str = "") -> Response:
        verify_trusted_proxy(request, settings.trusted_proxies)
        _reject_bearer(request)
        if not code or not state:
            raise HTTPException(400, detail="missing_oidc_params")
        db: Database = request.app.state.database
        async with db.transaction() as session:
            consumed = (
                await session.execute(
                    text("SELECT nonce, code_verifier FROM admin.consume_oidc_state(:p_digest)"),
                    {"p_digest": _digest(settings.session_hmac_key, state)},
                )
            ).first()
        if consumed is None:
            raise HTTPException(401, detail="invalid_oidc_state")
        try:
            claims = await exchange_and_verify_id_token(
                settings,
                code=code,
                code_verifier=str(consumed.code_verifier),
                expected_nonce=str(consumed.nonce),
                transport=oidc_transport,
            )
        except OidcUnavailableError:
            raise HTTPException(503, detail="oidc_unavailable") from None
        except OidcVerificationError as exc:
            raise HTTPException(403, detail=str(exc)) from None

        raw_session = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        async with db.transaction() as session:
            opened = (
                await session.execute(
                    text(
                        "SELECT session_id, admin_principal_id, roles "
                        "FROM admin.open_admin_session("
                        ":p_issuer, :p_sub, :p_digest, :p_csrf, :p_mfa, :p_sid, :p_aid)"
                    ),
                    {
                        "p_issuer": claims.issuer,
                        "p_sub": claims.sub,
                        "p_digest": _digest(settings.session_hmac_key, raw_session),
                        "p_csrf": csrf_token,
                        "p_mfa": claims.amr_mfa,
                        "p_sid": uuid4(),
                        "p_aid": uuid4(),
                    },
                )
            ).first()
        if opened is None:
            raise HTTPException(403, detail="admin_not_authorized")

        resp = RedirectResponse(url="/admin/cases", status_code=302)
        resp.set_cookie(
            key=SESSION_COOKIE,
            value=raw_session,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
            path="/admin",
            max_age=8 * 3600,
        )
        return _apply_headers(resp)

    @router.post("/logout")
    async def admin_logout(request: Request) -> Response:
        admin = await _require_admin(request, settings)
        await _verify_csrf(request, admin)
        raw_cookie = request.cookies.get(SESSION_COOKIE, "")
        db: Database = request.app.state.database
        async with db.transaction() as session:
            await session.execute(
                text("SELECT admin.revoke_admin_session(:p_digest, :p_aid)"),
                {
                    "p_digest": _digest(settings.session_hmac_key, raw_cookie),
                    "p_aid": uuid4(),
                },
            )
        resp = Response(status_code=204)
        resp.delete_cookie(key=SESSION_COOKIE, path="/admin")
        return _apply_headers(resp)

    @router.get("/cases")
    async def admin_cases(request: Request) -> Response:
        admin = await _require_admin(request, settings)
        db: Database = request.app.state.database
        async with db.transaction() as session:
            cases = await audit_port.list_assigned(session, admin)
        if "application/json" in request.headers.get("accept", ""):
            return _apply_headers(
                JSONResponse(
                    {
                        "cases": [
                            {
                                "case_ref": str(c.case_ref),
                                "case_kind": c.case_kind,
                                "status": c.status,
                            }
                            for c in cases
                        ]
                    }
                )
            )
        return _apply_headers(
            _TEMPLATES.TemplateResponse(
                request,
                "cases.html",
                {"admin": admin, "cases": cases},
            )
        )

    @router.get("/cases/{case_ref}")
    async def admin_case_detail(request: Request, case_ref: UUID) -> Response:
        admin = await _require_admin(request, settings)
        db: Database = request.app.state.database
        async with db.transaction() as session:
            decision = await audit_port.authorize_case(session, admin, case_ref, action="case.view")
        if not decision.allowed:
            raise HTTPException(403, detail="case_not_assigned")
        return _apply_headers(
            _TEMPLATES.TemplateResponse(
                request,
                "case_detail.html",
                {"admin": admin, "case": decision},
            )
        )

    @router.post("/cases/{case_ref}/touch")
    async def admin_case_touch(request: Request, case_ref: UUID) -> Response:
        admin = await _require_admin(request, settings)
        await _verify_csrf(request, admin)
        db: Database = request.app.state.database
        async with db.transaction() as session:
            decision = await audit_port.authorize_case(
                session, admin, case_ref, action="case.touch"
            )
        if not decision.allowed:
            raise HTTPException(403, detail="case_not_assigned")
        return _apply_headers(JSONResponse({"status": "recorded", "case_ref": str(case_ref)}))

    return router
