"""Disposable local proof store shared by the API, loopback PUT server and worker."""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from app.adapters.storage.s3 import ObjectMeta, SignedUpload
from app.core.config import ConfigurationError, Environment, load_settings

PORT = 9443


def configured_storage() -> LocalStorage | None:
    directory = os.environ.get("RISE_LOCAL_PROOF_DIR")
    if directory is None:
        return None
    return LocalStorage(Path(directory), port=PORT)


def digest(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


class LocalStorage:
    def __init__(self, directory: Path, *, port: int = PORT) -> None:
        mode = load_settings().environment
        if mode not in {Environment.LOCAL, Environment.TEST}:
            raise ConfigurationError("local proof storage disabled")
        if not directory.is_absolute() or not directory.is_dir():
            raise ConfigurationError("RISE_LOCAL_PROOF_DIR requires a private absolute directory")
        self.path = directory / "proof.sqlite3"
        self.authority = f"127.0.0.1:{port}"
        with self.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS objects (
                key TEXT PRIMARY KEY, token TEXT UNIQUE, expires REAL,
                mime TEXT NOT NULL, size INTEGER NOT NULL, checksum TEXT NOT NULL, body BLOB)""")

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            yield db

    def sign_conditional_put(
        self,
        *,
        key: str,
        content_type: str,
        content_length: int,
        sha256_b64: str,
        expires_seconds: int = 900,
    ) -> SignedUpload:
        if not key.startswith("quarantine/") or not 0 < content_length <= 26_214_400:
            raise ValueError("invalid quarantine grant")
        token = secrets.token_urlsafe(32)
        with self.connection() as db:
            db.execute(
                "INSERT INTO objects VALUES (?, ?, ?, ?, ?, ?, NULL)",
                (
                    key,
                    digest(token.encode()),
                    time.time() + expires_seconds,
                    content_type,
                    content_length,
                    sha256_b64,
                ),
            )
        return SignedUpload(
            url=f"https://{self.authority}/put/{token}",
            required_headers={
                "Content-Type": content_type,
                "Content-Length": str(content_length),
                "x-amz-checksum-sha256": sha256_b64,
                "If-None-Match": "*",
            },
        )

    def grant(self, token: str) -> ObjectMeta | None:
        with self.connection() as db:
            row = db.execute(
                "SELECT size,checksum,mime FROM objects WHERE token=? AND expires>?",
                (digest(token.encode()), time.time()),
            ).fetchone()
            return ObjectMeta(*row) if row else None

    def accept(self, token: str, body: bytes) -> int:
        checksum = digest(body)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT size,checksum,body IS NOT NULL FROM objects WHERE token=? AND expires>?",
                (digest(token.encode()), time.time()),
            ).fetchone()
            if row is None:
                return 403
            if row[2]:
                return 412
            if len(body) != row[0] or checksum != row[1]:
                return 400
            db.execute("UPDATE objects SET body=? WHERE token=?", (body, digest(token.encode())))
            return 200

    def head_object(self, *, key: str) -> ObjectMeta | None:
        with self.connection() as db:
            row = db.execute(
                "SELECT size,checksum,mime FROM objects WHERE key=? AND body IS NOT NULL", (key,)
            ).fetchone()
            return ObjectMeta(*row) if row else None

    def delete_object(self, *, key: str) -> None:
        with self.connection() as db:
            db.execute("DELETE FROM objects WHERE key=?", (key,))

    def get_quarantine_bytes(self, *, key: str) -> bytes | None:
        with self.connection() as db:
            row = db.execute("SELECT body FROM objects WHERE key=?", (key,)).fetchone()
            return bytes(row[0]) if row and row[0] is not None else None

    def put_sanitized_bytes(self, *, key: str, data: bytes, content_type: str) -> None:
        if not key.startswith("sanitized/"):
            raise ValueError("invalid asset key")
        with self.connection() as db:
            db.execute(
                "INSERT INTO objects VALUES (?, NULL, NULL, ?, ?, ?, ?)",
                (key, content_type, len(data), digest(data), data),
            )
