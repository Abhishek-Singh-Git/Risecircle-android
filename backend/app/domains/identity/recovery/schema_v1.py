"""Frozen table definitions for s12_001 password reset grants."""

import sqlalchemy as sa


def tables(metadata: sa.MetaData) -> tuple[sa.Table]:
    reset_grants = sa.Table(
        "reset_grants",
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "principal_id",
            sa.Uuid,
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("grant_digest", sa.LargeBinary, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("grant_digest", name="uq_reset_grants_digest"),
        sa.CheckConstraint("octet_length(grant_digest) = 32", name="grant_digest"),
        sa.CheckConstraint(
            "expires_at > created_at AND expires_at <= created_at + interval '5 minutes'",
            name="expiry_window",
        ),
        sa.Index("ix_reset_grants_principal", "principal_id"),
        sa.Index("ix_reset_grants_expiry", "expires_at"),
        schema="identity",
    )
    return (reset_grants,)
