"""S66 erasure cascade fixes: active principal guard, FK cascade, close memberships, clear teams."""

import os

from alembic import op

revision = "s66_001"
down_revision = "s65_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Helper so worker:competition can skip tombstoned/deleting principals without
    #    requiring direct SELECT on identity.principals.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION competition.is_principal_active(p_pid uuid)
        RETURNS boolean
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_state text;
        BEGIN
            SELECT state INTO v_state
            FROM identity.principals
            WHERE id = p_pid;
            RETURN v_state = 'active';
        END;
        $$;

        REVOKE ALL ON FUNCTION competition.is_principal_active(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION competition.is_principal_active(uuid) TO worker;
        """
    )

    # 2. Allow competition.teams.created_by to be NULL with ON DELETE SET NULL so
    #    erasing a creator preserves teammates' historical rosters and standings.
    op.execute(
        """
        DO $$
        DECLARE
            v_con text;
        BEGIN
            ALTER TABLE competition.teams ALTER COLUMN created_by DROP NOT NULL;
            FOR v_con IN
                SELECT con.conname
                FROM pg_constraint con
                JOIN pg_class rel ON rel.oid = con.conrelid
                JOIN pg_namespace ns ON ns.oid = rel.relnamespace
                JOIN pg_attribute att
                  ON att.attrelid = con.conrelid AND att.attnum = ANY(con.conkey)
                WHERE ns.nspname = 'competition'
                  AND rel.relname = 'teams'
                  AND con.contype = 'f'
                  AND att.attname = 'created_by'
            LOOP
                EXECUTE format('ALTER TABLE competition.teams DROP CONSTRAINT %I', v_con);
            END LOOP;
            ALTER TABLE competition.teams
                ADD CONSTRAINT fk_teams_created_by_principals
                FOREIGN KEY (created_by) REFERENCES identity.principals(id) ON DELETE SET NULL;
        END;
        $$;
        """
    )

    # 3. Change challenges.submissions.asset_id FK from RESTRICT to CASCADE so
    #    hard proof-media purge / erasure cascade never fails with ForeignKeyViolation.
    op.execute(
        """
        DO $$
        DECLARE
            v_con text;
        BEGIN
            FOR v_con IN
                SELECT con.conname
                FROM pg_constraint con
                JOIN pg_class rel ON rel.oid = con.conrelid
                JOIN pg_namespace ns ON ns.oid = rel.relnamespace
                JOIN pg_attribute att
                  ON att.attrelid = con.conrelid AND att.attnum = ANY(con.conkey)
                WHERE ns.nspname = 'challenges'
                  AND rel.relname = 'submissions'
                  AND con.contype = 'f'
                  AND att.attname = 'asset_id'
            LOOP
                EXECUTE format('ALTER TABLE challenges.submissions DROP CONSTRAINT %I', v_con);
            END LOOP;
            ALTER TABLE challenges.submissions
                ADD CONSTRAINT fk_submissions_asset_id_media_assets
                FOREIGN KEY (asset_id) REFERENCES media.media_assets(id) ON DELETE CASCADE;
        END;
        $$;
        """
    )

    # 4. Update erasure.run_cascade_step to:
    #    - close open circles.membership_periods in social.purge
    #    - null competition.teams.created_by in competition.recompute
    #    - delete challenges.submissions referencing erased user's media_assets
    #      before deleting media.media_intents in media_disputes.scrub
    op.execute(
        """
        CREATE OR REPLACE FUNCTION erasure.run_cascade_step(p_pid uuid, p_handler text)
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
                UPDATE circles.membership_periods
                SET ended_at = COALESCE(ended_at, now()),
                    end_reason = COALESCE(end_reason, 'account_deleted')
                WHERE principal_id = p_pid AND ended_at IS NULL;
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
                UPDATE competition.teams
                SET created_by = NULL
                WHERE created_by = p_pid;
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
                DELETE FROM challenges.submissions
                WHERE asset_id IN (SELECT id FROM media.media_assets WHERE owner_id = p_pid);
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
    if os.environ.get("APP_ENV") != "test":
        raise RuntimeError("s66_001 downgrade is only permitted when APP_ENV=test")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION erasure.run_cascade_step(p_pid uuid, p_handler text)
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

    op.execute(
        """
        DO $$
        BEGIN
            ALTER TABLE challenges.submissions
                DROP CONSTRAINT IF EXISTS fk_submissions_asset_id_media_assets;
            ALTER TABLE challenges.submissions
                ADD CONSTRAINT fk_submissions_asset_id_media_assets
                FOREIGN KEY (asset_id) REFERENCES media.media_assets(id) ON DELETE RESTRICT;
        END;
        $$;
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
            ALTER TABLE competition.teams
                DROP CONSTRAINT IF EXISTS fk_teams_created_by_principals;
            ALTER TABLE competition.teams
                ADD CONSTRAINT fk_teams_created_by_principals
                FOREIGN KEY (created_by) REFERENCES identity.principals(id) ON DELETE CASCADE;
            UPDATE competition.teams SET created_by = '00000000-0000-0000-0000-000000000000'
            WHERE created_by IS NULL;
            ALTER TABLE competition.teams ALTER COLUMN created_by SET NOT NULL;
        END;
        $$;
        """
    )

    op.execute("DROP FUNCTION IF EXISTS competition.is_principal_active(uuid)")
