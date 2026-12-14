"""Session revocation listener to immediately unbind device push tokens."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text

from app.core.db.runtime import Database
from app.domains.sessions.events import register_invalidation_handler


async def _unbind_on_session_invalidation(
    principal_id: UUID,
    session_id: UUID,
    reason: str,
) -> None:
    del principal_id, reason
    db = Database("worker")
    try:
        async with db.transaction() as session:
            await session.execute(
                text("SELECT devices.unbind_session(:p_session)"),
                {"p_session": session_id},
            )
    finally:
        await db.engine.dispose()


def register_device_invalidation_handler() -> None:
    register_invalidation_handler("devices.unbind", _unbind_on_session_invalidation)
