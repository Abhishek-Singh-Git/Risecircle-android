"""S39 timeout_leases with partial unique active(doer, app) and FORCE RLS."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "s39_001"
down_revision = "s38_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS timeouts")

    op.create_table(
        "timeout_leases",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("activation_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column(
            "circle_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("circles.circles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "contract_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("consent.contracts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "episode_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("interventions.episodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "doer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "helper_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("app_package", sa.Text(), nullable=False),
        sa.Column("contract_version", sa.BigInteger(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("device_obeyed", sa.Boolean(), nullable=True),
        sa.CheckConstraint("duration_seconds BETWEEN 60 AND 1800", name="ck_timeout_leases_dur"),
        sa.CheckConstraint("expires_at > started_at", name="ck_timeout_leases_window"),
        sa.CheckConstraint(
            "status IN ('active', 'expired', 'overridden', 'revoked')",
            name="ck_timeout_leases_status",
        ),
        schema="timeouts",
    )
    op.create_index(
        "ix_timeout_leases_active_doer_app",
        "timeout_leases",
        ["doer_id", "app_package"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        schema="timeouts",
    )

    op.execute(
        """
        CREATE FUNCTION timeouts.episode_eligible(p_episode uuid, p_doer uuid, p_app text)
        RETURNS boolean
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.actor', true), '');
            v_ok boolean;
        BEGIN
            PERFORM set_config('rise.actor', p_doer::text, true);
            SELECT EXISTS (
                SELECT 1 FROM interventions.episodes e
                WHERE e.id = p_episode
                  AND e.doer_id = p_doer
                  AND e.app_package = p_app
                  AND e.dismissed_at IS NULL
                  AND e.highest_stage >= 4
            ) INTO v_ok;
            PERFORM set_config('rise.actor', v_prev, true);
            RETURN v_ok;
        END;
        $$;
        REVOKE ALL ON FUNCTION timeouts.episode_eligible(uuid, uuid, text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION timeouts.episode_eligible(uuid, uuid, text) TO api, worker;

        CREATE FUNCTION timeouts.expire_stale_for_app(p_doer uuid, p_app text, p_now timestamptz)
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.actor', true), '');
        BEGIN
            PERFORM set_config('rise.actor', p_doer::text, true);
            UPDATE timeouts.timeout_leases
            SET status = 'expired', ended_at = COALESCE(ended_at, expires_at)
            WHERE doer_id = p_doer
              AND app_package = p_app
              AND status = 'active'
              AND expires_at <= p_now;
            PERFORM set_config('rise.actor', v_prev, true);
        END;
        $$;
        REVOKE ALL ON FUNCTION timeouts.expire_stale_for_app(uuid, text, timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION timeouts.expire_stale_for_app(uuid, text, timestamptz) TO api, worker;
        """
    )

    op.execute("GRANT USAGE ON SCHEMA timeouts TO api, worker")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON timeouts.timeout_leases TO api, worker"
    )

    op.execute("ALTER TABLE timeouts.timeout_leases ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE timeouts.timeout_leases FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY timeouts_leases_worker ON timeouts.timeout_leases "
        "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
        "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
    )
    op.execute(
        "CREATE POLICY timeouts_leases_party_read ON timeouts.timeout_leases FOR SELECT "
        "USING (doer_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR helper_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY timeouts_leases_helper_insert ON timeouts.timeout_leases FOR INSERT "
        "WITH CHECK (helper_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY timeouts_leases_doer_update ON timeouts.timeout_leases FOR UPDATE "
        "USING (doer_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (doer_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("timeout_leases", schema="timeouts")
    op.execute("DROP SCHEMA IF EXISTS timeouts CASCADE")
