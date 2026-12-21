"""OTP email worker: generates a fresh code and stamps its digest before delivery."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.mail.port import MailPort, build_mail_adapter
from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.domains.identity.security import generate_otp, otp_digest, otp_key


async def otp_effect(session: AsyncSession, event: Event) -> None:
    """No-op guarded effect; handler_receipts records completion atomically."""
    del session, event


def make_otp_deliver(
    mail_factory: Callable[[], MailPort] = build_mail_adapter,
    db_factory: Callable[[], Database] = lambda: Database("worker"),
) -> Callable[[Event], Coroutine[Any, Any, None]]:
    async def _deliver(event: Event) -> None:
        code = generate_otp()
        digest = otp_digest(otp_key(), "register_verify", event.stream, event.version, code)
        db = db_factory()
        try:
            async with db.transaction() as session:
                row = (
                    await session.execute(
                        text(
                            "SELECT accepted, email_normalized FROM "
                            "identity.stamp_otp_digest(:principal,:purpose,:generation,:digest)"
                        ),
                        {
                            "principal": event.stream,
                            "purpose": "register_verify",
                            "generation": event.version,
                            "digest": digest,
                        },
                    )
                ).one()
        finally:
            await db.engine.dispose()
        if not row.accepted or not row.email_normalized:
            # Stale generation or already consumed/expired challenge; skip delivery.
            return
        mail = mail_factory()
        await mail.send_otp(str(row.email_normalized), code, "register_verify")

    return _deliver


def make_reset_otp_deliver(
    mail_factory: Callable[[], MailPort] = build_mail_adapter,
    db_factory: Callable[[], Database] = lambda: Database("worker"),
) -> Callable[[Event], Coroutine[Any, Any, None]]:
    async def _deliver(event: Event) -> None:
        code = generate_otp()
        digest = otp_digest(otp_key(), "password_reset", event.resource_id, event.version, code)
        db = db_factory()
        try:
            async with db.transaction() as session:
                row = (
                    await session.execute(
                        text(
                            "SELECT accepted, email_normalized FROM "
                            "identity.stamp_reset_otp_digest(:principal,:generation,:digest)"
                        ),
                        {
                            "principal": event.resource_id,
                            "generation": event.version,
                            "digest": digest,
                        },
                    )
                ).one()
        finally:
            await db.engine.dispose()
        if not row.accepted or not row.email_normalized:
            return
        mail = mail_factory()
        await mail.send_otp(str(row.email_normalized), code, "password_reset")

    return _deliver


def make_deletion_otp_deliver(
    mail_factory: Callable[[], MailPort] = build_mail_adapter,
    db_factory: Callable[[], Database] = lambda: Database("worker"),
) -> Callable[[Event], Coroutine[Any, Any, None]]:
    async def _deliver(event: Event) -> None:
        code = generate_otp()
        digest = otp_digest(otp_key(), "account_deletion", event.resource_id, event.version, code)
        db = db_factory()
        try:
            async with db.transaction() as session:
                row = (
                    await session.execute(
                        text(
                            "SELECT accepted, email_normalized FROM "
                            "identity.stamp_deletion_otp_digest(:principal,:generation,:digest)"
                        ),
                        {
                            "principal": event.resource_id,
                            "generation": event.version,
                            "digest": digest,
                        },
                    )
                ).one()
        finally:
            await db.engine.dispose()
        if not row.accepted or not row.email_normalized:
            return
        mail = mail_factory()
        await mail.send_otp(str(row.email_normalized), code, "account_deletion")

    return _deliver
