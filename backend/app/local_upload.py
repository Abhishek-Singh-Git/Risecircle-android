"""Standalone HTTPS PUT service. Keep this off the API and its credential boundary."""

import argparse
import asyncio
import re
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request, Response

from app.adapters.storage.local import PORT, LocalStorage, configured_storage


def upload_app(storage: LocalStorage) -> FastAPI:
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)

    @app.put("/put/{token}")
    async def put(token: str, request: Request) -> Response:
        headers = request.headers
        if (
            request.url.scheme != "https"
            or headers.getlist("host") != [storage.authority]
            or request.scope["query_string"]
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
            or request.scope["raw_path"] != f"/put/{token}".encode()
            or any(
                name in headers
                for name in (
                    "authorization",
                    "cookie",
                    "proxy-authorization",
                    "transfer-encoding",
                    "content-encoding",
                    "origin",
                )
            )
        ):
            return Response(status_code=403)
        expected = await asyncio.to_thread(storage.grant, token)
        if expected is None:
            return Response(status_code=403)
        if (
            headers.getlist("if-none-match") != ["*"]
            or headers.getlist("content-type") != [expected.content_type]
            or headers.getlist("content-length") != [str(expected.size)]
            or headers.getlist("x-amz-checksum-sha256") != [expected.sha256_b64]
        ):
            return Response(status_code=400)
        body = bytearray()
        try:
            async with asyncio.timeout(60):
                async for part in request.stream():
                    if len(body) + len(part) > expected.size:
                        return Response(status_code=413)
                    body.extend(part)
        except TimeoutError:
            return Response(status_code=408)
        status = await asyncio.to_thread(storage.accept, token, bytes(body))
        return Response(status_code=status, headers={"Cache-Control": "no-store"})

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cert", required=True, type=Path)
    parser.add_argument("--key", required=True, type=Path)
    args = parser.parse_args()
    store = configured_storage()
    if store is None:
        parser.error("set RISE_LOCAL_PROOF_DIR")
    uvicorn.run(
        upload_app(store),
        host="127.0.0.1",
        port=PORT,
        ssl_certfile=str(args.cert),
        ssl_keyfile=str(args.key),
        proxy_headers=False,
        access_log=False,
        limit_concurrency=8,
        ws="none",
    )
