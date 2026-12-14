"""S64 account deletion cascade: erasure_requests, erasure_tasks, erasure_journal."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "s64_001"
down_revision = "s63_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS erasure")
    op.execute("GRANT USAGE ON SCHEMA erasure TO api, worker")

    op.create_table(
        "erasure_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("principal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("receipt_digest", sa.Text(), nullable=False, unique=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name="ck_erasure_requests_status",
        ),
        schema="erasure",
    )

    op.create_table(
        "erasure_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("erasure.erasure_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("handler", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("request_id", "handler", name="uq_erasure_tasks_rh"),
        sa.CheckConstraint(
            "status IN ('pending', 'completed')",
            name="ck_erasure_tasks_status",
        ),
        schema="erasure",
    )

    op.create_table(
        "erasure_journal",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_kind", sa.Text(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        schema="erasure",
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON "
        "erasure.erasure_requests, erasure.erasure_tasks, erasure.erasure_journal "
        "TO api, worker"
    )
    for tbl in ("erasure_requests", "erasure_tasks", "erasure_journal"):
        op.execute(f"ALTER TABLE erasure.{tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE erasure.{tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY erasure_{tbl}_worker ON erasure.{tbl} "
            "FOR ALL USING (current_setting('rise.scope', true) LIKE 'worker:%') "
            "WITH CHECK (current_setting('rise.scope', true) LIKE 'worker:%')"
        )
    op.execute(
        "CREATE POLICY erasure_requests_self_read ON erasure.erasure_requests FOR SELECT "
        "USING (principal_id = NULLIF(current_setting('rise.actor', true), '')::uuid)"
    )

    op.execute(
        """
        CREATE FUNCTION erasure.fetch_user_password_hash(p_pid uuid)
        RETURNS text
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_hash text;
        BEGIN
            SELECT password_hash INTO v_hash
            FROM identity.users
            WHERE principal_id = p_pid;
            RETURN v_hash;
        END;
        $$;

        REVOKE ALL ON FUNCTION erasure.fetch_user_password_hash(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION erasure.fetch_user_password_hash(uuid) TO api;

        CREATE FUNCTION erasure.fetch_owned_circles(p_pid uuid)
        RETURNS TABLE(circle_id uuid, name_display text, member_count bigint)
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
        BEGIN
            PERFORM set_config('rise.scope', 'worker:erasure', true);
            RETURN QUERY
            SELECT c.id, c.name_display::text,
                   (SELECT COUNT(*) FROM circles.membership_periods mp
                    WHERE mp.circle_id = c.id AND mp.ended_at IS NULL)::bigint
            FROM circles.circles c
            WHERE c.leader_id = p_pid AND c.state = 'active'
            ORDER BY c.created_at ASC, c.id ASC;
            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION erasure.fetch_owned_circles(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION erasure.fetch_owned_circles(uuid) TO api;

        CREATE FUNCTION erasure.begin_deletion(
            p_pid uuid, p_req_id uuid, p_digest text, p_expires timestamptz
        )
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
        BEGIN
            PERFORM set_config('rise.scope', 'worker:erasure', true);
            UPDATE identity.principals
            SET state = 'deleting'
            WHERE id = p_pid AND state IN ('active', 'deleting');

            UPDATE sessions.sessions
            SET revoked_at = COALESCE(revoked_at, now()),
                revoked_reason = COALESCE(revoked_reason, 'account_terminated')
            WHERE principal_id = p_pid AND revoked_at IS NULL;

            UPDATE sessions.refresh_tokens
            SET revoked_at = COALESCE(revoked_at, now())
            WHERE principal_id = p_pid AND revoked_at IS NULL;

            DELETE FROM devices.device_bindings WHERE principal_id = p_pid;

            INSERT INTO erasure.erasure_requests
                (id, principal_id, receipt_digest, status, created_at, expires_at)
            VALUES (p_req_id, p_pid, p_digest, 'pending', now(), p_expires);

            INSERT INTO erasure.erasure_journal (id, request_id, event_kind, recorded_at)
            VALUES (gen_random_uuid(), p_req_id, 'deletion_accepted', now());

            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION erasure.begin_deletion(uuid, uuid, text, timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION erasure.begin_deletion(uuid, uuid, text, timestamptz) TO api;

        CREATE FUNCTION erasure.fetch_receipt_status(p_digest text)
        RETURNS TABLE(
            request_id uuid, status text, completed_at timestamptz, expires_at timestamptz
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
        BEGIN
            PERFORM set_config('rise.scope', 'worker:erasure', true);
            RETURN QUERY
            SELECT er.id, er.status, er.completed_at, er.expires_at
            FROM erasure.erasure_requests er
            WHERE er.receipt_digest = p_digest AND er.expires_at > now();
            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION erasure.fetch_receipt_status(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION erasure.fetch_receipt_status(text) TO api;

        CREATE FUNCTION erasure.run_cascade_step(p_pid uuid, p_handler text)
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_prev text := COALESCE(current_setting('rise.scope', true), '');
        BEGIN
            PERFORM set_config('rise.scope', 'worker:erasure', true);
            IF p_handler = 'sessions.revoke' THEN
                UPDATE sessions.sessions
                SET revoked_at = COALESCE(revoked_at, now()),
                    revoked_reason = COALESCE(revoked_reason, 'account_terminated')
                WHERE principal_id = p_pid AND revoked_at IS NULL;
                UPDATE sessions.refresh_tokens SET revoked_at = COALESCE(revoked_at, now())
                WHERE principal_id = p_pid AND revoked_at IS NULL;
                DELETE FROM devices.device_bindings WHERE principal_id = p_pid;
            ELSIF p_handler = 'identity.scrub' THEN
                DELETE FROM identity.users WHERE principal_id = p_pid;
                DELETE FROM identity.otp_challenges WHERE principal_id = p_pid;
                DELETE FROM identity.reset_grants WHERE principal_id = p_pid;
                DELETE FROM identity.terms_acceptances WHERE principal_id = p_pid;
                UPDATE identity.principals SET state = 'tombstone' WHERE id = p_pid;
            ELSIF p_handler = 'goals.purge' THEN
                DELETE FROM activity.activity_logs WHERE owner_id = p_pid;
                DELETE FROM goals.goals WHERE owner_id = p_pid;
            ELSIF p_handler = 'social.purge' THEN
                DELETE FROM chat.reactions WHERE actor_id = p_pid;
                DELETE FROM chat.messages WHERE sender_id = p_pid;
                DELETE FROM notifications.inbox_items WHERE principal_id = p_pid;
                DELETE FROM notifications.notification_prefs WHERE principal_id = p_pid;
                DELETE FROM support.support_actions WHERE sender_id = p_pid OR target_id = p_pid;
                DELETE FROM consent.hidden_apps WHERE owner_id = p_pid;
                DELETE FROM consent.contracts WHERE doer_id = p_pid OR helper_id = p_pid;
                DELETE FROM partners.partner_assignments
                WHERE doer_id = p_pid OR helper_id = p_pid;
                DELETE FROM partners.helper_availability WHERE helper_id = p_pid;
                DELETE FROM interventions.episodes WHERE doer_id = p_pid;
                DELETE FROM interventions.intervention_rules WHERE doer_id = p_pid;
                DELETE FROM usage.usage_sources WHERE owner_id = p_pid;
                DELETE FROM safety.user_blocks WHERE blocker_id = p_pid OR blocked_id = p_pid;
                DELETE FROM profile.zone_periods WHERE principal_id = p_pid;
            ELSIF p_handler = 'competition.recompute' THEN
                UPDATE competition.roster_members
                SET state = 'withdrawn', withdrawn_at = COALESCE(withdrawn_at, now())
                WHERE principal_id = p_pid AND state = 'active';
                DELETE FROM competition.xp_balances WHERE principal_id = p_pid;
                DELETE FROM competition.badge_grants WHERE principal_id = p_pid;
                DELETE FROM competition.member_days WHERE principal_id = p_pid;
                DELETE FROM competition.standings WHERE principal_id = p_pid;
            ELSIF p_handler = 'rituals.cancel' THEN
                UPDATE rituals.rituals SET status = 'canceled', canceled_at = now()
                WHERE organizer_id = p_pid AND status = 'active';
                UPDATE rituals.ritual_members SET status = 'withdrawn', decided_at = now()
                WHERE principal_id = p_pid AND status IN ('invited', 'accepted');
                DELETE FROM rituals.checkins WHERE principal_id = p_pid;
            ELSIF p_handler = 'media_disputes.scrub' THEN
                DELETE FROM media.view_grants WHERE reviewer_id = p_pid;
                DELETE FROM media.media_intents WHERE owner_id = p_pid;
                DELETE FROM disputes.statements WHERE party_id = p_pid;
            ELSE
                RAISE EXCEPTION 'unknown_erasure_handler: %', p_handler;
            END IF;
            PERFORM set_config('rise.scope', v_prev, true);
        END;
        $$;

        REVOKE ALL ON FUNCTION erasure.run_cascade_step(uuid, text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION erasure.run_cascade_step(uuid, text) TO worker;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS erasure.run_cascade_step(uuid, text)")
    op.execute("DROP FUNCTION IF EXISTS erasure.fetch_receipt_status(text)")
    op.execute("DROP FUNCTION IF EXISTS erasure.begin_deletion(uuid, uuid, text, timestamptz)")
    op.execute("DROP FUNCTION IF EXISTS erasure.fetch_owned_circles(uuid)")
    op.execute("DROP FUNCTION IF EXISTS erasure.fetch_user_password_hash(uuid)")
    for tbl in ("erasure_journal", "erasure_tasks", "erasure_requests"):
        op.drop_table(tbl, schema="erasure")
    op.execute("DROP SCHEMA IF EXISTS erasure")
