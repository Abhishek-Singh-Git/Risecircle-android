"""S67 fix challenges retention dispute status filter and add Batch 2 read routines."""

from __future__ import annotations

import os

from alembic import op

revision = "s67_001"
down_revision = "s66_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Fix infra.purge_expired_chunk('challenges.challenges', ...) to match disputes.disputes
    #    CHECK constraint: ('open', 'assigned', 'upheld', 'reversed', 'insufficient').
    op.execute(
        """
        CREATE OR REPLACE FUNCTION infra.purge_expired_chunk(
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
                          AND d.status IN ('open', 'assigned')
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

    # 2. Additive keyset pagination for chat history (older messages).
    op.execute(
        """
        CREATE FUNCTION chat.list_messages_page(
          p_user uuid,
          p_circle uuid,
          p_before_at timestamptz,
          p_before_id uuid,
          p_limit integer
        )
        RETURNS TABLE(
          id uuid,
          circle_id uuid,
          sender_id uuid,
          sender_display_name text,
          body text,
          version bigint,
          heart_count bigint,
          clap_count bigint,
          thumbs_up_count bigint,
          my_reaction text,
          created_at timestamptz
        )
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = pg_catalog, chat, circles, identity, safety
        AS $$
          SELECT m.id,
                 m.circle_id,
                 m.sender_id,
                 COALESCE(u.display_name, 'Member') AS sender_display_name,
                 m.body,
                 m.version,
                 COALESCE(
                   (SELECT COUNT(*) FROM chat.reactions r
                     WHERE r.message_id = m.id AND r.kind = 'heart'),
                   0
                 ),
                 COALESCE(
                   (SELECT COUNT(*) FROM chat.reactions r
                     WHERE r.message_id = m.id AND r.kind = 'clap'),
                   0
                 ),
                 COALESCE(
                   (SELECT COUNT(*) FROM chat.reactions r
                     WHERE r.message_id = m.id AND r.kind = 'thumbs_up'),
                   0
                 ),
                 (SELECT r.kind FROM chat.reactions r
                   WHERE r.message_id = m.id AND r.actor_id = p_user),
                 m.created_at
            FROM chat.messages m
            JOIN circles.membership_periods mp
              ON mp.circle_id = m.circle_id
             AND mp.principal_id = p_user
             AND mp.ended_at IS NULL
            LEFT JOIN identity.users u ON u.principal_id = m.sender_id
           WHERE m.circle_id = p_circle
             AND m.deleted_at IS NULL
             AND m.expires_at > clock_timestamp()
             AND m.created_at >= mp.joined_at
             AND NOT safety.is_blocked(p_user, m.sender_id)
             AND (
               p_before_at IS NULL
               OR m.created_at < p_before_at
               OR (m.created_at = p_before_at AND m.id > p_before_id)
             )
           ORDER BY m.created_at DESC, m.id ASC
           LIMIT LEAST(GREATEST(p_limit, 1), 51);
        $$;

        REVOKE ALL ON FUNCTION chat.list_messages_page(
          uuid, uuid, timestamptz, uuid, integer
        ) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION chat.list_messages_page(
          uuid, uuid, timestamptz, uuid, integer
        ) TO api;
        """
    )

    # 3. Additive keyset pagination + event_id matching for authorized inbox.
    op.execute(
        """
        CREATE FUNCTION notifications.list_inbox_page(
          p_user uuid,
          p_before_at timestamptz,
          p_before_id uuid,
          p_limit integer
        )
        RETURNS TABLE(
          id uuid,
          event_id uuid,
          category text,
          target_kind text,
          target_id uuid,
          summary text,
          created_at timestamptz,
          expires_at timestamptz,
          read_at timestamptz
        )
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = pg_catalog, notifications, safety
        AS $$
          SELECT ii.id, ii.event_id, ii.category, ii.target_kind, ii.target_id, ii.summary,
                 ii.created_at, ii.expires_at, ii.read_at
            FROM notifications.inbox_items ii
           WHERE ii.principal_id = p_user
             AND ii.expires_at > clock_timestamp()
             AND (ii.actor_id IS NULL OR NOT safety.is_blocked(p_user, ii.actor_id))
             AND (
               p_before_at IS NULL
               OR ii.created_at < p_before_at
               OR (ii.created_at = p_before_at AND ii.id > p_before_id)
             )
           ORDER BY ii.created_at DESC, ii.id ASC
           LIMIT LEAST(GREATEST(p_limit, 1), 51);
        $$;

        REVOKE ALL ON FUNCTION notifications.list_inbox_page(
          uuid, timestamptz, uuid, integer
        ) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION notifications.list_inbox_page(
          uuid, timestamptz, uuid, integer
        ) TO api;
        """
    )

    # 4. Additive read helpers for own hidden apps and own partner availability.
    op.execute(
        """
        CREATE FUNCTION consent.get_hidden_apps(p_owner uuid)
        RETURNS TABLE(package_name text)
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = pg_catalog, consent
        AS $$
          SELECT ha.package_name
            FROM consent.hidden_apps ha
           WHERE ha.owner_id = p_owner
           ORDER BY ha.package_name ASC;
        $$;

        REVOKE ALL ON FUNCTION consent.get_hidden_apps(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION consent.get_hidden_apps(uuid) TO api;

        CREATE FUNCTION partners.list_my_availability(
          p_helper uuid,
          p_circle uuid,
          p_date date
        )
        RETURNS TABLE(circle_id uuid, local_date date, available boolean)
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = pg_catalog, partners
        AS $$
          SELECT ha.circle_id, ha.local_date, ha.available
            FROM partners.helper_availability ha
           WHERE ha.helper_id = p_helper
             AND (p_circle IS NULL OR ha.circle_id = p_circle)
             AND (p_date IS NULL OR ha.local_date = p_date)
           ORDER BY ha.local_date DESC, ha.circle_id ASC;
        $$;

        REVOKE ALL ON FUNCTION partners.list_my_availability(uuid, uuid, date) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION partners.list_my_availability(uuid, uuid, date) TO api;
        """
    )


def downgrade() -> None:
    if os.getenv("APP_ENV") != "test":
        raise RuntimeError("s67_001 downgrade is only permitted when APP_ENV=test")
    op.execute("DROP FUNCTION IF EXISTS partners.list_my_availability(uuid, uuid, date)")
    op.execute("DROP FUNCTION IF EXISTS consent.get_hidden_apps(uuid)")
    op.execute(
        "DROP FUNCTION IF EXISTS notifications.list_inbox_page(uuid, timestamptz, uuid, integer)"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS chat.list_messages_page(uuid, uuid, timestamptz, uuid, integer)"
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION infra.purge_expired_chunk(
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
