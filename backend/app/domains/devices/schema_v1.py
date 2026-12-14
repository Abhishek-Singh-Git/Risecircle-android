"""Devices schema metadata for S23 push bindings and delivery attempts."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    device_bindings = Table(
        "device_bindings",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "principal_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "session_id",
            UUID(as_uuid=True),
            ForeignKey("sessions.sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("installation_id", Text, nullable=False),
        Column("platform", Text, nullable=False),
        Column("token_fingerprint", LargeBinary, nullable=False),
        Column("encrypted_token", LargeBinary, nullable=False),
        Column("binding_generation", BigInteger, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("invalidated_at", DateTime(timezone=True), nullable=True),
        UniqueConstraint("installation_id", name="uq_device_bindings_installation"),
        UniqueConstraint("token_fingerprint", name="uq_device_bindings_token_fp"),
        CheckConstraint(
            "char_length(installation_id) BETWEEN 8 AND 128",
            name="ck_device_bindings_installation_len",
        ),
        CheckConstraint("platform IN ('android')", name="ck_device_bindings_platform"),
        CheckConstraint("octet_length(token_fingerprint) = 32", name="ck_device_bindings_fp_len"),
        CheckConstraint("binding_generation >= 1", name="ck_device_bindings_gen_pos"),
        Index("ix_device_bindings_principal_active", "principal_id", "invalidated_at"),
        Index("ix_device_bindings_session", "session_id"),
        schema="devices",
    )

    delivery_attempts = Table(
        "delivery_attempts",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("event_id", UUID(as_uuid=True), nullable=False),
        Column("installation_id", Text, nullable=False),
        Column(
            "principal_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("category", Text, nullable=False),
        Column("status", Text, nullable=False),
        Column("attempt_count", Integer, nullable=False),
        Column("last_error", Text, nullable=True),
        Column("next_attempt_at", DateTime(timezone=True), nullable=True),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint(
            "event_id",
            "installation_id",
            name="uq_delivery_attempts_event_installation",
        ),
        CheckConstraint(
            "category IN ('membership', 'support', 'challenges', 'chat', 'rituals')",
            name="ck_delivery_attempts_category",
        ),
        CheckConstraint(
            "status IN ('pending', 'sent', 'suppressed', 'failed_transient', 'failed_permanent')",
            name="ck_delivery_attempts_status",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_delivery_attempts_count_nonneg"),
        Index("ix_delivery_attempts_event_status", "event_id", "status"),
        schema="devices",
    )

    return (device_bindings, delivery_attempts)
