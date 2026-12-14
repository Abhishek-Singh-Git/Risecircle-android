"""Outbox worker for push hint delivery, policy recheck, and token invalidation."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.fcm.port import (
    FcmHint,
    FcmPort,
    FcmStatus,
    FcmTransientError,
    build_fcm_adapter,
)
from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.domains.devices.security import decrypt_token
from app.domains.notifications.registry import is_quiet_hours, resolve_targets

_PUSH_TTL_SECONDS = 900
_MAX_ATTEMPTS = 5


async def push_delivery_effect(session: AsyncSession, event: Event) -> None:
    """Resolve eligible push targets and enqueue idempotent per-installation attempts."""
    targets = await resolve_targets(session, event)
    if not targets:
        return
    now_at = datetime.now(UTC)
    expires_at = now_at + timedelta(seconds=_PUSH_TTL_SECONDS)
    for target in targets:
        if target.actor_id is not None:
            blocked = (
                await session.execute(
                    text("SELECT safety.is_blocked(:p_a, :p_b)"),
                    {"p_a": target.principal_id, "p_b": target.actor_id},
                )
            ).scalar_one()
            if bool(blocked):
                continue

        pref = (
            await session.execute(
                text(
                    "SELECT push_enabled, quiet_hours_enabled, zone "
                    "FROM devices.push_policy_for(:p_user, :p_cat)"
                ),
                {"p_user": target.principal_id, "p_cat": target.category},
            )
        ).first()
        if pref is None or not bool(pref.push_enabled):
            continue
        if bool(pref.quiet_hours_enabled) and is_quiet_hours(str(pref.zone), now_at):
            # Suppress permanently during quiet hours; never redeliver stale pushes later.
            await session.execute(
                text(
                    "SELECT devices.record_suppressed_attempts("
                    ":p_event, :p_user, :p_cat, :p_expires)"
                ),
                {
                    "p_event": event.event_id,
                    "p_user": target.principal_id,
                    "p_cat": target.category,
                    "p_expires": expires_at,
                },
            )
            continue

        await session.execute(
            text("SELECT devices.enqueue_attempts(:p_event, :p_user, :p_cat, :p_expires)"),
            {
                "p_event": event.event_id,
                "p_user": target.principal_id,
                "p_cat": target.category,
                "p_expires": expires_at,
            },
        )


def make_push_deliver(
    fcm_factory: Callable[[], FcmPort] = build_fcm_adapter,
    db_factory: Callable[[], Database] = lambda: Database("worker"),
) -> Callable[[Event], Coroutine[Any, Any, None]]:
    async def _deliver(event: Event) -> None:
        db = db_factory()
        fcm = fcm_factory()
        transient_failure = False
        try:
            async with db.transaction() as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT attempt_id, installation_id, principal_id, category, "
                            "encrypted_token, attempt_count, expires_at, push_enabled, "
                            "quiet_hours_enabled, zone "
                            "FROM devices.claim_pending_attempts(:p_event)"
                        ),
                        {"p_event": event.event_id},
                    )
                ).all()

            now_at = datetime.now(UTC)
            for row in rows:
                remaining_ttl = int((row.expires_at - now_at).total_seconds())
                if remaining_ttl <= 0:
                    await _mark_attempt(
                        db,
                        attempt_id=row.attempt_id,
                        status="failed_permanent",
                        error_code="TTL_EXPIRED",
                        next_attempt_at=None,
                    )
                    continue

                if not bool(row.push_enabled) or (
                    bool(row.quiet_hours_enabled) and is_quiet_hours(str(row.zone), now_at)
                ):
                    await _mark_attempt(
                        db,
                        attempt_id=row.attempt_id,
                        status="suppressed",
                        error_code="POLICY_SUPPRESSED",
                        next_attempt_at=None,
                    )
                    continue

                raw_token = decrypt_token(bytes(row.encrypted_token))
                result = await fcm.send_hint(
                    token=raw_token,
                    hint=FcmHint(event_id=str(event.event_id), category=str(row.category)),
                    ttl_seconds=remaining_ttl,
                )
                if result.status == FcmStatus.SENT:
                    await _mark_attempt(
                        db,
                        attempt_id=row.attempt_id,
                        status="sent",
                        error_code=None,
                        next_attempt_at=None,
                    )
                elif result.status == FcmStatus.UNREGISTERED:
                    await _handle_unregistered(
                        db,
                        attempt_id=row.attempt_id,
                        installation_id=str(row.installation_id),
                        error_code=result.error_code or "UNREGISTERED",
                    )
                elif result.status == FcmStatus.TRANSIENT_ERROR:
                    next_count = int(row.attempt_count) + 1
                    if next_count >= _MAX_ATTEMPTS:
                        await _mark_attempt(
                            db,
                            attempt_id=row.attempt_id,
                            status="failed_permanent",
                            error_code=result.error_code or "MAX_RETRIES",
                            next_attempt_at=None,
                        )
                    else:
                        backoff = min(60, 2**next_count)
                        await _mark_attempt(
                            db,
                            attempt_id=row.attempt_id,
                            status="failed_transient",
                            error_code=result.error_code or "TRANSIENT",
                            next_attempt_at=datetime.now(UTC) + timedelta(seconds=backoff),
                        )
                        transient_failure = True
                else:
                    await _mark_attempt(
                        db,
                        attempt_id=row.attempt_id,
                        status="failed_permanent",
                        error_code=result.error_code or "PERMANENT",
                        next_attempt_at=None,
                    )
        finally:
            await db.engine.dispose()

        if transient_failure:
            raise FcmTransientError("transient fcm delivery failure")

    return _deliver


async def _mark_attempt(
    db: Database,
    *,
    attempt_id: Any,
    status: str,
    error_code: str | None,
    next_attempt_at: datetime | None,
) -> None:
    async with db.transaction() as session:
        await session.execute(
            text("SELECT devices.update_attempt_status(:p_id, :p_status, :p_err, :p_next)"),
            {
                "p_id": attempt_id,
                "p_status": status,
                "p_err": error_code,
                "p_next": next_attempt_at,
            },
        )


async def _handle_unregistered(
    db: Database,
    *,
    attempt_id: Any,
    installation_id: str,
    error_code: str,
) -> None:
    async with db.transaction() as session:
        await session.execute(
            text("SELECT devices.update_attempt_status(:p_id, 'failed_permanent', :p_err, NULL)"),
            {"p_id": attempt_id, "p_err": error_code},
        )
        await session.execute(
            text("SELECT devices.invalidate_installation(:p_inst)"),
            {"p_inst": installation_id},
        )


# Keep uuid4 imported for future attempt tracing if needed.
_ = uuid4
