"""S37 support_actions, daily_counters, and contract_counters with FORCE RLS."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "s37_001"
down_revision = "s36_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS support")

    op.create_table(
        "support_actions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("effect_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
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
            nullable=True,
        ),
        sa.Column(
            "sender_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "target_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("contract_version", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="sent"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('nudge', 'reminder', 'partner_alert')", name="ck_support_actions_kind"),
        sa.CheckConstraint("status IN ('sent', 'revoked', 'moderated')", name="ck_support_actions_status"),
        sa.CheckConstraint("char_length(message) BETWEEN 1 AND 160", name="ck_support_actions_msg_len"),
        sa.CheckConstraint("sender_id IS NULL OR sender_id <> target_id", name="ck_support_actions_no_self"),
        sa.CheckConstraint("kind <> 'nudge' OR sender_id IS NOT NULL", name="ck_support_actions_nudge_author"),
        schema="support",
    )
    op.create_index("ix_support_actions_target_date", "support_actions", ["target_id", "local_date"], schema="support")
    op.create_index("ix_support_actions_sender_date", "support_actions", ["sender_id", "local_date"], schema="support")

    op.create_table(
        "daily_counters",
        sa.Column(
            "party_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("identity.principals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kind", sa.Text(), primary_key=True),
        sa.Column("local_date", sa.Date(), primary_key=True),
        sa.Column("scope", sa.Text(), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cap", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("count >= 0", name="ck_daily_counters_count_nonneg"),
        sa.CheckConstraint("cap >= 0", name="ck_daily_counters_cap_nonneg"),
        sa.CheckConstraint("count <= cap", name="ck_daily_counters_within_cap"),
        schema="support",
    )

    op.create_table(
        "contract_counters",
        sa.Column(
            "contract_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("consent.contracts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kind", sa.Text(), primary_key=True),
        sa.Column("local_date", sa.Date(), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("count >= 0", name="ck_contract_counters_count_nonneg"),
        schema="support",
    )

    op.execute(
        """
        CREATE FUNCTION support.contract_info(p_contract uuid)
        RETURNS TABLE(
            circle_id uuid,
            doer_id uuid,
            helper_id uuid,
            current_version bigint,
            state text,
            expires_at timestamptz
        )
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT c.circle_id, c.doer_id, c.helper_id, c.current_version, c.state, c.expires_at
            FROM consent.contracts c
            WHERE c.id = p_contract;
        $$;

        CREATE FUNCTION support.can_view_action(
            p_actor uuid,
            p_sender uuid,
            p_target uuid,
            p_status text
        )
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT p_status = 'sent'
              AND (p_target = p_actor OR p_sender = p_actor)
              AND (
                  p_sender IS NULL OR NOT EXISTS (
                      SELECT 1 FROM safety.user_blocks b
                      WHERE (b.blocker_id = p_sender AND b.blocked_id = p_target)
                         OR (b.blocker_id = p_target AND b.blocked_id = p_sender)
                  )
              );
        $$;

        CREATE FUNCTION support.is_assigned_partner(p_circle uuid, p_doer uuid, p_helper uuid, p_date date)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT EXISTS (
                SELECT 1 FROM partners.partner_assignments a
                WHERE a.circle_id = p_circle
                  AND a.doer_id = p_doer
                  AND a.helper_id = p_helper
                  AND a.local_date = p_date
                  AND a.state = 'active'
            );
        $$;

        CREATE FUNCTION support.principal_zone(p_principal uuid, p_at timestamptz)
        RETURNS text
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT COALESCE(
                (
                    SELECT zp.zone
                    FROM profile.zone_periods zp
                    WHERE zp.principal_id = p_principal
                      AND zp.effective_from <= p_at
                    ORDER BY zp.effective_from DESC
                    LIMIT 1
                ),
                'UTC'
            );
        $$;

        REVOKE ALL ON FUNCTION support.contract_info(uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION support.can_view_action(uuid, uuid, uuid, text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION support.is_assigned_partner(uuid, uuid, uuid, date) FROM PUBLIC;
        REVOKE ALL ON FUNCTION support.principal_zone(uuid, timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION support.contract_info(uuid) TO api, worker;
        GRANT EXECUTE ON FUNCTION support.can_view_action(uuid, uuid, uuid, text) TO api, worker;
        GRANT EXECUTE ON FUNCTION support.is_assigned_partner(uuid, uuid, uuid, date) TO api, worker;
        GRANT EXECUTE ON FUNCTION support.principal_zone(uuid, timestamptz) TO api, worker;
        """
    )

    op.execute("GRANT USAGE ON SCHEMA support TO api, worker")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "support.support_actions, support.daily_counters, support.contract_counters "
        "TO api, worker"
    )

    for tbl in ("support_actions", "daily_counters", "contract_counters"):
        op.execute(f"ALTER TABLE support.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE support.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY support_{tbl}_worker ON support.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )

    op.execute(
        "CREATE POLICY support_actions_actor_read ON support.support_actions FOR SELECT "
        "USING (support.can_view_action("
        "NULLIF(current_setting('rise.actor', true), '')::uuid, sender_id, target_id, status))"
    )
    op.execute(
        "CREATE POLICY support_actions_actor_write ON support.support_actions FOR INSERT "
        "WITH CHECK (sender_id = NULLIF(current_setting('rise.actor', true), '')::uuid "
        "OR sender_id IS NULL)"
    )
    op.execute(
        "CREATE POLICY support_daily_counters_api ON support.daily_counters FOR ALL "
        "USING (true) WITH CHECK (true)"
    )
    op.execute(
        "CREATE POLICY support_contract_counters_api ON support.contract_counters FOR ALL "
        "USING (true) WITH CHECK (true)"
    )


def downgrade() -> None:
    for tbl in ("contract_counters", "daily_counters", "support_actions"):
        op.drop_table(tbl, schema="support")
    op.execute("DROP SCHEMA IF EXISTS support CASCADE")
