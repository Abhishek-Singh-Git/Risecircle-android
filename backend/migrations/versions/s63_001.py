"""S63 cross-store retention tracking: infra.retention_runs and infra.purge_receipts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s63_001"
down_revision = "s62_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "retention_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("horizon_hours", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("deleted_count", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("horizon_hours >= 0", name="ck_retention_runs_horizon"),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'failed')",
            name="ck_retention_runs_status",
        ),
        schema="infra",
    )

    op.create_table(
        "purge_receipts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("infra.retention_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("store_name", sa.Text(), nullable=False),
        sa.Column("disposition", sa.Text(), nullable=False),
        sa.Column("purged_count", sa.BigInteger(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("purged_count >= 0", name="ck_purge_receipts_count"),
        schema="infra",
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON infra.retention_runs, infra.purge_receipts TO worker"
    )
    op.execute("GRANT SELECT ON infra.retention_runs, infra.purge_receipts TO restricted_admin")
    for tbl in ("retention_runs", "purge_receipts"):
        op.execute(f"ALTER TABLE infra.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE infra.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY infra_{tbl}_worker ON infra.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )
        op.execute(
            f"CREATE POLICY infra_{tbl}_admin_read ON infra.{tbl} FOR SELECT "
            "USING (current_setting('rise.scope', true) LIKE 'admin:%')"
        )

    op.execute(
        """
        CREATE FUNCTION infra.purge_expired_chunk(
            p_kind text, p_cutoff timestamptz, p_lim int
        )
        RETURNS int
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
            v_deleted int := 0;
        BEGIN
            PERFORM set_config('rise.scope', 'worker:retention', true);
            IF p_kind = 'identity.otp_challenges' THEN
                DELETE FROM identity.otp_challenges WHERE id IN (
                    SELECT id FROM identity.otp_challenges WHERE expires_at < p_cutoff LIMIT p_lim
                );
            ELSIF p_kind = 'identity.principals' THEN
                DELETE FROM identity.principals WHERE id IN (
                    SELECT id FROM identity.principals
                    WHERE state = 'pending' AND created_at < p_cutoff LIMIT p_lim
                );
            ELSIF p_kind = 'usage.usage_days' THEN
                DELETE FROM usage.usage_days WHERE id IN (
                    SELECT id FROM usage.usage_days WHERE purge_after < p_cutoff LIMIT p_lim
                );
            ELSIF p_kind = 'notifications.inbox_items' THEN
                DELETE FROM notifications.inbox_items WHERE id IN (
                    SELECT id FROM notifications.inbox_items
                    WHERE created_at < p_cutoff LIMIT p_lim
                );
            ELSIF p_kind = 'chat.messages' THEN
                DELETE FROM chat.messages WHERE id IN (
                    SELECT id FROM chat.messages WHERE created_at < p_cutoff LIMIT p_lim
                );
            ELSIF p_kind = 'challenges.challenges' THEN
                DELETE FROM challenges.challenges WHERE id IN (
                    SELECT c.id FROM challenges.challenges c
                    WHERE c.created_at < p_cutoff
                      AND NOT EXISTS (
                        SELECT 1 FROM challenges.challenge_attempts a
                        JOIN disputes.disputes d ON d.attempt_id = a.id
                        WHERE a.challenge_id = c.id
                          AND d.status IN ('open', 'awaiting_statements', 'under_review')
                      )
                    LIMIT p_lim
                );
            ELSIF p_kind = 'infra.audit_events' THEN
                DELETE FROM infra.audit_events WHERE id IN (
                    SELECT id FROM infra.audit_events WHERE created_at < p_cutoff LIMIT p_lim
                );
            ELSE
                RAISE EXCEPTION 'unsupported_retention_kind: %', p_kind;
            END IF;
            GET DIAGNOSTICS v_deleted = ROW_COUNT;
            PERFORM set_config('rise.scope', v_prev, true);
            RETURN v_deleted;
        END;
        $$;

        REVOKE ALL ON FUNCTION infra.purge_expired_chunk(text, timestamptz, int) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION infra.purge_expired_chunk(text, timestamptz, int) TO worker;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS infra.purge_expired_chunk(text, timestamptz, int)")
    op.drop_table("purge_receipts", schema="infra")
    op.drop_table("retention_runs", schema="infra")
