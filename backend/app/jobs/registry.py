from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from functools import partial
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage import StoragePort
from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.jobs.boundaries.processor import boundary_effect
from app.jobs.challenge_cleanup.processor import challenge_cleanup_effect
from app.jobs.challenges.processor import challenge_lifecycle_effect
from app.jobs.credit_rebuild.processor import credit_rebuild_effect
from app.jobs.daily_scores.processor import daily_scores_effect
from app.jobs.disputes.processor import dispute_escalate_effect
from app.jobs.email.otp import (
    make_deletion_otp_deliver,
    make_otp_deliver,
    make_reset_otp_deliver,
    otp_effect,
)
from app.jobs.erasure.processor import erasure_cascade_effect
from app.jobs.expiry.processor import timeout_expiry_effect
from app.jobs.interventions.processor import intervention_stage_effect
from app.jobs.log_evaluation.processor import log_evaluation_effect
from app.jobs.media_validation.processor import deliver_validation, media_validation_effect
from app.jobs.membership.processor import membership_cleanup_effect
from app.jobs.notifications.processor import notification_delivery_effect
from app.jobs.notifications.support_sync import support_revocation_effect
from app.jobs.orphans.processor import make_media_orphan_effect, media_orphan_effect
from app.jobs.partners.processor import partner_rotation_effect
from app.jobs.purge.processor import make_media_purge_effect, media_purge_effect
from app.jobs.push.processor import make_push_deliver, push_delivery_effect
from app.jobs.retention.processor import retention_sweep_effect
from app.jobs.review_deadlines.processor import review_due_effect
from app.jobs.revocation.processor import consent_revocation_effect
from app.jobs.rituals.processor import rituals_sync_effect
from app.jobs.rosters.processor import rosters_lock_effect
from app.jobs.safety.processor import safety_block_effect, safety_report_effect
from app.jobs.sessions.invalidation import (
    session_invalidation_deliver,
    session_invalidation_effect,
)
from app.jobs.streaks.processor import streak_reconcile_effect
from app.jobs.sync.processor import sync_stream_effect
from app.jobs.timeouts.processor import timeout_queue_promote_effect
from app.jobs.week_close.processor import week_close_effect


@dataclass(frozen=True)
class Handler:
    effect: Callable[[AsyncSession, Event], Awaitable[None]]
    deliver: Callable[[Event], Coroutine[Any, Any, None]] | None = None


@dataclass(frozen=True)
class Domain:
    deletion: str
    retention: str
    authorization: str
    moderation: str
    jobs: tuple[str, ...]


