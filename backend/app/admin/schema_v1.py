"""Admin schema metadata for Alembic drift checks."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import BYTEA, UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    admin_principals = Table(
        "admin_principals",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("oidc_issuer", Text, nullable=False),
        Column("oidc_sub", Text, nullable=False),
        Column("email", Text, nullable=False),
        Column("display_name", Text, nullable=False),
        Column("active", Boolean, nullable=False, server_default=text("true")),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("oidc_issuer", "oidc_sub", name="uq_admin_principals_issuer_sub"),
        schema="admin",
    )

    role_bindings = Table(
        "role_bindings",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "admin_principal_id",
            UUID(as_uuid=True),
            ForeignKey("admin.admin_principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("role", Text, nullable=False),
        Column("active", Boolean, nullable=False, server_default=text("true")),
        Column("granted_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("revoked_at", DateTime(timezone=True), nullable=True),
        CheckConstraint(
            "role IN ('moderator', 'appeals_reviewer', 'safety_lead')",
            name="role_valid",
        ),
        UniqueConstraint("admin_principal_id", "role", name="uq_role_bindings_principal_role"),
        schema="admin",
    )

    admin_sessions = Table(
        "admin_sessions",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "admin_principal_id",
            UUID(as_uuid=True),
            ForeignKey("admin.admin_principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("session_token_digest", BYTEA, nullable=False),
        Column("csrf_token", Text, nullable=False),
        Column("amr_mfa", Boolean, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("last_seen_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("idle_expires_at", DateTime(timezone=True), nullable=False),
        Column("absolute_expires_at", DateTime(timezone=True), nullable=False),
        Column("revoked_at", DateTime(timezone=True), nullable=True),
        CheckConstraint("octet_length(session_token_digest) = 32", name="session_digest_len"),
        CheckConstraint("amr_mfa = true", name="mfa_required"),
        UniqueConstraint("session_token_digest", name="uq_admin_sessions_digest"),
        Index("ix_admin_sessions_principal", "admin_principal_id"),
        Index("ix_admin_sessions_idle", "idle_expires_at"),
        schema="admin",
    )

    oidc_auth_states = Table(
        "oidc_auth_states",
        metadata,
        Column("state_digest", BYTEA, primary_key=True),
        Column("nonce", Text, nullable=False),
        Column("code_verifier", Text, nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("consumed_at", DateTime(timezone=True), nullable=True),
        CheckConstraint("octet_length(state_digest) = 32", name="state_digest_len"),
        schema="admin",
    )

    case_assignments = Table(
        "case_assignments",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("case_ref", UUID(as_uuid=True), nullable=False),
        Column("case_kind", Text, nullable=False),
        Column(
            "assigned_admin_id",
            UUID(as_uuid=True),
            ForeignKey("admin.admin_principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("status", Text, nullable=False, server_default=text("'open'")),
        Column("assigned_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("case_kind IN ('shell', 'safety', 'dispute')", name="case_kind_valid"),
        CheckConstraint("status IN ('open', 'closed')", name="case_status_valid"),
        UniqueConstraint("case_ref", "assigned_admin_id", name="uq_case_assignments_ref_admin"),
        Index("ix_case_assignments_admin", "assigned_admin_id", "assigned_at"),
        schema="admin",
    )

    case_access_audits = Table(
        "case_access_audits",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "admin_principal_id",
            UUID(as_uuid=True),
            ForeignKey("admin.admin_principals.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        Column(
            "session_id",
            UUID(as_uuid=True),
            ForeignKey("admin.admin_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        Column("action", Text, nullable=False),
        Column("case_ref", UUID(as_uuid=True), nullable=True),
        Column("outcome", Text, nullable=False),
        Column("reason", Text, nullable=False),
        Column("occurred_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("outcome IN ('allowed', 'denied')", name="audit_outcome_valid"),
        Index("ix_case_access_audits_admin", "admin_principal_id", "occurred_at"),
        schema="admin",
    )

    return (
        admin_principals,
        role_bindings,
        admin_sessions,
        oidc_auth_states,
        case_assignments,
        case_access_audits,
    )
