from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage import InMemoryStorageAdapter
from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.jobs.challenge_cleanup.processor import challenge_cleanup_effect
from app.jobs.credit_rebuild.processor import credit_rebuild_effect
from app.jobs.daily_scores.processor import daily_scores_effect
from app.jobs.disputes.processor import dispute_escalate_effect
from app.jobs.log_evaluation.processor import log_evaluation_effect
from app.jobs.orphans.processor import make_media_orphan_effect
from app.jobs.purge.processor import make_media_purge_effect
from app.jobs.registry import installed
from app.jobs.review_deadlines.processor import review_due_effect
from app.jobs.week_close.processor import week_close_effect


def _event(
    kind: str, *, resource_id: object | None = None, occurred_at: datetime | None = None
) -> Event:
    rid = resource_id or uuid4()
    return Event(
        event_id=uuid4(),
        stream=uuid4(),
        seq=1,
        kind=kind,
        resource_id=rid,  # type: ignore[arg-type]
        version=1,
        occurred_at=occurred_at or datetime.now(UTC),
    )


def _scalar_result(value: object) -> MagicMock:
    res = MagicMock()
    res.scalar_one.return_value = value
    res.first.return_value = None
    res.all.return_value = []
    return res


def _rows_result(rows: list[object]) -> MagicMock:
    res = MagicMock()
    res.first.return_value = rows[0] if rows else None
    res.all.return_value = rows
    return res


@pytest.mark.asyncio
async def test_review_due_effect_skips_early_and_is_duplicate_safe() -> None:
    now = datetime.now(UTC)
    ev = _event("challenges.review.due", occurred_at=now + timedelta(hours=12))
    session = AsyncMock(spec=AsyncSession)
    # First run: submission not due yet -> 0 rows
    session.execute.side_effect = [_scalar_result("ok"), _scalar_result(now), _rows_result([])]
    with patch(
        "app.jobs.review_deadlines.processor.settle_attempt_result", new_callable=AsyncMock
    ) as settle:
        await review_due_effect(session, ev)
        settle.assert_not_awaited()

    # Second run: due row found -> settles once
    attempt_id = uuid4()
    due_row = SimpleNamespace(
        attempt_id=attempt_id,
        state="waiting_review",
        version=2,
        review_due_at=now - timedelta(minutes=1),
    )
    session.execute.side_effect = [
        _scalar_result("ok"),
        _scalar_result(now),
        _rows_result([due_row]),
    ]
    with patch(
        "app.jobs.review_deadlines.processor.settle_attempt_result", new_callable=AsyncMock
    ) as settle:
        await review_due_effect(session, ev)
        assert settle.await_count == 1
        assert settle.call_args.kwargs["outcome"] == "unreviewed_pass"

    # Duplicate replay after settlement: query returns empty -> no-op
    session.execute.side_effect = [_scalar_result("ok"), _scalar_result(now), _rows_result([])]
    with patch(
        "app.jobs.review_deadlines.processor.settle_attempt_result", new_callable=AsyncMock
    ) as settle:
        await review_due_effect(session, ev)
        settle.assert_not_awaited()


@pytest.mark.asyncio
async def test_challenge_cleanup_effect_archives_idempotently() -> None:
    ev = _event("challenges.list.cleanup")
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        _scalar_result("ok"),
        _rows_result([SimpleNamespace(id=uuid4())]),
        _scalar_result("ok"),
        _rows_result([]),
    ]
    await challenge_cleanup_effect(session, ev)
    await challenge_cleanup_effect(session, ev)
    assert session.execute.await_count == 4


@pytest.mark.asyncio
async def test_log_evaluation_effect_attempt_and_owner_paths() -> None:
    now = datetime.now(UTC)
    attempt_id = uuid4()
    owner_id = uuid4()
    ev = _event("challenges.logs.evaluate", resource_id=attempt_id)
    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        _scalar_result("ok"),
        _scalar_result(now),
        _rows_result([SimpleNamespace(id=attempt_id, participant_id=owner_id)]),
        _scalar_result("ok"),
        _scalar_result(1),
    ]
    with patch(
        "app.jobs.log_evaluation.processor.evaluate_attempt_logs", new_callable=AsyncMock
    ) as eval_mock:
        await log_evaluation_effect(session, ev)
        assert eval_mock.await_count == 1
        assert eval_mock.call_args.kwargs["attempt_id"] == attempt_id

    # Duplicate via owner path
    session.execute.side_effect = [
        _scalar_result("ok"),
        _scalar_result(now),
        _rows_result([]),
        _scalar_result("ok"),
        _scalar_result(1),
        _rows_result([SimpleNamespace(id=attempt_id)]),
    ]
    with patch(
        "app.jobs.log_evaluation.processor.evaluate_attempt_logs", new_callable=AsyncMock
    ) as eval_mock:
        await log_evaluation_effect(session, ev)
        assert eval_mock.await_count == 1


@pytest.mark.asyncio
async def test_dispute_escalate_effect_never_writes_invalid_status(
    caplog: pytest.LogCaptureFixture,
) -> None:
    now = datetime.now(UTC)
    case_id = uuid4()
    ev = _event("disputes.case.opened", resource_id=case_id, occurred_at=now)
    session = AsyncMock(spec=AsyncSession)

    # Not overdue yet -> no warning, no UPDATE
    session.execute.side_effect = [_scalar_result("ok"), _scalar_result(now), _rows_result([])]
    with caplog.at_level(logging.WARNING):
        await dispute_escalate_effect(session, ev)
    assert "Dispute overdue" not in caplog.text

    # Overdue -> logs warning only, never executes UPDATE
    overdue_row = SimpleNamespace(
        id=case_id, status="open", review_target_at=now - timedelta(hours=1)
    )
    session.execute.side_effect = [
        _scalar_result("ok"),
        _scalar_result(now),
        _rows_result([overdue_row]),
    ]
    with caplog.at_level(logging.WARNING):
        await dispute_escalate_effect(session, ev)
    assert str(case_id) in caplog.text
    for call in session.execute.await_args_list:
        assert "UPDATE" not in str(call.args[0]).upper()


