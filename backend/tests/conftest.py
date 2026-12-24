"""Opt-in loopback provider for proof transport checks."""

import importlib
import socket
import ssl
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture
def proof_tls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ssl.SSLContext]:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    import uvicorn

    from app.adapters.storage.local import LocalStorage
    from app.local_upload import upload_app

    tls = importlib.import_module("quality.e2e.foundation.tls")

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("RISE_LOCAL_PROOF_DIR", str(tmp_path))
    cert = tls.generate_loopback_tls(tmp_path)
    context = ssl.create_default_context(cafile=str(cert.cert_path))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        monkeypatch.setattr("app.adapters.storage.local.PORT", port)
        server = uvicorn.Server(
            uvicorn.Config(
                upload_app(LocalStorage(tmp_path, port=port)),
                ssl_certfile=str(cert.cert_path),
                ssl_keyfile=str(cert.key_path),
                proxy_headers=False,
                access_log=False,
                log_config=None,
                ws="none",
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(500):
                if server.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError("loopback server failed")
                time.sleep(0.01)
            else:
                raise RuntimeError("loopback startup timeout")
            yield context
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive()
