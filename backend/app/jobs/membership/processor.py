"""Idempotent worker handlers and cleanup hook registry for membership exit/disband."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event

type MembershipCleanupHook = Callable[[AsyncSession, Event], Awaitable[None]]

_CLEANUP_HOOKS: list[MembershipCleanupHook] = []


def register_membership_cleanup_hook(hook: MembershipCleanupHook) -> None:
    if hook not in _CLEANUP_HOOKS:
        _CLEANUP_HOOKS.append(hook)


def clear_membership_cleanup_hooks() -> None:
    _CLEANUP_HOOKS.clear()


async def membership_cleanup_effect(session: AsyncSession, event: Event) -> None:
    """Invoke all registered cleanup handlers for revoked membership or disbanded circles."""
    for hook in _CLEANUP_HOOKS:
        await hook(session, event)
    # Keep session non-empty if no downstream hooks are registered yet.
    _ = UUID(str(event.resource_id))
