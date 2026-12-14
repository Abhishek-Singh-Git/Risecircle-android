"""REST router for device installation push token bindings."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS
from app.core.security.context import SessionContext, authorize_session
from app.domains.devices.service import bind_device, unbind_device
from app.domains.devices.wire import DeviceBindingResponse, DeviceBindRequest

router = APIRouter(tags=["devices"])
_COMMON_ERRORS = {
    400: {"$ref": "#/components/responses/malformed"},
    401: {"$ref": "#/components/responses/unauthorized"},
    422: {"$ref": "#/components/responses/invalid"},
    429: {"$ref": "#/components/responses/rate_limited"},
    500: {"$ref": "#/components/responses/internal_error"},
    503: {"$ref": "#/components/responses/unavailable"},
}
_DEVICE_ERRORS: dict[int | str, dict[str, Any]] = {
    code: desc for code, desc in _COMMON_ERRORS.items() if code in ERRORS or code == 429
}


def _database(request: Request) -> Database:
    db = getattr(request.app.state, "database", None)
    if not isinstance(db, Database):
        raise HTTPException(503)
    return db


@router.put(
    "/me/devices/{installation}",
    status_code=200,
    response_model=DeviceBindingResponse,
    responses=_DEVICE_ERRORS,
)
async def put_device(
    request: Request,
    installation: str,
    payload: DeviceBindRequest,
    ctx: Annotated[SessionContext, Depends(authorize_session)],
) -> DeviceBindingResponse:
    return await bind_device(
        _database(request), ctx=ctx, installation=installation, payload=payload
    )


@router.delete("/me/devices/{installation}", status_code=204, responses=_DEVICE_ERRORS)
async def delete_device(
    request: Request,
    installation: str,
    ctx: Annotated[SessionContext, Depends(authorize_session)],
) -> Response:
    await unbind_device(_database(request), ctx=ctx, installation=installation)
    return Response(status_code=204)