@pytest.mark.asyncio
async def test_credit_rebuild_effect_skips_non_qualifying_and_reconciles() -> None:
    attempt_id = uuid4()
    circle_id = uuid4()
    part_id = uuid4()
    qdate = datetime.now(UTC).date()
    ev = _event("competition.credits.rebuild", resource_id=attempt_id)
    session = AsyncMock(spec=AsyncSession)

    # Unqualified attempt -> no-op
    session.execute.side_effect = [
        _scalar_result("ok"),
        _rows_result(
            [SimpleNamespace(circle_id=circle_id, participant_id=part_id, qualification_date=None)]
        ),
    ]
    with patch("app.jobs.credit_rebuild.processor.reconcile_day", new_callable=AsyncMock) as rec:
        await credit_rebuild_effect(session, ev)
        rec.assert_not_awaited()

    # Qualifying attempt -> calls reconcile_day twice idempotently with same cause_id
    for _ in range(2):
        session.execute.side_effect = [
            _scalar_result("ok"),
            _rows_result(
                [
                    SimpleNamespace(
                        circle_id=circle_id, participant_id=part_id, qualification_date=qdate
                    )
                ]
            ),
        ]
        with patch(
            "app.jobs.credit_rebuild.processor.reconcile_day", new_callable=AsyncMock
        ) as rec:
            await credit_rebuild_effect(session, ev)
            rec.assert_awaited_once()
            assert rec.call_args.kwargs["cause_id"] == ev.event_id


@pytest.mark.asyncio
async def test_daily_scores_effect_uses_bounded_idempotent_update() -> None:
    ev = _event("competition.daily.scores")
    session = AsyncMock(spec=AsyncSession)
    session.execute.return_value = _scalar_result("ok")
    await daily_scores_effect(session, ev)
    await daily_scores_effect(session, ev)
    sql = str(session.execute.await_args_list[1].args[0])
    assert "LEAST(60, win_points + COALESCE(usage_points, 0))" in sql
    assert "total_points <>" in sql


@pytest.mark.asyncio
async def test_week_close_effect_closes_due_week_once() -> None:
    now = datetime.now(UTC)
    circle_id = uuid4()
    week_start = (now - timedelta(days=10)).date()
    ev = _event("competition.week.close", resource_id=circle_id, occurred_at=now)
    session = AsyncMock(spec=AsyncSession)

    # First call: open due week -> closed
    session.execute.side_effect = [
        _scalar_result("ok"),
        _rows_result([SimpleNamespace(id=uuid4(), circle_id=circle_id, week_start=week_start)]),
    ]
    with patch(
        "app.jobs.week_close.processor.recompute_week_standings", new_callable=AsyncMock
    ) as comp:
        await week_close_effect(session, ev)
        comp.assert_awaited_once()
        assert comp.call_args.kwargs["provisional"] is False

    # Replay: already closed -> 0 rows -> no-op
    session.execute.side_effect = [_scalar_result("ok"), _rows_result([])]
    with patch(
        "app.jobs.week_close.processor.recompute_week_standings", new_callable=AsyncMock
    ) as comp:
        await week_close_effect(session, ev)
        comp.assert_not_awaited()


@pytest.mark.asyncio
async def test_media_orphan_and_purge_effects_bound_and_unbound() -> None:
    storage = InMemoryStorageAdapter()
    db = MagicMock(spec=Database)
    handlers = installed(media=(db, storage))
    orphan_handler = handlers["media.orphans.sweep"]
    purge_handler = handlers["media.purge.sweep"]

    now = datetime.now(UTC)
    intent_id = uuid4()
    key = f"quarantine/u/a/{intent_id}"
    storage.put_sanitized_bytes(key=key, data=b"raw", content_type="image/jpeg")

    session = AsyncMock(spec=AsyncSession)
    session.execute.side_effect = [
        _scalar_result("ok"),
        _rows_result([SimpleNamespace(id=intent_id, object_key=key)]),
        _scalar_result("ok"),
        _scalar_result("ok"),
        _scalar_result("ok"),
        _rows_result([]),
    ]
    await orphan_handler.effect(session, _event("media.orphans.sweep", occurred_at=now))
    await orphan_handler.effect(session, _event("media.orphans.sweep", occurred_at=now))
    assert storage.head_object(key=key) is None

    skey = f"sanitized/u/a/{intent_id}"
    storage.put_sanitized_bytes(key=skey, data=b"clean", content_type="image/jpeg")
    receipt_id = uuid4()
    session.execute.side_effect = [
        _scalar_result("ok"),
        _rows_result([SimpleNamespace(id=receipt_id, sanitized_key=skey)]),
        _scalar_result("ok"),
        _rows_result([]),
        _scalar_result("ok"),
        _rows_result([]),
        _rows_result([]),
    ]
    await purge_handler.effect(session, _event("media.purge.sweep", occurred_at=now))
    await purge_handler.effect(session, _event("media.purge.sweep", occurred_at=now))
    assert storage.head_object(key=skey) is None

    # Unbound fallback logs safely without raising
    await make_media_orphan_effect(None)(session, _event("media.orphans.sweep"))
    await make_media_purge_effect(None)(session, _event("media.purge.sweep"))
