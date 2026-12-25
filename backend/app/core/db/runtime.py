"""Runtime clients cannot choose a migration principal."""

import asyncio
import os
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Literal

from sqlalchemy import URL, MetaData, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from app.core.config import ConfigurationError, Environment, load_settings

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "pk": "pk_%(table_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    }
)


def database_url(role: Literal["api", "worker", "restricted_admin", "migrator"]) -> URL:
    mode = load_settings().environment
    local = mode in (Environment.LOCAL, Environment.TEST)
    host = os.getenv("DB_HOST", "127.0.0.1")
    port = os.getenv("DB_PORT", "55432")
    db_name = (os.getenv("DB_NAME") or f"rise_{mode.value}").strip()
    sslmode_default = "disable" if local else "verify-full"
    sslmode = (os.getenv("DB_SSLMODE") or sslmode_default).strip().lower()
    secret = os.getenv("DB_" + role.upper() + "_PASSWORD")
    if local:
        valid = host == "127.0.0.1"
        ssl_valid = sslmode in {"disable", "prefer", "require", "verify-ca", "verify-full"}
    elif mode is Environment.STAGE:
        valid = (
            role != "migrator"
            and bool(re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host))
            and host != "127.0.0.1"
        )
        ssl_valid = sslmode in {"verify-full", "require"}
    else:
        valid = (
            role != "migrator"
            and bool(re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host))
            and host != "127.0.0.1"
        )
        ssl_valid = sslmode == "verify-full"
    if (
        not valid
        or not ssl_valid
        or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", db_name)
        or not secret
        or not re.fullmatch("[0-9]{1,5}", port)
        or not 1 <= int(port) <= 65535
    ):
        raise ConfigurationError("Invalid database settings")
    return URL.create(
        "postgresql+psycopg",
        username=role,
        password=secret,
        host=host,
        port=int(port),
        database=db_name,
        query={"sslmode": sslmode, "connect_timeout": "3"},
    )


def retry_delay(attempt: int) -> float:
    """Full jitter in seconds for a zero-based retry, capped at 100 ms."""
    if attempt < 0:
        raise ValueError("negative retry index")
    ceiling_ms = 50 if attempt == 0 else 100
    return secrets.randbelow(ceiling_ms + 1) / 1000


class Database:
    def __init__(self, role: Literal["api", "worker", "restricted_admin"] = "api") -> None:
        if role not in ("api", "worker", "restricted_admin"):
            raise ConfigurationError("Invalid runtime role")
        self.engine = create_async_engine(
            database_url(role),
            pool_size=5,
            max_overflow=0,
            pool_timeout=3,
            pool_pre_ping=True,
            isolation_level="READ COMMITTED",
            hide_parameters=True,
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False, autobegin=False)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        async with self.sessions.begin() as session:
            yield session

    async def run[T](
        self, command: Callable[[AsyncSession], Awaitable[T]], *, idempotent: bool = False
    ) -> T:
        for attempt in range(3):
            try:
                async with self.transaction() as session:
                    return await command(session)
            except DBAPIError as exc:
                if (
                    not idempotent
                    or attempt == 2
                    or getattr(exc.orig, "sqlstate", None) not in {"40001", "40P01"}
                ):
                    raise
                await asyncio.sleep(retry_delay(attempt))
        raise RuntimeError("retry exhausted")

    async def ready(self) -> bool:
        try:
            async with asyncio.timeout(1.5), self.transaction() as session:
                return (
                    await session.scalar(text("SELECT has_schema_privilege('infra','USAGE')"))
                    is True
                )
        except Exception:
            return False

    def metrics(self) -> dict[str, int]:
        pool = self.engine.pool
        if not isinstance(pool, AsyncAdaptedQueuePool):
            raise RuntimeError("unexpected pool")
        return {"capacity": pool.size(), "in_use": pool.checkedout(), "idle": pool.checkedin()}
