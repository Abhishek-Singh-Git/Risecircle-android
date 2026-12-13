"""Frozen S11 sessions tables. Future revisions must add new files."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


def tables(metadata: sa.MetaData) -> tuple[sa.Table, sa.Table, sa.Table]:
    sessions = sa.Table(
        "sessions",
        metadata,
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("device_id", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.String(32), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("family_id", name="uq_sessions_family_id"),
        sa.CheckConstraint("expires_at > created_at", name="ck_sessions_expires_gt_created"),
        sa.CheckConstraint(
            "(revoked_at IS NULL AND revoked_reason IS NULL) OR "
            "(revoked_at IS NOT NULL AND revoked_reason IS NOT NULL)",
            name="ck_sessions_revoked_pair",
        ),
        sa.CheckConstraint(
            "revoked_reason IS NULL OR revoked_reason IN "
            "('logout', 'logout_all', 'reuse_detected', 'account_terminated', "
            "'expired', 'password_reset')",
            name="ck_sessions_revoked_reason",
        ),
        sa.Index("ix_sessions_principal_active", "principal_id", "revoked_at", "expires_at"),
        sa.Index("ix_sessions_expires", "expires_at"),
        schema="sessions",
    )

    refresh_tokens = sa.Table(
        "refresh_tokens",
        metadata,
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sessions.sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_digest", sa.LargeBinary(), nullable=False),
        sa.Column("generation", sa.BigInteger(), nullable=False),
        sa.Column(
            "replaced_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sessions.refresh_tokens.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("token_digest", name="uq_refresh_tokens_token_digest"),
        sa.UniqueConstraint("family_id", "generation", name="uq_refresh_tokens_family_gen"),
        sa.CheckConstraint("octet_length(token_digest) = 32", name="ck_refresh_digest_len"),
        sa.CheckConstraint("generation >= 1", name="ck_refresh_generation_pos"),
        sa.CheckConstraint("expires_at > created_at", name="ck_refresh_expires_gt_created"),
        sa.Index(
            "ix_refresh_tokens_live_successor",
            "family_id",
            unique=True,
            postgresql_where=sa.text("used_at IS NULL AND revoked_at IS NULL"),
        ),
        sa.Index("ix_refresh_tokens_session", "session_id"),
        schema="sessions",
    )

    login_failures = sa.Table(
        "login_failures",
        metadata,
        sa.Column(
            "principal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("attempts", sa.SmallInteger(), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("attempts BETWEEN 0 AND 5", name="ck_login_failures_attempts"),
        schema="sessions",
    )

    return sessions, refresh_tokens, login_failures