DOMAINS: dict[str, Domain] = {
    "identity": Domain(
        deletion="identity.deletion",
        retention="identity.retention",
        authorization="identity.authz",
        moderation="identity.moderation",
        jobs=("email.otp.send", "email.reset_otp.send", "email.deletion_otp.send"),
    ),
    "sessions": Domain(
        deletion="sessions.deletion",
        retention="sessions.retention",
        authorization="sessions.authz",
        moderation="sessions.moderation",
        jobs=("session.invalidate.fanout",),
    ),
    "profile": Domain(
        deletion="profile.deletion",
        retention="profile.retention",
        authorization="profile.authz",
        moderation="profile.moderation",
        jobs=("boundary.day.process",),
    ),
    "safety": Domain(
        deletion="safety.deletion",
        retention="safety.retention",
        authorization="safety.authz",
        moderation="safety.moderation",
        jobs=("safety.block.cleanup", "safety.report.route"),
    ),
    "circles": Domain(
        deletion="circles.deletion",
        retention="circles.retention",
        authorization="circles.authz",
        moderation="circles.moderation",
        jobs=("circles.membership.cleanup",),
    ),
    "notifications": Domain(
        deletion="notifications.deletion",
        retention="notifications.retention",
        authorization="notifications.authz",
        moderation="notifications.moderation",
        jobs=("notifications.inbox.deliver",),
    ),
    "devices": Domain(
        deletion="devices.deletion",
        retention="devices.retention",
        authorization="devices.authz",
        moderation="devices.moderation",
        jobs=("devices.push.deliver",),
    ),
    "sync": Domain(
        deletion="sync.deletion",
        retention="sync.retention",
        authorization="sync.authz",
        moderation="sync.moderation",
        jobs=("sync.stream.record",),
    ),
    "chat": Domain(
        deletion="chat.deletion",
        retention="chat.retention",
        authorization="chat.authz",
        moderation="chat.moderation",
        jobs=("chat.content.purge",),
    ),
    "goals": Domain(
        deletion="goals.deletion",
        retention="goals.retention",
        authorization="goals.authz",
        moderation="goals.moderation",
        jobs=("goals.boundary.materialize", "goals.streaks.reconcile"),
    ),
    "activity": Domain(
        deletion="activity.deletion",
        retention="activity.retention",
        authorization="activity.authz",
        moderation="activity.moderation",
        jobs=("activity.projection.sync",),
    ),
    "consent": Domain(
        deletion="consent.deletion",
        retention="consent.retention",
        authorization="consent.authz",
        moderation="consent.moderation",
        jobs=("consent.revocation.sync",),
    ),
    "partners": Domain(
        deletion="partners.deletion",
        retention="partners.retention",
        authorization="partners.authz",
        moderation="partners.moderation",
        jobs=("partners.rotation.sync",),
    ),
    "support": Domain(
        deletion="support.deletion",
        retention="support.retention",
        authorization="support.authz",
        moderation="support.moderation",
        jobs=("support.revocation.sync",),
    ),
    "usage": Domain(
        deletion="usage.deletion",
        retention="usage.retention",
        authorization="usage.authz",
        moderation="usage.moderation",
        jobs=("usage.retention.purge",),
    ),
    "interventions": Domain(
        deletion="interventions.deletion",
        retention="interventions.retention",
        authorization="interventions.authz",
        moderation="interventions.moderation",
        jobs=("interventions.stage.process",),
    ),
    "timeouts": Domain(
        deletion="timeouts.deletion",
        retention="timeouts.retention",
        authorization="timeouts.authz",
        moderation="timeouts.moderation",
        jobs=("timeouts.lease.expire", "timeouts.queue.promote"),
    ),
    "challenges": Domain(
        deletion="challenges.deletion",
        retention="challenges.retention",
        authorization="challenges.authz",
        moderation="challenges.moderation",
        jobs=(
            "challenges.lifecycle.sync",
            "challenges.review.due",
            "challenges.logs.evaluate",
            "challenges.list.cleanup",
        ),
    ),
    "media": Domain(
        deletion="media.deletion",
        retention="media.retention",
        authorization="media.authz",
        moderation="media.moderation",
        jobs=("media.orphans.sweep", "media.validation.process", "media.purge.sweep"),
    ),
    "disputes": Domain(
        deletion="disputes.deletion",
        retention="disputes.retention",
        authorization="disputes.authz",
        moderation="disputes.moderation",
        jobs=("disputes.case.escalate",),
    ),
    "competition": Domain(
        deletion="competition.deletion",
        retention="competition.retention",
        authorization="competition.authz",
        moderation="competition.moderation",
        jobs=(
            "competition.credits.rebuild",
            "competition.daily.scores",
            "competition.week.close",
            "competition.rosters.lock",
        ),
    ),
    "rituals": Domain(
        deletion="rituals.deletion",
        retention="rituals.retention",
        authorization="rituals.authz",
        moderation="rituals.moderation",
        jobs=("rituals.membership.sync",),
    ),
    "erasure": Domain(
        deletion="erasure.deletion",
        retention="erasure.retention",
        authorization="erasure.authz",
        moderation="erasure.moderation",
        jobs=("erasure.cascade.run",),
    ),
}
EVENTS: dict[str, tuple[str, ...]] = {
    "identity.otp.requested": ("email.otp.send",),
    "identity.reset_otp.requested": ("email.reset_otp.send",),
    "identity.deletion_otp.requested": ("email.deletion_otp.send",),
    "erasure.cascade.requested": ("erasure.cascade.run",),
    "session.invalidated": ("session.invalidate.fanout",),
    "profile.boundary.scheduled": ("boundary.day.process",),
    "safety.relationship.blocked": (
        "safety.block.cleanup",
        "consent.revocation.sync",
        "support.revocation.sync",
    ),
    "safety.report.created": ("safety.report.route", "support.revocation.sync"),
    "circles.membership.revoked": (
        "circles.membership.cleanup",
        "notifications.inbox.deliver",
        "devices.push.deliver",
        "sync.stream.record",
        "consent.revocation.sync",
        "partners.rotation.sync",
        "support.revocation.sync",
        "challenges.lifecycle.sync",
    ),
    "circles.disbanded": (
        "circles.membership.cleanup",
        "notifications.inbox.deliver",
        "devices.push.deliver",
        "sync.stream.record",
        "consent.revocation.sync",
        "partners.rotation.sync",
        "support.revocation.sync",
        "challenges.lifecycle.sync",
    ),
    "support.action.sent": (
        "notifications.inbox.deliver",
        "devices.push.deliver",
    ),
    "chat.message.created": (
        "notifications.inbox.deliver",
        "devices.push.deliver",
    ),
    "activity.log.revised": ("activity.projection.sync", "goals.streaks.reconcile"),
    "interventions.stage.evaluated": ("interventions.stage.process",),
    "timeouts.lease.activated": ("timeouts.lease.expire",),
    "challenges.invited": ("notifications.inbox.deliver", "devices.push.deliver"),
    "challenges.review.due": ("challenges.review.due",),
    "media.validation.requested": ("media.validation.process",),
    "media.asset.ready": ("notifications.inbox.deliver",),
    "disputes.case.opened": ("disputes.case.escalate",),
}
JOBS: dict[str, Handler] = {
    "email.otp.send": Handler(effect=otp_effect, deliver=make_otp_deliver()),
    "email.reset_otp.send": Handler(effect=otp_effect, deliver=make_reset_otp_deliver()),
    "email.deletion_otp.send": Handler(effect=otp_effect, deliver=make_deletion_otp_deliver()),
    "session.invalidate.fanout": Handler(
        effect=session_invalidation_effect,
        deliver=session_invalidation_deliver,
    ),
    "boundary.day.process": Handler(effect=boundary_effect),
    "safety.block.cleanup": Handler(effect=safety_block_effect),
    "safety.report.route": Handler(effect=safety_report_effect),
    "circles.membership.cleanup": Handler(effect=membership_cleanup_effect),
    "notifications.inbox.deliver": Handler(effect=notification_delivery_effect),
    "devices.push.deliver": Handler(effect=push_delivery_effect, deliver=make_push_deliver()),
    "sync.stream.record": Handler(effect=sync_stream_effect),
    "chat.content.purge": Handler(effect=sync_stream_effect),
    "goals.boundary.materialize": Handler(effect=boundary_effect),
    "goals.streaks.reconcile": Handler(effect=streak_reconcile_effect),
    "activity.projection.sync": Handler(effect=sync_stream_effect),
    "consent.revocation.sync": Handler(effect=consent_revocation_effect),
    "partners.rotation.sync": Handler(effect=partner_rotation_effect),
    "support.revocation.sync": Handler(effect=support_revocation_effect),
    "usage.retention.purge": Handler(effect=boundary_effect),
    "interventions.stage.process": Handler(effect=intervention_stage_effect),
    "timeouts.lease.expire": Handler(effect=timeout_expiry_effect),
    "timeouts.queue.promote": Handler(effect=timeout_queue_promote_effect),
    "challenges.lifecycle.sync": Handler(effect=challenge_lifecycle_effect),
    "challenges.review.due": Handler(effect=review_due_effect),
    "challenges.logs.evaluate": Handler(effect=log_evaluation_effect),
    "challenges.list.cleanup": Handler(effect=challenge_cleanup_effect),
    "media.orphans.sweep": Handler(effect=media_orphan_effect),
    "media.validation.process": Handler(effect=media_validation_effect),
    "media.purge.sweep": Handler(effect=media_purge_effect),
    "disputes.case.escalate": Handler(effect=dispute_escalate_effect),
    "competition.credits.rebuild": Handler(effect=credit_rebuild_effect),
    "competition.daily.scores": Handler(effect=daily_scores_effect),
    "competition.week.close": Handler(effect=week_close_effect),
    "competition.rosters.lock": Handler(effect=rosters_lock_effect),
    "rituals.membership.sync": Handler(effect=rituals_sync_effect),
    "erasure.cascade.run": Handler(effect=erasure_cascade_effect),
}
LIFECYCLE: dict[str, Handler] = {
    "lifecycle.deletion": Handler(effect=erasure_cascade_effect),
    "lifecycle.retention": Handler(effect=retention_sweep_effect),
}
PROJECTIONS: dict[str, Handler] = {}
# Remaining meta obligations:
# - event.delivery: handled generically by infra.schedule()/claim()/dispatch()
# - projection.repair: operator-triggered domain repair tool not yet implemented
PENDING = frozenset({"projection.repair", "event.delivery"})


def installed(*, media: tuple[Database, StoragePort] | None = None) -> dict[str, Handler]:
    combined = JOBS | LIFECYCLE | PROJECTIONS
    if len(combined) != len(JOBS) + len(LIFECYCLE) + len(PROJECTIONS):
        raise ValueError("duplicate handler")
    if media is not None:
        db, storage = media
        combined["media.validation.process"] = Handler(
            effect=media_validation_effect, deliver=partial(deliver_validation, db, storage)
        )
        combined["media.orphans.sweep"] = Handler(effect=make_media_orphan_effect(storage))
        combined["media.purge.sweep"] = Handler(effect=make_media_purge_effect(storage))
    return combined


def missing() -> set[str]:
    required = set(PENDING)
    for domain in DOMAINS.values():
        required.update(domain.jobs)
        required.update((domain.deletion, domain.retention))
    for consumers in EVENTS.values():
        required.update(consumers)
    return required - set(installed())
