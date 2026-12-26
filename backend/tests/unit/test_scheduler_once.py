from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.jobs import __main__ as jobs_main


def _fake_db() -> MagicMock:
    db = MagicMock()
    db.engine = MagicMock()
    db.engine.dispose = AsyncMock()
    return db


@pytest.mark.asyncio
async def test_scheduler_once_runs_sweeps_and_skips_retention_off_hour(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _fake_db()
    monkeypatch.delenv("RUN_RETENTION_SWEEP", raising=False)
    fake_now = datetime(2026, 12, 26, 11, 15, tzinfo=UTC)

    with (
        patch.object(jobs_main, "validate_worker_readiness", return_value=None),
        patch.object(jobs_main, "Database", return_value=db),
        patch.object(jobs_main, "missing", return_value=set()),
        patch.object(jobs_main, "schedule", new_callable=AsyncMock, return_value=0) as sch,
        patch.object(jobs_main, "cleanup", new_callable=AsyncMock) as cln,
        patch.object(jobs_main, "_purge_expired_identity", new_callable=AsyncMock) as pi,
        patch.object(jobs_main, "_purge_expired_sessions", new_callable=AsyncMock) as ps,
        patch.object(jobs_main, "process_due_boundaries_tick", new_callable=AsyncMock) as pb,
        patch.object(jobs_main, "settle_due_reviews", new_callable=AsyncMock) as sr,
        patch.object(jobs_main, "reconcile_due_log_attempts", new_callable=AsyncMock) as rl,
        patch.object(jobs_main, "run_challenge_list_cleanup", new_callable=AsyncMock) as rc,
        patch.object(jobs_main, "check_overdue_disputes", new_callable=AsyncMock) as cd,
        patch.object(jobs_main, "close_due_weeks", new_callable=AsyncMock) as cw,
        patch.object(jobs_main, "_run_retention_tick", new_callable=AsyncMock) as rt,
        patch.object(jobs_main, "datetime") as dt_mock,
    ):
        dt_mock.now.return_value = fake_now
        await jobs_main.serve("scheduler", once=True)

    sch.assert_awaited_once_with(db)
    cln.assert_awaited_once_with(db)
    pi.assert_awaited_once_with(db)
    ps.assert_awaited_once_with(db)
    pb.assert_awaited_once_with(db)
    sr.assert_awaited_once_with(db)
    rl.assert_awaited_once_with(db)
    rc.assert_awaited_once_with(db)
    cd.assert_awaited_once_with(db)
    cw.assert_awaited_once_with(db)
    rt.assert_not_awaited()
    db.engine.dispose.assert_awaited_once()


@pytest.mark.asyncio
async def test_scheduler_once_runs_retention_at_minute_zero_or_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _fake_db()
    monkeypatch.setenv("RUN_RETENTION_SWEEP", "true")

    with (
        patch.object(jobs_main, "validate_worker_readiness", return_value=None),
        patch.object(jobs_main, "Database", return_value=db),
        patch.object(jobs_main, "missing", return_value=set()),
        patch.object(jobs_main, "schedule", new_callable=AsyncMock, return_value=0),
        patch.object(jobs_main, "cleanup", new_callable=AsyncMock),
        patch.object(jobs_main, "_purge_expired_identity", new_callable=AsyncMock),
        patch.object(jobs_main, "_purge_expired_sessions", new_callable=AsyncMock),
        patch.object(jobs_main, "process_due_boundaries_tick", new_callable=AsyncMock),
        patch.object(jobs_main, "settle_due_reviews", new_callable=AsyncMock),
        patch.object(jobs_main, "reconcile_due_log_attempts", new_callable=AsyncMock),
        patch.object(jobs_main, "run_challenge_list_cleanup", new_callable=AsyncMock),
        patch.object(jobs_main, "check_overdue_disputes", new_callable=AsyncMock),
        patch.object(jobs_main, "close_due_weeks", new_callable=AsyncMock),
        patch.object(jobs_main, "_run_retention_tick", new_callable=AsyncMock) as rt,
    ):
        await jobs_main.serve("scheduler", once=True)

    rt.assert_awaited_once_with(db)
    db.engine.dispose.assert_awaited_once()


@pytest.mark.asyncio
async def test_scheduler_once_propagates_failure_and_disposes() -> None:
    db = _fake_db()
    with (
        patch.object(jobs_main, "validate_worker_readiness", return_value=None),
        patch.object(jobs_main, "Database", return_value=db),
        patch.object(jobs_main, "missing", return_value=set()),
        patch.object(jobs_main, "schedule", new_callable=AsyncMock, side_effect=RuntimeError("db")),
    ):
        with pytest.raises(RuntimeError, match="db"):
            await jobs_main.serve("scheduler", once=True)

    db.engine.dispose.assert_awaited_once()
