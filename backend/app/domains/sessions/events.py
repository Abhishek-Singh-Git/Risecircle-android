"""Registered channel invalidation handlers for session revocation."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID

InvalidationHandler = Callable[[UUID, UUID, str], Awaitable[None]]
_HANDLERS: dict[str, InvalidationHandler] = {}


def register_invalidation_handler(name: str, handler: InvalidationHandler) -> None:
    if not name or not name.strip():
        raise ValueError("invalid handler name")
    _HANDLERS[name] = handler


def unregister_invalidation_handler(name: str) -> None:
    _HANDLERS.pop(name, None)


def registered_handlers() -> dict[str, InvalidationHandler]:
    return dict(_HANDLERS)


async def dispatch_session_invalidation(
    principal_id: UUID,
    session_id: UUID,
    reason: str,
) -> None:
    for handler in list(_HANDLERS.values()):
        await handler(principal_id, session_id, reason)
