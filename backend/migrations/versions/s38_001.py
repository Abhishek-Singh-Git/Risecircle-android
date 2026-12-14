"""S38 intervention_rules, episodes, and stage_effects with FORCE RLS."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "s38_001"
down_revision = "s37_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS interventions")

    op.create_table(
        "intervention_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "doer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("app_package", sa.Text(), nullable=False),
        sa.Column("daily_budget_minutes", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("doer_id", "app_package", name="uq_intervention_rules_doer_app"),
        sa.CheckConstraint("daily_budget_minutes BETWEEN 5 AND 480", name="ck_intervention_rules_budget_range"),
        schema="interventions",
    )

    op.create_table(
        "episodes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "doer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("app_package", sa.Text(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("last_revision", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("highest_stage", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_effect_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("doer_id", "app_package", "local_date", name="uq_episodes_doer_app_day"),
        sa.CheckConstraint("highest_stage BETWEEN 0 AND 4", name="ck_episodes_stage_range"),
        schema="interventions",
    )

    op.create_table(
        "stage_effects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "episode_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("interventions.episodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stage", sa.Integer(), nullable=False),
        sa.Column("effect_kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("observation_revision", sa.BigInteger(), nullable=False),
        sa.Column("effect_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("episode_id", "stage", name="uq_stage_effects_episode_stage"),
        sa.CheckConstraint("stage BETWEEN 1 AND 4", name="ck_stage_effects_stage_range"),
        sa.CheckConstraint(
            "effect_kind IN ('reminder', 'help_request', 'partner_alert', 'timeout_intent')",
            name="ck_stage_effects_kind",
        ),
        sa.CheckConstraint(
            "status IN ('emitted', 'skipped_no_grant', 'skipped_quiet', 'pending_intent')",
            name="ck_stage_effects_status",
        ),
        schema="interventions",
    )

    op.execute("GRANT USAGE ON SCHEMA interventions TO api, worker")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "interventions.intervention_rules, interventions.episodes, interventions.stage_effects "
        "TO api, worker"
    )

    for tbl in ("intervention_rules", "episodes", "stage_effects"):
        op.execute(f"ALTER TABLE interventions.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE interventions.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY interventions_{tbl}_worker ON interventions.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )

    for tbl in ("intervention_rules", "episodes"):
        op.execute(
            f"CREATE POLICY interventions_{tbl}_doer ON interventions.{tbl} FOR ALL "
            "USING (doer_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
            "WITH CHECK (doer_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
        )

    op.execute(
        "CREATE POLICY interventions_stage_effects_doer ON interventions.stage_effects FOR ALL "
        "USING (EXISTS ("
        "  SELECT 1 FROM interventions.episodes e "
        "  WHERE e.id = episode_id "
        "  AND e.doer_id = NULLIF(current_setting('rise.actor', true), '')::uuid"
        ")) "
        "WITH CHECK (EXISTS ("
        "  SELECT 1 FROM interventions.episodes e "
        "  WHERE e.id = episode_id "
        "  AND e.doer_id = NULLIF(current_setting('rise.actor', true), '')::uuid"
        "))"
    )


def downgrade() -> None:
    for tbl in ("stage_effects", "episodes", "intervention_rules"):
        op.drop_table(tbl, schema="interventions")
    op.execute("DROP SCHEMA IF EXISTS interventions CASCADE")
