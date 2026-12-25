from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.runtime import Database
from app.core.http.pagination import decode_page_cursor, encode_page_cursor
from app.core.security.context import Actor
from app.domains.chat import service as chat_service
from app.domains.consent import service as consent_service
from app.domains.interventions import service as interventions_service
from app.domains.notifications import service as notif_service
from app.domains.partners import service as partners_service


def _fake_scoped(
    session: AsyncSession,
) -> Callable[..., AbstractAsyncContextManager[AsyncSession]]:
    @asynccontextmanager
    async def _cm(*_args: object, **_kwargs: object) -> AsyncIterator[AsyncSession]:
        yield session

    return _cm


def _rows(items: list[object]) -> MagicMock:
    res = MagicMock()
    res.all.return_value = items
    res.scalar_one.return_value = True
    return res


def test_cursor_codec_roundtrip_and_validation() -> None:
    now = datetime(2026, 12, 25, 8, 30, tzinfo=UTC)
    item_id = uuid4()
    token = encode_page_cursor(now, item_id)
    dec_ts, dec_id = decode_page_cursor(token)
    assert dec_ts == now and dec_id == item_id

    for bad in ("", "not-base64!!!", "e30", "x" * 257):
        with pytest.raises(HTTPException) as exc:
            decode_page_cursor(bad)
        assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_chat_list_messages_cursor_pagination() -> None:
    actor = Actor(uuid4())
    circle_id = uuid4()
    now = datetime.now(UTC)
    msg1 = SimpleNamespace(
        id=uuid4(),
        circle_id=circle_id,
        sender_id=uuid4(),
        sender_display_name="A",
        body="newer",
        version=1,
        heart_count=0,
        clap_count=0,
        thumbs_up_count=0,
        my_reaction=None,
        created_at=now,
    )
    msg2 = SimpleNamespace(
        id=uuid4(),
        circle_id=circle_id,
        sender_id=uuid4(),
        sender_display_name="B",
        body="older",
        version=1,
        heart_count=1,
        clap_count=0,
        thumbs_up_count=0,
        my_reaction="heart",
        created_at=now - timedelta(minutes=1),
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [_rows([]), _rows([msg1, msg2])]
    db = MagicMock(spec=Database)
    with patch("app.domains.chat.service.scoped", _fake_scoped(session)):
        page = await chat_service.list_messages(db, actor=actor, circle_id=circle_id, limit=1)
    assert len(page.items) == 1
    assert page.items[0].id == msg1.id
    assert page.next_cursor is not None
    ts, bid = decode_page_cursor(page.next_cursor)
    assert ts == msg1.created_at and bid == msg1.id


@pytest.mark.asyncio
async def test_inbox_pagination_and_event_id() -> None:
    actor = Actor(uuid4())
    now = datetime.now(UTC)
    ev1, ev2 = uuid4(), uuid4()
    r1 = SimpleNamespace(
        id=uuid4(),
        event_id=ev1,
        category="chat",
        target_kind="circle",
        target_id=uuid4(),
        summary="New message",
        created_at=now,
        expires_at=now + timedelta(days=30),
        read_at=None,
    )
    r2 = SimpleNamespace(
        id=uuid4(),
        event_id=ev2,
        category="challenges",
        target_kind="attempt",
        target_id=uuid4(),
        summary="Invite",
        created_at=now - timedelta(seconds=10),
        expires_at=now + timedelta(days=30),
        read_at=None,
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute.return_value = _rows([r1, r2])
    db = MagicMock(spec=Database)
    with patch("app.domains.notifications.service.scoped", _fake_scoped(session)):
        page = await notif_service.list_inbox(db, actor=actor, limit=1)
    assert len(page.items) == 1
    assert page.items[0].event_id == ev1
    assert page.next_cursor is not None


@pytest.mark.asyncio
async def test_availability_hidden_apps_rules_and_episodes_reads() -> None:
    actor = Actor(uuid4())
    circle_id = uuid4()
    today = date(2026, 12, 25)
    now = datetime.now(UTC)
    db = MagicMock(spec=Database)

    # Own availability GET + invalid circle_id rejection
    session = AsyncMock(spec=AsyncSession)
    session.execute.return_value = _rows(
        [SimpleNamespace(circle_id=circle_id, local_date=today, available=True)]
    )
    with patch("app.domains.partners.service.scoped", _fake_scoped(session)):
        avail = await partners_service.list_availability(
            db, actor=actor, circle_id=str(circle_id), local_date=today
        )
        assert len(avail.items) == 1 and avail.items[0].available is True
        with pytest.raises(HTTPException) as bad:
            await partners_service.list_availability(db, actor=actor, circle_id="not-a-uuid")
        assert bad.value.status_code == 422

    # Hidden apps GET
    session.execute.return_value = _rows([SimpleNamespace(package_name="com.example.hidden")])
    with patch("app.domains.consent.service.scoped", _fake_scoped(session)):
        hidden = await consent_service.get_hidden_apps(db, actor=actor)
    assert hidden.packages == ["com.example.hidden"]

    # Budgets GET
    session.execute.return_value = _rows(
        [SimpleNamespace(app_package="com.example.video", daily_budget_minutes=45, enabled=True)]
    )
    with patch("app.domains.interventions.service.scoped", _fake_scoped(session)):
        rules = await interventions_service.get_intervention_rules(db, actor=actor)
    assert len(rules.rules) == 1 and rules.rules[0].daily_budget_minutes == 45

    # Episodes GET (own only, active filter)
    ep_id = uuid4()
    session.execute.return_value = _rows(
        [
            SimpleNamespace(
                id=ep_id,
                app_package="com.example.video",
                local_date=today,
                highest_stage=2,
                last_revision=3,
                dismissed_at=None,
                last_effect_at=now,
                created_at=now,
            )
        ]
    )
    with patch("app.domains.interventions.service.scoped", _fake_scoped(session)):
        eps = await interventions_service.list_episodes(
            db, actor=actor, include_dismissed=False, limit=10
        )
    assert len(eps.items) == 1 and eps.items[0].episode_id == ep_id
    assert "dismissed_at IS NULL" in str(session.execute.await_args.args[0])
