from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox.events import Event
from app.domains.challenges.service import register_challenge_notifications
from app.domains.notifications import registry
from app.domains.support.service import register_support_safety


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["challenges.invited", "support.action.sent"])
async def test_worker_scoped_reads(kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry, "_AUDIENCE_RESOLVERS", {})
    register_challenge_notifications()
    register_support_safety()
    session = AsyncMock(spec=AsyncSession)
    session.scalar.return_value = "prior"
    result = MagicMock()
    result.first.return_value = None
    result.all.return_value = []
    session.execute.return_value = result
    event = Event(
        event_id=uuid4(),
        stream=uuid4(),
        seq=1,
        kind=kind,
        resource_id=uuid4(),
        version=1,
        occurred_at=datetime.now(UTC),
    )
    assert await registry.resolve_targets(session, event) == []
    calls = session.execute.await_args_list
    assert len(calls) == 3
    assert "worker:notifications" in str(calls[0].args[0])
    assert calls[2].args[1] == {"prior": "prior"}
    session.reset_mock()
    session.scalar.return_value = None
    assert await registry.resolve_targets(session, event) == []
    assert session.execute.await_count == 1
    assert "set_config" not in str(session.execute.await_args_list[0].args[0])
