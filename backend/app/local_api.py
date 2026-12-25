"""Local TLS API with a Windows psycopg-compatible event loop."""

import asyncio
import sys

import uvicorn

from app.core.config import Environment, load_settings
from app.main import create_app

if __name__ == "__main__":
    if load_settings().environment is not Environment.TEST:
        raise RuntimeError("Disposable sessions only")
    config = uvicorn.Config(
        create_app(),
        host="127.0.0.1",
        port=8443,
        ssl_certfile=sys.argv[1],
        ssl_keyfile=sys.argv[2],
        proxy_headers=False,
        access_log=False,
        ws="wsproto",
    )
    with asyncio.Runner(
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None
    ) as runner:
        runner.run(uvicorn.Server(config).serve())
