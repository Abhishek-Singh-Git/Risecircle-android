"""S36 isolated usage_sources, usage_days, app_usage, and activity_signals with FORCE RLS."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "s36_001"
down_revision = "s34_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS usage")

    op.create_table(
        "usage_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("device_generation", sa.Text(), nullable=False),
        sa.Column("is_designated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("enrolled_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rebind_after_local_date", sa.Date(), nullable=True),
        sa.Column("is_test_only", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("purge_after", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "device_generation", name="uq_usage_sources_owner_gen"),
        schema="usage",
    )

    op.create_table(
        "usage_days",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("usage.usage_sources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("device_generation", sa.Text(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("observed_seconds", sa.Integer(), nullable=True),
        sa.Column("coverage", sa.Text(), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_closed_day", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_self_reported", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("has_anomaly", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_test_only", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("purge_after", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "device_generation", "local_date", name="uq_usage_days_owner_gen_day"),
        sa.CheckConstraint("revision >= 1", name="ck_usage_days_revision_pos"),
        sa.CheckConstraint("observed_seconds IS NULL OR observed_seconds >= 0", name="ck_usage_days_obs_nonneg"),
        sa.CheckConstraint(
            "coverage IN ('COMPLETE', 'PARTIAL', 'UNKNOWN', 'DENIED')",
            name="ck_usage_days_coverage",
        ),
        schema="usage",
    )
    op.create_index("ix_usage_days_owner_date", "usage_days", ["owner_id", "local_date"], schema="usage")

    op.create_table(
        "app_usage",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "usage_day_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("usage.usage_days.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("app_package", sa.Text(), nullable=False),
        sa.Column("observed_seconds", sa.Integer(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("purge_after", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("usage_day_id", "app_package", name="uq_app_usage_day_pkg"),
        sa.CheckConstraint("observed_seconds >= 0", name="ck_app_usage_obs_nonneg"),
        schema="usage",
    )

    op.create_table(
        "activity_signals",
        sa.Column(
            "usage_day_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("usage.usage_days.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("last_foreground_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_keyguard_hidden_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_screen_interactive_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("purge_after", sa.DateTime(timezone=True), nullable=False),
        schema="usage",
    )

    op.execute("GRANT USAGE ON SCHEMA usage TO api, worker")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "usage.usage_sources, usage.usage_days, usage.app_usage, usage.activity_signals "
        "TO api, worker"
    )

    for tbl in ("usage_sources", "usage_days", "app_usage", "activity_signals"):
        op.execute(f"ALTER TABLE usage.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE usage.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY usage_{tbl}_worker ON usage.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )

    op.execute(
        "CREATE POLICY usage_sources_owner ON usage.usage_sources FOR ALL "
        "USING (owner_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (owner_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )

    op.execute(
        """
        CREATE FUNCTION usage.is_active_helper(p_doer uuid, p_helper uuid)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT EXISTS (
                SELECT 1 FROM consent.contracts c
                WHERE c.doer_id = p_doer
                  AND c.helper_id = p_helper
                  AND c.state = 'active'
            );
        $$;

        CREATE FUNCTION usage.contract_pair(p_contract uuid)
        RETURNS TABLE(circle_id uuid, doer_id uuid, helper_id uuid, state text)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT c.circle_id, c.doer_id, c.helper_id, c.state
            FROM consent.contracts c
            WHERE c.id = p_contract;
        $$;

        CREATE FUNCTION usage.is_hidden_app(p_owner uuid, p_pkg text)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT EXISTS (
                SELECT 1 FROM consent.hidden_apps h
                WHERE h.owner_id = p_owner AND h.package_name = p_pkg
            );
        $$;

        REVOKE ALL ON FUNCTION usage.is_active_helper(uuid, uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION usage.contract_pair(uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION usage.is_hidden_app(uuid, text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION usage.is_active_helper(uuid, uuid) TO api, worker;
        GRANT EXECUTE ON FUNCTION usage.contract_pair(uuid) TO api, worker;
        GRANT EXECUTE ON FUNCTION usage.is_hidden_app(uuid, text) TO api, worker;
        """
    )

    for tbl in ("usage_days", "activity_signals"):
        op.execute(
            f"CREATE POLICY usage_{tbl}_owner_write ON usage.{tbl} FOR ALL "
            "USING (owner_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
            "WITH CHECK (owner_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
        )
        op.execute(
            f"CREATE POLICY usage_{tbl}_helper_read ON usage.{tbl} FOR SELECT "
            "USING (usage.is_active_helper("
            "owner_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
        )

    op.execute(
        "CREATE POLICY usage_app_usage_owner_write ON usage.app_usage FOR ALL "
        "USING (owner_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (owner_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY usage_app_usage_helper_read ON usage.app_usage FOR SELECT "
        "USING (usage.is_active_helper("
        "owner_id, NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "AND NOT usage.is_hidden_app(owner_id, app_package))"
    )


def downgrade() -> None:
    for tbl in ("activity_signals", "app_usage", "usage_days", "usage_sources"):
        op.drop_table(tbl, schema="usage")
    op.execute("DROP SCHEMA IF EXISTS usage CASCADE")
