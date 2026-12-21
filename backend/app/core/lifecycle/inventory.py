"""S63 authoritative retention inventory & fail-closed CI coverage check (D21)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import MetaData

Disposition = Literal[
    "purge",
    "immediate_purge",
    "retain_until_deletion",
    "retain_account_state",
    "operational_state",
]


@dataclass(frozen=True)
class RetentionSpec:
    store: str
    owner: str
    horizon_hours: int | None
    disposition: Disposition
    depends_on: tuple[str, ...] = ()
    verification_query: str = ""


RETENTION_INVENTORY: dict[str, RetentionSpec] = {
    # Identity & Sessions (24h pending/OTP; account state until deletion)
    "identity.principals": RetentionSpec("identity.principals", "identity", 24, "purge"),
    "identity.users": RetentionSpec("identity.users", "identity", 24, "purge"),
    "identity.otp_challenges": RetentionSpec("identity.otp_challenges", "identity", 24, "purge"),
    "identity.reset_grants": RetentionSpec("identity.reset_grants", "identity", 24, "purge"),
    "identity.terms_acceptances": RetentionSpec(
        "identity.terms_acceptances", "identity", None, "retain_until_deletion"
    ),
    "sessions.sessions": RetentionSpec("sessions.sessions", "sessions", 24 * 30, "purge"),
    "sessions.refresh_tokens": RetentionSpec(
        "sessions.refresh_tokens", "sessions", 24 * 30, "purge"
    ),
    "sessions.login_failures": RetentionSpec(
        "sessions.login_failures", "sessions", 24 * 14, "purge"
    ),
    # Profile & Devices
    "profile.zone_periods": RetentionSpec(
        "profile.zone_periods", "profile", None, "retain_until_deletion"
    ),
    "profile.week_zone_snapshots": RetentionSpec(
        "profile.week_zone_snapshots", "profile", 24 * 180, "purge"
    ),
    "profile.day_boundaries": RetentionSpec("profile.day_boundaries", "profile", 24 * 30, "purge"),
    "devices.device_bindings": RetentionSpec(
        "devices.device_bindings", "devices", None, "retain_until_deletion"
    ),
    "devices.delivery_attempts": RetentionSpec(
        "devices.delivery_attempts", "devices", 24 * 14, "purge"
    ),
    # Safety & Moderation (180d history; blocks retained until deletion)
    "safety.user_blocks": RetentionSpec(
        "safety.user_blocks", "safety", None, "retain_until_deletion"
    ),
    "safety.safety_reports": RetentionSpec("safety.safety_reports", "safety", 24 * 180, "purge"),
    "safety.moderation_actions": RetentionSpec(
        "safety.moderation_actions", "safety", 24 * 180, "purge"
    ),
    # Circles
    "circles.circles": RetentionSpec("circles.circles", "circles", None, "retain_until_deletion"),
    "circles.membership_periods": RetentionSpec(
        "circles.membership_periods", "circles", 24 * 180, "purge"
    ),
    "circles.join_requests": RetentionSpec("circles.join_requests", "circles", 24 * 30, "purge"),
    "circles.ownership_offers": RetentionSpec(
        "circles.ownership_offers", "circles", 24 * 30, "purge"
    ),
    # Notifications & Sync (30d inbox)
    "notifications.inbox_items": RetentionSpec(
        "notifications.inbox_items", "notifications", 24 * 30, "purge"
    ),
    "notifications.notification_prefs": RetentionSpec(
        "notifications.notification_prefs", "notifications", None, "retain_until_deletion"
    ),
    "sync.stream_heads": RetentionSpec("sync.stream_heads", "sync", None, "operational_state"),
    "sync.stream_changes": RetentionSpec("sync.stream_changes", "sync", 24 * 30, "purge"),
    # Chat (90d group content)
    "chat.messages": RetentionSpec("chat.messages", "chat", 24 * 90, "purge"),
    "chat.reactions": RetentionSpec("chat.reactions", "chat", 24 * 90, "purge"),
    # Goals & Activity (private goal history until deletion; soft-deleted 30d)
    "goals.goals": RetentionSpec("goals.goals", "goals", 24 * 30, "retain_until_deletion"),
    "goals.goal_revisions": RetentionSpec(
        "goals.goal_revisions", "goals", None, "retain_until_deletion"
    ),
    "goals.goal_instances": RetentionSpec(
        "goals.goal_instances", "goals", None, "retain_until_deletion"
    ),
    "goals.goal_days": RetentionSpec("goals.goal_days", "goals", None, "retain_until_deletion"),
    "goals.streak_state": RetentionSpec(
        "goals.streak_state", "goals", None, "retain_until_deletion"
    ),
    "activity.activity_logs": RetentionSpec(
        "activity.activity_logs", "activity", 24 * 30, "retain_until_deletion"
    ),
    # Consent, Partners, Usage, Support, Interventions, Timeouts
    "consent.contracts": RetentionSpec("consent.contracts", "consent", 24 * 180, "purge"),
    "consent.contract_versions": RetentionSpec(
        "consent.contract_versions", "consent", 24 * 180, "purge"
    ),
    "consent.contract_scopes": RetentionSpec(
        "consent.contract_scopes", "consent", 24 * 180, "purge"
    ),
    "consent.consent_events": RetentionSpec("consent.consent_events", "consent", 24 * 180, "purge"),
    "consent.hidden_apps": RetentionSpec(
        "consent.hidden_apps", "consent", None, "retain_until_deletion"
    ),
    "partners.helper_availability": RetentionSpec(
        "partners.helper_availability", "partners", None, "retain_until_deletion"
    ),
    "partners.helper_day_load": RetentionSpec(
        "partners.helper_day_load", "partners", 24 * 30, "purge"
    ),
    "partners.partner_assignments": RetentionSpec(
        "partners.partner_assignments", "partners", 24 * 180, "purge"
    ),
    "usage.usage_sources": RetentionSpec(
        "usage.usage_sources", "usage", None, "retain_until_deletion"
    ),
    "usage.app_usage": RetentionSpec("usage.app_usage", "usage", 24 * 30, "purge"),
    "usage.usage_days": RetentionSpec("usage.usage_days", "usage", 24 * 30, "purge"),
    "usage.activity_signals": RetentionSpec("usage.activity_signals", "usage", 24 * 30, "purge"),
    "support.support_actions": RetentionSpec(
        "support.support_actions", "support", 24 * 90, "purge"
    ),
    "support.daily_counters": RetentionSpec("support.daily_counters", "support", 24 * 30, "purge"),
    "support.contract_counters": RetentionSpec(
        "support.contract_counters", "support", 24 * 180, "purge"
    ),
    "interventions.intervention_rules": RetentionSpec(
        "interventions.intervention_rules", "interventions", None, "retain_until_deletion"
    ),
    "interventions.episodes": RetentionSpec(
        "interventions.episodes", "interventions", 24 * 30, "purge"
    ),
    "interventions.stage_effects": RetentionSpec(
        "interventions.stage_effects", "interventions", 24 * 30, "purge"
    ),
    "timeouts.timeout_leases": RetentionSpec(
        "timeouts.timeout_leases", "timeouts", 24 * 30, "purge"
    ),
    "timeouts.timeout_queue": RetentionSpec("timeouts.timeout_queue", "timeouts", 24 * 30, "purge"),
    # Challenges & Disputes (180d history, gated on open disputes)
    "challenges.challenges": RetentionSpec(
        "challenges.challenges", "challenges", 24 * 180, "purge", ("disputes.disputes",)
    ),
    "challenges.challenge_attempts": RetentionSpec(
        "challenges.challenge_attempts", "challenges", 24 * 180, "purge", ("disputes.disputes",)
    ),
    "challenges.submissions": RetentionSpec(
        "challenges.submissions", "challenges", 24 * 180, "purge"
    ),
    "challenges.log_evidence": RetentionSpec(
        "challenges.log_evidence", "challenges", 24 * 180, "purge"
    ),
    "challenges.attempt_results": RetentionSpec(
        "challenges.attempt_results", "challenges", 24 * 180, "purge"
    ),
    "challenges.result_revisions": RetentionSpec(
        "challenges.result_revisions", "challenges", 24 * 180, "purge"
    ),
    "challenges.attempt_history": RetentionSpec(
        "challenges.attempt_history", "challenges", 24 * 180, "purge"
    ),
    "disputes.disputes": RetentionSpec("disputes.disputes", "disputes", 24 * 180, "purge"),
    "disputes.statements": RetentionSpec("disputes.statements", "disputes", 24 * 180, "purge"),
    "disputes.case_assignments": RetentionSpec(
        "disputes.case_assignments", "disputes", 24 * 180, "purge"
    ),
    "disputes.case_decisions": RetentionSpec(
        "disputes.case_decisions", "disputes", 24 * 180, "purge"
    ),
    # Proof Media (immediate purge, separate from ordinary 180d history)
    "media.media_intents": RetentionSpec("media.media_intents", "media", 1, "immediate_purge"),
    "media.media_assets": RetentionSpec("media.media_assets", "media", 1, "immediate_purge"),
    "media.view_grants": RetentionSpec("media.view_grants", "media", 1, "immediate_purge"),
    "media.purge_receipts": RetentionSpec(
        "media.purge_receipts", "media", 24 * 180, "operational_state"
    ),
    "media.delete_receipts": RetentionSpec(
        "media.delete_receipts", "media", 24 * 180, "operational_state"
    ),
    # Competition (180d history; XP & badges survive as account state per D21)
    "competition.member_days": RetentionSpec(
        "competition.member_days", "competition", 24 * 180, "purge"
    ),
    "competition.counted_attempts": RetentionSpec(
        "competition.counted_attempts", "competition", 24 * 180, "purge"
    ),
    "competition.credit_entries": RetentionSpec(
        "competition.credit_entries", "competition", 24 * 180, "purge"
    ),
    "competition.xp_balances": RetentionSpec(
        "competition.xp_balances", "competition", None, "retain_account_state"
    ),
    "competition.badge_grants": RetentionSpec(
        "competition.badge_grants", "competition", None, "retain_account_state"
    ),
    "competition.competition_weeks": RetentionSpec(
        "competition.competition_weeks", "competition", 24 * 180, "purge"
    ),
    "competition.week_members": RetentionSpec(
        "competition.week_members", "competition", 24 * 180, "purge"
    ),
    "competition.standings": RetentionSpec(
        "competition.standings", "competition", 24 * 180, "purge"
    ),
    "competition.teams": RetentionSpec("competition.teams", "competition", 24 * 180, "purge"),
    "competition.week_rosters": RetentionSpec(
        "competition.week_rosters", "competition", 24 * 180, "purge"
    ),
    "competition.team_invites": RetentionSpec(
        "competition.team_invites", "competition", 24 * 180, "purge"
    ),
    "competition.roster_members": RetentionSpec(
        "competition.roster_members", "competition", 24 * 180, "purge"
    ),
    "competition.team_standings": RetentionSpec(
        "competition.team_standings", "competition", 24 * 180, "purge"
    ),
    # Rituals (90d past content)
    "rituals.rituals": RetentionSpec("rituals.rituals", "rituals", 24 * 90, "purge"),
    "rituals.ritual_members": RetentionSpec("rituals.ritual_members", "rituals", 24 * 90, "purge"),
    "rituals.occurrences": RetentionSpec("rituals.occurrences", "rituals", 24 * 90, "purge"),
    "rituals.checkins": RetentionSpec("rituals.checkins", "rituals", 24 * 90, "purge"),
    # Infra (180d minimized audits; operational job & retention logs)
    "infra.audit_events": RetentionSpec("infra.audit_events", "infra", 24 * 180, "purge"),
    "infra.outbox_events": RetentionSpec(
        "infra.outbox_events", "infra", 24 * 30, "operational_state"
    ),
    "infra.mutation_keys": RetentionSpec(
        "infra.mutation_keys", "infra", 24 * 14, "operational_state"
    ),
    "infra.handler_receipts": RetentionSpec(
        "infra.handler_receipts", "infra", 24 * 30, "operational_state"
    ),
    "infra.jobs": RetentionSpec("infra.jobs", "infra", 24 * 30, "operational_state"),
    "infra.safety_limit_buckets": RetentionSpec(
        "infra.safety_limit_buckets", "infra", 24, "operational_state"
    ),
    "infra.retention_runs": RetentionSpec(
        "infra.retention_runs", "infra", 24 * 180, "operational_state"
    ),
    "infra.purge_receipts": RetentionSpec(
        "infra.purge_receipts", "infra", 24 * 180, "operational_state"
    ),
    # Admin (isolated workforce identity, sessions, and minimized audits)
    "admin.admin_principals": RetentionSpec(
        "admin.admin_principals", "admin", None, "operational_state"
    ),
    "admin.admin_sessions": RetentionSpec("admin.admin_sessions", "admin", 24 * 30, "purge"),
    "admin.admin_audit_events": RetentionSpec(
        "admin.admin_audit_events", "admin", 24 * 180, "purge"
    ),
    "admin.case_access_audits": RetentionSpec(
        "admin.case_access_audits", "admin", 24 * 180, "purge"
    ),
    "admin.case_assignments": RetentionSpec("admin.case_assignments", "admin", 24 * 180, "purge"),
    "admin.oidc_auth_states": RetentionSpec(
        "admin.oidc_auth_states", "admin", 24, "operational_state"
    ),
    "admin.role_bindings": RetentionSpec("admin.role_bindings", "admin", None, "operational_state"),
    "erasure.erasure_requests": RetentionSpec(
        "erasure.erasure_requests", "erasure", 24 * 30, "operational_state"
    ),
    "erasure.erasure_tasks": RetentionSpec(
        "erasure.erasure_tasks", "erasure", 24 * 30, "operational_state"
    ),
    "erasure.erasure_journal": RetentionSpec(
        "erasure.erasure_journal", "erasure", 24 * 180, "operational_state"
    ),
    "erasure.web_deletion_grants": RetentionSpec(
        "erasure.web_deletion_grants", "erasure", 24, "purge"
    ),
    # Client / External stores
    "android.room.usage_events": RetentionSpec("android.room.usage_events", "usage", 48, "purge"),
    "media.s3_proof_bucket": RetentionSpec("media.s3_proof_bucket", "media", 1, "immediate_purge"),
    "ops.application_logs": RetentionSpec("ops.application_logs", "infra", 24 * 14, "purge"),
    "ops.db_backups": RetentionSpec("ops.db_backups", "infra", 24 * 35, "purge"),
}

OMITTED_OPTIONAL_PREFIXES = ("helpers.", "voice_notes.", "comebacks.", "recaps.", "plans.")


def assert_inventory_covers_metadata(metadata: MetaData) -> None:
    """Fail-closed CI check: every installed DB table must be classified, zero O1-O5 tables."""
    installed = set(metadata.tables.keys())
    unclassified = installed - set(RETENTION_INVENTORY.keys())
    if unclassified:
        raise AssertionError(f"Unclassified tables missing retention spec: {sorted(unclassified)}")
    optional_leaks = [
        t for t in installed if any(t.startswith(prefix) for prefix in OMITTED_OPTIONAL_PREFIXES)
    ]
    if optional_leaks:
        raise AssertionError(f"Unselected O1-O5 tables present: {optional_leaks}")
