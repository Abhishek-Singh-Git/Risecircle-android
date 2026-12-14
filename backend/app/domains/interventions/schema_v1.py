"""Interventions schema metadata for S38 rules, episodes, and stage_effects."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID


def tables(metadata: MetaData) -> tuple[Table, ...]:
    intervention_rules = Table(
        "intervention_rules",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "doer_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("app_package", Text, nullable=False),
        Column("daily_budget_minutes", Integer, nullable=False),
        Column("enabled", Boolean, nullable=False, server_default=text("true")),
        Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("doer_id", "app_package", name="uq_intervention_rules_doer_app"),
        CheckConstraint(
            "daily_budget_minutes BETWEEN 5 AND 480",
            name="ck_intervention_rules_budget_range",
        ),
        schema="interventions",
    )

    episodes = Table(
        "episodes",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "doer_id",
            UUID(as_uuid=True),
            ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("app_package", Text, nullable=False),
        Column("local_date", Date, nullable=False),
        Column("last_revision", BigInteger, nullable=False, server_default="0"),
        Column("highest_stage", Integer, nullable=False, server_default="0"),
        Column("dismissed_at", DateTime(timezone=True), nullable=True),
        Column("last_effect_at", DateTime(timezone=True), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("doer_id", "app_package", "local_date", name="uq_episodes_doer_app_day"),
        CheckConstraint("highest_stage BETWEEN 0 AND 4", name="ck_episodes_stage_range"),
        schema="interventions",
    )

    stage_effects = Table(
        "stage_effects",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column(
            "episode_id",
            UUID(as_uuid=True),
            ForeignKey("interventions.episodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        Column("stage", Integer, nullable=False),
        Column("effect_kind", Text, nullable=False),
        Column("status", Text, nullable=False),
        Column("observation_revision", BigInteger, nullable=False),
        Column("effect_id", UUID(as_uuid=True), nullable=False, unique=True),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        UniqueConstraint("episode_id", "stage", name="uq_stage_effects_episode_stage"),
        CheckConstraint("stage BETWEEN 1 AND 4", name="ck_stage_effects_stage_range"),
        CheckConstraint(
            "effect_kind IN ('reminder', 'help_request', 'partner_alert', 'timeout_intent')",
            name="ck_stage_effects_kind",
        ),
        CheckConstraint(
            "status IN ('emitted', 'skipped_no_grant', 'skipped_quiet', 'pending_intent')",
            name="ck_stage_effects_status",
        ),
        schema="interventions",
    )

    return intervention_rules, episodes, stage_effects
