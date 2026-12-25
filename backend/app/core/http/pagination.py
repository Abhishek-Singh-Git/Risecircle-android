"""Opaque keyset cursor codec for descending created_at + ascending UUID pagination."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException


def encode_page_cursor(created_at: datetime, item_id: UUID) -> str:
    ts = created_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
    raw = json.dumps({"t": ts, "id": str(item_id)}, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_page_cursor(token: str) -> tuple[datetime, UUID]:
    if not token or len(token) > 256:
        raise HTTPException(status_code=422, detail="invalid_cursor")
    padded = token + "=" * (-len(token) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if not isinstance(data, dict) or set(data.keys()) != {"t", "id"}:
            raise ValueError("bad shape")
        raw_ts = str(data["t"])
        if raw_ts.endswith("Z"):
            raw_ts = raw_ts[:-1] + "+00:00"
        ts = datetime.fromisoformat(raw_ts)
        if ts.tzinfo is None:
            raise ValueError("naive timestamp")
        return ts.astimezone(UTC), UUID(str(data["id"]))
    except Exception:
        raise HTTPException(status_code=422, detail="invalid_cursor") from None
