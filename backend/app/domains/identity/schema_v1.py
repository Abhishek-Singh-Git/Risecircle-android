"""Frozen table definitions for s10_001."""

import sqlalchemy as sa


def tables(metadata: sa.MetaData) -> tuple[sa.Table, sa.Table, sa.Table, sa.Table]:
    principals = sa.Table(
        "principals",
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False, server_default=sa.text("'user'")),
        sa.Column("state", sa.String(16), nullable=False, server_default=sa.text("'pending'")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp()"),
        ),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('user')", name="kind"),
        sa.CheckConstraint("state IN ('pending','active','deleting','tombstone')", name="state"),
        sa.CheckConstraint(
            "(state='pending' AND activated_at IS NULL AND expires_at IS NOT NULL) "
            "OR (state='active' AND activated_at IS NOT NULL AND expires_at IS NULL) "
            "OR (state IN ('deleting','tombstone'))",
            name="lifecycle",
        ),
        sa.Index(
            "ix_principals_pending_expiry",
            "expires_at",
            postgresql_where=sa.text("state='pending'"),
        ),
        schema="identity",
    )

    users = sa.Table(
        "users",
        metadata,
        sa.Column(
            "principal_id",
            sa.Uuid,
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("email_normalized", sa.String(254), nullable=False),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("display_name", sa.String(50), nullable=False),
        sa.Column("zone", sa.String(64), nullable=False),
        sa.Column("adult_confirmed", sa.Boolean, nullable=False),
        sa.Column("version", sa.BigInteger, nullable=False, server_default=sa.text("1")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp()"),
        ),
        sa.UniqueConstraint("email_normalized", name="uq_users_email_normalized"),
        sa.CheckConstraint(
            "char_length(btrim(display_name)) BETWEEN 1 AND 50", name="display_name"
        ),
        sa.CheckConstraint("adult_confirmed IS TRUE", name="adult_confirmed"),
        sa.CheckConstraint("version >= 1", name="version"),
        schema="identity",
    )

    terms_acceptances = sa.Table(
        "terms_acceptances",
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "principal_id",
            sa.Uuid,
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("terms_version", sa.String(32), nullable=False),
        sa.Column(
            "accepted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp()"),
        ),
        sa.UniqueConstraint("principal_id", "terms_version", name="uq_terms_principal_version"),
        sa.CheckConstraint("terms_version ~ '^[a-zA-Z0-9._-]{1,32}$'", name="terms_version"),
        schema="identity",
    )

    otp_challenges = sa.Table(
        "otp_challenges",
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "principal_id",
            sa.Uuid,
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("generation", sa.BigInteger, nullable=False),
        sa.Column("code_digest", sa.LargeBinary, nullable=True),
        sa.Column("attempts", sa.SmallInteger, nullable=False, server_default=sa.text("0")),
        sa.Column("max_attempts", sa.SmallInteger, nullable=False, server_default=sa.text("5")),
        sa.Column("resend_available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("transaction_timestamp()"),
        ),
        sa.UniqueConstraint("principal_id", "purpose", name="uq_otp_principal_purpose"),
        sa.CheckConstraint("purpose IN ('register_verify')", name="purpose"),
        sa.CheckConstraint("generation >= 1", name="generation"),
        sa.CheckConstraint(
            "code_digest IS NULL OR octet_length(code_digest)=32", name="code_digest"
        ),
        sa.CheckConstraint("attempts BETWEEN 0 AND 5 AND max_attempts = 5", name="attempts"),
        sa.Index("ix_otp_challenges_expiry", "expires_at"),
        schema="identity",
    )

    return principals, users, terms_acceptances, otp_challenges
