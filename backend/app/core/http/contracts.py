"""Canonical, offline public contract exporter. No runtime schema endpoint."""

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import FastAPI

from app.core.http.wire import ERRORS, Envelope, Page, PageRequest, Resource, envelope
from app.domains.media.intents.wire import UploadStatusResponse

ROOT = Path(__file__).resolve().parents[4] / "contracts"
SAMPLE = UUID("4c582031-672e-42fc-bf87-ec51f9bf2b0a")


def examples() -> dict[str, object]:
    return {str(status): envelope(status, SAMPLE).model_dump(mode="json") for status in ERRORS}


def attach_contract(app: FastAPI) -> None:
    original = app.openapi

    def schema() -> dict[str, Any]:
        document = original()
        components = document.setdefault("components", {})
        schemas = components.setdefault("schemas", {})
        for name, model in (
            ("Envelope", Envelope),
            ("PageRequest", PageRequest),
            ("ResourcePage", Page[Resource]),
        ):
            definition = model.model_json_schema(ref_template="#/components/schemas/{model}")
            schemas.update(definition.pop("$defs", {}))
            schemas[name] = definition
        responses = components.setdefault("responses", {})
        for status, example in examples().items():
            code, description = ERRORS[int(status)]
            responses[code] = {
                "description": description,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/Envelope"},
                        "example": example,
                    }
                },
            }
        responses["rate_limited"]["headers"] = {
            "Retry-After": {
                "description": "Seconds until all exceeded windows reopen.",
                "required": True,
                "schema": {"type": "integer", "minimum": 1},
            }
        }
        return document

    app.openapi = schema  # type: ignore[method-assign]


def artifacts(app: FastAPI) -> dict[str, bytes]:
    page = Page[Resource].model_validate_json(
        json.dumps(
            {
                "items": [{"id": str(SAMPLE), "version": 1}],
                "next_cursor": None,
                "server_time": "2026-12-13T00:00:00Z",
            }
        )
    )
    documents = {
        "scalars.json": {
            "date": date(2026, 12, 13).isoformat(),
            "duration_ms": 1250,
            "timestamp": page.model_dump(mode="json")["server_time"],
        },
        "openapi.json": app.openapi(),
        "proof-ready.json": UploadStatusResponse(
            intent_id=SAMPLE,
            attempt_id=UUID("42d01374-0600-4d6f-9996-e083420d1420"),
            kind="image/jpeg",
            state="ready",
            expires_at=datetime.fromisoformat("2026-12-23T10:15:00Z"),
            asset_id=UUID("e1f534a8-14ae-46f7-9012-d414066cda25"),
        ).model_dump(mode="json"),
        "errors.json": examples(),
        "page.json": page.model_dump(mode="json"),
    }
    return {
        name: (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
        for name, data in documents.items()
    }


if __name__ == "__main__":
    from app.main import create_app

    for filename, content in artifacts(create_app()).items():
        (ROOT / filename).write_bytes(content)
