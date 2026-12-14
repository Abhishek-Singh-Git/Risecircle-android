"""S51 attempt_results and result_revisions with FORCE RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s51_001"
down_revision = "s49_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "attempt_results",
        sa.Column(
            "attempt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("qualification_date", sa.Date(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('passed', 'unreviewed_pass', 'failed', 'voided')",
            name="ck_attempt_results_outcome",
        ),
        sa.CheckConstraint(
            "source IN ('human_review', 'review_timeout', 'log_rule', "
            "'system_void', 'appeal_reversal')",
            name="ck_attempt_results_source",
        ),
        schema="challenges",
    )

    op.create_table(
        "result_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "attempt_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("challenges.challenge_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("attempt_id", "revision", name="uq_result_revisions_attempt_rev"),
        sa.CheckConstraint(
            "outcome IN ('passed', 'unreviewed_pass', 'failed', 'voided')",
            name="ck_result_revisions_outcome",
        ),
        schema="challenges",
    )

    op.execute(
        """
        CREATE FUNCTION challenges.has_confirmed_view(p_attempt uuid)
        RETURNS boolean
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
            v_ok boolean;
        BEGIN
            PERFORM set_config('rise.scope', 'worker:media', true);
            SELECT EXISTS (
                SELECT 1 FROM media.view_grants g
                WHERE g.attempt_id = p_attempt AND g.confirmed_at IS NOT NULL
            ) INTO v_ok;
            PERFORM set_config('rise.scope', v_prev, true);
            RETURN v_ok;
        END;
        $$;

        CREATE FUNCTION challenges.enqueue_media_purge_on_resolve(
            p_attempt uuid, p_now timestamptz
        )
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
            v_asset uuid;
            v_key text;
        BEGIN
            PERFORM set_config('rise.scope', 'worker:media', true);
            UPDATE media.view_grants
            SET revoked_at = COALESCE(revoked_at, p_now)
            WHERE attempt_id = p_attempt AND confirmed_at IS NULL AND revoked_at IS NULL;

            SELECT s.asset_id, a.sanitized_key INTO v_asset, v_key
            FROM challenges.submissions s
            JOIN media.media_assets a ON a.id = s.asset_id
            WHERE s.attempt_id = p_attempt;

            IF v_asset IS NOT NULL THEN
                INSERT INTO media.purge_receipts (id, asset_id, sanitized_key, reason, attempts)
                SELECT gen_random_uuid(), v_asset, v_key, 'resolved', 0
                WHERE NOT EXISTS (
                    SELECT 1 FROM media.purge_receipts pr
                    WHERE pr.asset_id = v_asset AND pr.completed_at IS NOT NULL
                );
            END IF;
            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        CREATE FUNCTION challenges.can_view_attempt_result(p_attempt uuid, p_actor uuid)
        RETURNS boolean
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
            v_ok boolean;
        BEGIN
            PERFORM set_config('rise.scope', 'worker:challenges', true);
            SELECT EXISTS (
                SELECT 1 FROM challenges.challenge_attempts a
                WHERE a.id = p_attempt
                  AND (a.participant_id = p_actor OR a.reviewer_id = p_actor)
            ) INTO v_ok;
            PERFORM set_config('rise.scope', v_prev, true);
            RETURN v_ok;
        END;
        $$;

        REVOKE ALL ON FUNCTION challenges.has_confirmed_view(uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION challenges.enqueue_media_purge_on_resolve(
            uuid, timestamptz
        ) FROM PUBLIC;
        REVOKE ALL ON FUNCTION challenges.can_view_attempt_result(uuid, uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION challenges.has_confirmed_view(uuid) TO api, worker;
        GRANT EXECUTE ON FUNCTION challenges.enqueue_media_purge_on_resolve(
            uuid, timestamptz
        ) TO api, worker;
        GRANT EXECUTE ON FUNCTION challenges.can_view_attempt_result(uuid, uuid) TO api, worker;
        """
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "challenges.attempt_results, challenges.result_revisions TO api, worker"
    )
    for tbl in ("attempt_results", "result_revisions"):
        op.execute(f"ALTER TABLE challenges.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE challenges.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY challenges_{tbl}_worker ON challenges.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )
        op.execute(
            f"CREATE POLICY challenges_{tbl}_party_read ON challenges.{tbl} FOR SELECT "
            "USING (challenges.can_view_attempt_result("
            "attempt_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
        )
        op.execute(
            f"CREATE POLICY challenges_{tbl}_party_write ON challenges.{tbl} FOR ALL "
            "USING (challenges.can_view_attempt_result("
            "attempt_id, NULLIF(current_setting('rise.actor', true), '')::uuid)) "
            "WITH CHECK (challenges.can_view_attempt_result("
            "attempt_id, NULLIF(current_setting('rise.actor', true), '')::uuid))"
        )

    # Allow reviewer to update challenge_attempts and submissions during review settlement
    op.execute(
        "CREATE POLICY challenges_attempts_reviewer_update ON challenges.challenge_attempts "
        "FOR UPDATE USING (reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY submissions_reviewer_update ON challenges.submissions "
        "FOR UPDATE USING (reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid) "
        "WITH CHECK (reviewer_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS submissions_reviewer_update ON challenges.submissions")
    op.execute(
        "DROP POLICY IF EXISTS challenges_attempts_reviewer_update ON challenges.challenge_attempts"
    )
    op.drop_table("result_revisions", schema="challenges")
    op.drop_table("attempt_results", schema="challenges")
    op.execute("DROP FUNCTION IF EXISTS challenges.can_view_attempt_result(uuid, uuid)")
    op.execute(
        "DROP FUNCTION IF EXISTS challenges.enqueue_media_purge_on_resolve(uuid, timestamptz)"
    )
    op.execute("DROP FUNCTION IF EXISTS challenges.has_confirmed_view(uuid)")
