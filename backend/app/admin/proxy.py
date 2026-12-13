"""Trusted proxy allowlist enforcement for workforce admin ingress."""

from __future__ import annotations

import ipaddress

from fastapi import Request
from starlette.exceptions import HTTPException

from app.admin.config import IpNetwork

_FORWARD_HEADERS = ("x-forwarded-for", "x-forwarded-proto", "x-forwarded-host", "forwarded")


def verify_trusted_proxy(request: Request, allowlist: tuple[IpNetwork, ...]) -> str:
    """Reject requests from untrusted peers or with spoofed forwarding headers."""
    client = request.client
    if client is None or not client.host:
        raise HTTPException(403, detail="untrusted_proxy")
    try:
        peer_ip = ipaddress.ip_address(client.host)
    except ValueError:
        raise HTTPException(403, detail="untrusted_proxy") from None

    if not any(peer_ip in net for net in allowlist):
        raise HTTPException(403, detail="untrusted_proxy")

    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for is not None:
        parts = [p.strip() for p in forwarded_for.split(",") if p.strip()]
        if not parts:
            raise HTTPException(403, detail="invalid_forwarded_header")
        for part in parts:
            try:
                ipaddress.ip_address(part)
            except ValueError:
                raise HTTPException(403, detail="invalid_forwarded_header") from None
        return parts[0]

    for header in _FORWARD_HEADERS[1:]:
        if header in request.headers and not request.headers[header].strip():
            raise HTTPException(403, detail="invalid_forwarded_header")

    return str(peer_ip)
