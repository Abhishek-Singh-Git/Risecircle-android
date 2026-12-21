"""Thin HTML router for S65 public web account deletion (/delete-account)."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import Environment as AppEnv
from app.core.config import load_settings
from app.core.db.runtime import Database
from app.core.limits.ingress import ingress
from app.core.limits.service import Admission, RateLimited
from app.domains.erasure.web import service

router = APIRouter(tags=["erasure-web"], include_in_schema=False)

_TEMPLATES = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parent / "templates"),
    autoescape=select_autoescape(["html", "xml"]),
    enable_async=False,
)
_GENERIC_REQUEST_MESSAGE = (
    "If that email belongs to an active RiseCircle account, we sent a 6-digit verification code. "
    "It expires in 10 minutes."
)
_GENERIC_VERIFY_ERROR = "The verification code is invalid or expired."
_GENERIC_CONFIRM_ERROR = "This confirmation link is invalid or expired. Please start again."


def _security_headers() -> dict[str, str]:
    return {
        "Cache-Control": "no-store",
        "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": (
            "default-src 'none'; style-src 'unsafe-inline'; "
            "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        ),
    }


def _render(
    stage: str,
    *,
    status_code: int = 200,
    csrf_token: str = "",
    message: str | None = None,
    error: str | None = None,
    extra_headers: dict[str, str] | None = None,
    **context: Any,
) -> HTMLResponse:
    html = _TEMPLATES.get_template("delete_account.html").render(
        stage=stage,
        csrf_token=csrf_token,
        message=message,
        error=error,
        **context,
    )
    headers = _security_headers()
    if extra_headers:
        headers.update(extra_headers)
    return HTMLResponse(content=html, status_code=status_code, headers=headers)


def _attach_csrf_cookie(response: HTMLResponse, token: str) -> HTMLResponse:
    env = load_settings().environment
    response.set_cookie(
        key=service.CSRF_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=(env not in {AppEnv.LOCAL, AppEnv.TEST}),
        max_age=1800,
        path="/delete-account",
    )
    return response


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


def _admission(request: Request) -> Admission:
    admission = getattr(request.app.state, "admission", None)
    if not isinstance(admission, Admission):
        raise HTTPException(503)
    return admission


async def _parse_form(request: Request) -> dict[str, str]:
    raw = await request.body()
    if not raw:
        raise HTTPException(400)
    try:
        decoded = raw.decode("utf-8")
        parsed = parse_qs(decoded, keep_blank_values=True, strict_parsing=False, max_num_fields=10)
    except ValueError:
        raise HTTPException(400) from None
    result: dict[str, str] = {}
    for key, values in parsed.items():
        if len(values) != 1:
            raise HTTPException(400)
        result[key] = values[0]
    return result


@router.get("/delete-account", response_class=HTMLResponse)
async def delete_account_page(request: Request) -> HTMLResponse:
    token = request.cookies.get(service.CSRF_COOKIE_NAME) or service.generate_csrf_token()
    if not 16 <= len(token) <= 128:
        token = service.generate_csrf_token()
    return _attach_csrf_cookie(_render("request", csrf_token=token), token)


@router.post("/delete-account/request", response_class=HTMLResponse)
async def delete_account_request(request: Request) -> HTMLResponse:
    form = await _parse_form(request)
    csrf = form.get("csrf_token", "")
    service.verify_csrf(request, csrf)
    admission = _admission(request)
    ip = ingress(request, admission._trusted)
    raw_email = form.get("email", "")
    try:
        email = await service.request_web_deletion_otp(_database(request), admission, ip, raw_email)
    except RateLimited as exc:
        return _attach_csrf_cookie(
            _render(
                "request",
                status_code=429,
                csrf_token=csrf,
                error="Too many requests. Please wait before trying again.",
                extra_headers={"Retry-After": str(exc.seconds)},
            ),
            csrf,
        )
    except HTTPException as exc:
        if exc.status_code == 422:
            return _attach_csrf_cookie(
                _render(
                    "request",
                    status_code=422,
                    csrf_token=csrf,
                    error="Enter a valid email address.",
                ),
                csrf,
            )
        raise
    return _attach_csrf_cookie(
        _render(
            "verify",
            status_code=202,
            csrf_token=csrf,
            message=_GENERIC_REQUEST_MESSAGE,
            email=email,
        ),
        csrf,
    )


@router.post("/delete-account/verify", response_class=HTMLResponse)
async def delete_account_verify(request: Request) -> HTMLResponse:
    form = await _parse_form(request)
    csrf = form.get("csrf_token", "")
    service.verify_csrf(request, csrf)
    admission = _admission(request)
    ip = ingress(request, admission._trusted)
    raw_email = form.get("email", "")
    raw_code = form.get("code", "")
    try:
        outcome = await service.verify_web_deletion_otp(
            _database(request), admission, ip, raw_email, raw_code
        )
    except RateLimited as exc:
        return _attach_csrf_cookie(
            _render(
                "verify",
                status_code=429,
                csrf_token=csrf,
                email=raw_email.strip()[:254],
                error="Too many attempts. Please wait before trying again.",
                extra_headers={"Retry-After": str(exc.seconds)},
            ),
            csrf,
        )
    except HTTPException as exc:
        if exc.status_code in {401, 422}:
            return _attach_csrf_cookie(
                _render(
                    "verify",
                    status_code=401,
                    csrf_token=csrf,
                    email=raw_email.strip()[:254],
                    error=_GENERIC_VERIFY_ERROR,
                ),
                csrf,
            )
        raise
    if outcome.owned_circles:
        return _attach_csrf_cookie(
            _render(
                "blockers",
                status_code=409,
                csrf_token=csrf,
                owned_circles=outcome.owned_circles,
            ),
            csrf,
        )
    return _attach_csrf_cookie(
        _render(
            "confirm",
            status_code=200,
            csrf_token=csrf,
            deletion_grant=outcome.deletion_grant or "",
        ),
        csrf,
    )


@router.post("/delete-account/confirm", response_class=HTMLResponse)
async def delete_account_confirm(request: Request) -> HTMLResponse:
    form = await _parse_form(request)
    csrf = form.get("csrf_token", "")
    service.verify_csrf(request, csrf)
    try:
        receipt, blockers = await service.confirm_web_deletion(
            _database(request),
            form.get("deletion_grant", ""),
            form.get("confirm_irreversible", ""),
        )
    except HTTPException as exc:
        if exc.status_code == 422:
            return _attach_csrf_cookie(
                _render(
                    "confirm",
                    status_code=422,
                    csrf_token=csrf,
                    deletion_grant=form.get("deletion_grant", ""),
                    error="Check the confirmation box to proceed.",
                ),
                csrf,
            )
        if exc.status_code == 401:
            return _attach_csrf_cookie(
                _render(
                    "request",
                    status_code=401,
                    csrf_token=csrf,
                    error=_GENERIC_CONFIRM_ERROR,
                ),
                csrf,
            )
        raise
    if blockers:
        return _attach_csrf_cookie(
            _render(
                "blockers",
                status_code=409,
                csrf_token=csrf,
                owned_circles=blockers,
            ),
            csrf,
        )
    if receipt is None:
        raise HTTPException(500)
    return _render(
        "receipt",
        status_code=202,
        csrf_token=csrf,
        receipt=receipt,
    )
