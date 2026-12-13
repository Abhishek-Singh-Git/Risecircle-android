"""Frozen table definitions for s05_001. Future revisions must not edit this snapshot."""

import sqlalchemy as sa


def tables(metadata: sa.MetaData) -> tuple[sa.Table, sa.Table]:
    def common() -> list[sa.schema.SchemaItem]:
        return [
            sa.Column("actor_id", sa.Uuid, nullable=False),
            sa.Column("operation", sa.String(64), nullable=False),
            sa.Column("scope", sa.Uuid, nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("transaction_timestamp()"),
            ),
            sa.CheckConstraint("operation ~ '^[a-z][a-z0-9_.]{0,63}$'", name="operation"),
        ]

    events = sa.Table(
        "audit_events",
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        *common(),
        sa.Column("resource_id", sa.Uuid),
        sa.Column("outcome", sa.String(12), nullable=False),
        sa.CheckConstraint("outcome IN ('applied','replayed','denied','conflict')", name="outcome"),
        sa.UniqueConstraint("id", "actor_id", "operation", "scope", "resource_id"),
        sa.Index("ix_audit_scope", "actor_id", "operation", "scope", "created_at"),
        sa.Index("ix_audit_retention", "created_at"),
        schema="infra",
    )
    keys = sa.Table(
        "mutation_keys",
        metadata,
        *common(),
        sa.Column("key", sa.Uuid, nullable=False),
        sa.Column("digest", sa.LargeBinary, nullable=False),
        sa.Column("resource_id", sa.Uuid, nullable=False),
        sa.Column("event_id", sa.Uuid, nullable=False),
        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp() + interval '72 hours'"),
        ),
        sa.PrimaryKeyConstraint("actor_id", "operation", "scope", "key"),
        sa.CheckConstraint("octet_length(digest)=32", name="digest"),
        sa.CheckConstraint("expires_at >= created_at + interval '72 hours'", name="expiry"),
        sa.ForeignKeyConstraint(
            ["event_id", "actor_id", "operation", "scope", "resource_id"],
            [
                "infra.audit_events." + c
                for c in ("id", "actor_id", "operation", "scope", "resource_id")
            ],
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.Index("ix_mutation_expiry", "expires_at"),
        sa.Index("ix_mutation_event", "event_id"),
        schema="infra",
    )
    return events, keys
