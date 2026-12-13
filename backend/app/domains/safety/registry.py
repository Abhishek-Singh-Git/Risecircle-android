"""Fail-closed target resolver, UGC policy, and block-cleanup registries."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class ResolvedTarget:
    kind: str
    target_id: UUID
    owner_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class UgcPolicy:
    kind: str
    require_terms: bool = True
    require_unblocked_peer: bool = True
    report_kind: str = ""


type TargetResolver = Callable[[AsyncSession, UUID, UUID], Awaitable[ResolvedTarget | None]]
type BlockCleanupHook = Callable[[AsyncSession, UUID, UUID], Awaitable[None]]


class UnregisteredPolicyError(PermissionError):
    """Raised when a UGC kind or report target kind is not registered."""


class TermsRequiredError(PermissionError):
    """Raised when an actor has not accepted terms before creating UGC."""


class TargetNotVisibleError(LookupError):
    """Raised when a report target is unknown or not visible to the reporter."""


_TARGET_RESOLVERS: dict[str, TargetResolver] = {}
_UGC_POLICIES: dict[str, UgcPolicy] = {}
_BLOCK_CLEANUP_HOOKS: list[BlockCleanupHook] = []


def register_target_resolver(kind: str, resolver: TargetResolver) -> None:
    _TARGET_RESOLVERS[kind] = resolver


def clear_target_resolvers() -> None:
    _TARGET_RESOLVERS.clear()


def register_ugc_policy(policy: UgcPolicy) -> None:
    if not policy.report_kind:
        raise ValueError("UGC policy must declare report_kind")
    _UGC_POLICIES[policy.kind] = policy


def clear_ugc_policies() -> None:
    _UGC_POLICIES.clear()


def register_block_cleanup_hook(hook: BlockCleanupHook) -> None:
    if hook not in _BLOCK_CLEANUP_HOOKS:
        _BLOCK_CLEANUP_HOOKS.append(hook)


def clear_block_cleanup_hooks() -> None:
    _BLOCK_CLEANUP_HOOKS.clear()


async def resolve_report_target(
    session: AsyncSession,
    reporter_id: UUID,
    kind: str,
    target_id: UUID,
) -> ResolvedTarget:
    resolver = _TARGET_RESOLVERS.get(kind)
    if resolver is None:
        raise UnregisteredPolicyError(f"unregistered report kind: {kind}")
    resolved = await resolver(session, reporter_id, target_id)
    if resolved is None:
        raise TargetNotVisibleError("target not visible")
    return resolved


async def enforce_ugc_policy(
    session: AsyncSession,
    actor_id: UUID,
    kind: str,
    *,
    peer_id: UUID | None = None,
) -> UgcPolicy:
    """Fail closed if UGC kind is unregistered, terms are unaccepted, or parties are blocked."""
    policy = _UGC_POLICIES.get(kind)
    if policy is None:
        raise UnregisteredPolicyError(f"unregistered ugc kind: {kind}")
    if policy.require_terms:
        accepted = (
            await session.execute(
                text("SELECT safety.has_accepted_terms(:p_actor)"),
                {"p_actor": actor_id},
            )
        ).scalar_one()
        if not bool(accepted):
            raise TermsRequiredError("terms_acceptance_required")
    if policy.require_unblocked_peer and peer_id is not None:
        blocked = (
            await session.execute(
                text("SELECT safety.is_blocked(:p_a, :p_b)"),
                {"p_a": actor_id, "p_b": peer_id},
            )
        ).scalar_one()
        if bool(blocked):
            raise PermissionError("blocked_relationship")
    return policy


async def run_block_cleanup_hooks(
    session: AsyncSession,
    blocker_id: UUID,
    blocked_id: UUID,
) -> None:
    for hook in _BLOCK_CLEANUP_HOOKS:
        await hook(session, blocker_id, blocked_id)
