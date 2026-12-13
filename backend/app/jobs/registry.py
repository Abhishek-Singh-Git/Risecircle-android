from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event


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


DOMAINS: dict[str, Domain] = {}
EVENTS: dict[str, tuple[str, ...]] = {}
JOBS: dict[str, Handler] = {}
LIFECYCLE: dict[str, Handler] = {}
PROJECTIONS: dict[str, Handler] = {}
PENDING = frozenset(
    {"lifecycle.deletion", "lifecycle.retention", "projection.repair", "event.delivery"}
)


def installed() -> dict[str, Handler]:
    combined = JOBS | LIFECYCLE | PROJECTIONS
    if len(combined) != len(JOBS) + len(LIFECYCLE) + len(PROJECTIONS):
        raise ValueError("duplicate handler")
    return combined


def missing() -> set[str]:
    required = set(PENDING)
    for domain in DOMAINS.values():
        required.update(domain.jobs)
        required.update((domain.deletion, domain.retention))
    for consumers in EVENTS.values():
        required.update(consumers)
    return required - set(installed())
