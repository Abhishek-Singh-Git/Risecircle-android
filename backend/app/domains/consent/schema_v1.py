"""Consent schema metadata for S32 contracts, versions, scopes, hidden_apps, and events."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    contracts = Table(
        "contracts",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "circle_id",
            UUID(as_uuid=True),
            ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "doer_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column(
            "helper_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("current_version", BigInteger, nullable=False, server_default=text("1")),
        Column("state", Text, nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("doer_id <> helper_id", name="ck_contracts_no_self_grant"),
        CheckConstraint("current_version >= 1", name="ck_contracts_version_pos"),
        CheckConstraint(
            "state IN ('pending', 'active', 'declined', 'revoked', 'expired')",
            name="ck_contracts_state",
        ),
        Index(
            "ix_contracts_live_pair",
            "circle_id",
            "doer_id",
            "helper_id",
            unique=True,
            postgresql_where=text("state IN ('pending', 'active')"),
        ),
        schema="consent",
    )

    contract_versions = Table(
        "contract_versions",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "contract_id",
            UUID(as_uuid=True),
            ForeignKey("consent.contracts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("version", BigInteger, nullable=False),
        Column("conditions", JSONB, nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("state", Text, nullable=False),
        Column("decided_at", DateTime(timezone=True), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("contract_id", "version", name="uq_contract_versions_contract_ver"),
        CheckConstraint("version >= 1", name="ck_contract_versions_ver_pos"),
        CheckConstraint(
            "state IN ('pending', 'active', 'declined', 'revoked', 'superseded', 'expired')",
            name="ck_contract_versions_state",
        ),
        schema="consent",
    )

    contract_scopes = Table(
        "contract_scopes",
        metadata,
        Column("contract_id", UUID(as_uuid=True), primary_key=True),
        Column("version", BigInteger, primary_key=True),
        Column("scope", Text, primary_key=True),
        Column("enabled", Boolean, nullable=False, server_default=text("false")),
        ForeignKeyConstraint(
            ["contract_id", "version"],
            ["consent.contract_versions.contract_id", "consent.contract_versions.version"],
            ondelete="CASCADE",
            name="fk_contract_scopes_version",
        ),
        CheckConstraint(
            "scope IN ("
            "'total', 'named_app', 'last_used', 'unlock_indicator', 'active_indicator', "
            "'reminder', 'nudge', 'partner_alert', 'timeout')",
            name="ck_contract_scopes_name",
        ),
        schema="consent",
    )

    hidden_apps = Table(
        "hidden_apps",
        metadata,
        Column(
            "owner_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column("package_name", Text, primary_key=True),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("char_length(package_name) BETWEEN 3 AND 160", name="ck_hidden_apps_pkg"),
        schema="consent",
    )

    consent_events = Table(
        "consent_events",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "contract_id",
            UUID(as_uuid=True),
            ForeignKey("consent.contracts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("actor_id", UUID(as_uuid=True), nullable=False),
        Column("event_kind", Text, nullable=False),
        Column("version", BigInteger, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint(
            "event_kind IN ('offered', 'accepted', 'declined', 'revoked', 'replaced', 'expired')",
            name="ck_consent_events_kind",
        ),
        schema="consent",
    )

    return (contracts, contract_versions, contract_scopes, hidden_apps, consent_events)
