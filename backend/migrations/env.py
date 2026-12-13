"""Local and disposable migrations only. All DDL shares the transaction lock."""

from alembic import context
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.core.db.runtime import database_url, metadata
from app.core.outbox.schema_v1 import tables as queue_tables
from app.core.security.schema_v1 import tables

if "infra.audit_events" not in metadata.tables:
    tables(metadata)
if "infra.jobs" not in metadata.tables:
    queue_tables(metadata)
engine = create_engine(database_url("migrator"), poolclass=NullPool, hide_parameters=True)
with engine.begin() as conn:
    if conn.dialect.server_version_info is None or conn.dialect.server_version_info[0] != 17:
        raise RuntimeError("PostgreSQL 17 required")
    if not conn.scalar(text("SELECT pg_try_advisory_xact_lock(740004)")):
        raise RuntimeError("migration busy")
    conn.execute(text("SET LOCAL ROLE rise_owner"))
    conn.execute(text("SET LOCAL lock_timeout='3s'"))
    conn.execute(text("SET LOCAL statement_timeout='30s'"))
    context.configure(
        connection=conn,
        target_metadata=metadata,
        include_schemas=True,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()
