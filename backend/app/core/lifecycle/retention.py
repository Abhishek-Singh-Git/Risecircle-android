"""S63 chunked retention sweep runner recording retention_runs & purge_receipts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def run_retention_sweep(
    session: AsyncSession,
    *,
    kind: str = "all",
    now: datetime | None = None,
    batch_size: int = 500,
) -> dict[str, int]:
    """Execute bounded chunked purges per D21 while preserving XP/badges & open disputes."""
    ts = now or datetime.now(UTC)
    run_id = uuid4()
    await session.execute(text("SELECT set_config('rise.scope', 'worker:retention', true)"))
    await session.execute(
        text(
            "INSERT INTO infra.retention_runs "
            "(id, kind, horizon_hours, status, deleted_count, started_at) "
            "VALUES (:id, :kind, 0, 'running', 0, :ts)"
        ),
        {"id": run_id, "kind": kind, "ts": ts},
    )

    targets: list[tuple[str, str, datetime]] = [
        ("identity.otp_challenges", "purge", ts - timedelta(hours=24)),
        ("identity.principals", "purge", ts - timedelta(hours=24)),
        ("usage.usage_days", "purge", ts),
        ("notifications.inbox_items", "purge", ts - timedelta(days=30)),
        ("chat.messages", "purge", ts - timedelta(days=90)),
        ("challenges.challenges", "purge", ts - timedelta(days=180)),
        ("infra.audit_events", "purge", ts - timedelta(days=180)),
    ]

    counts: dict[str, int] = {}
    total_deleted = 0
    for store_name, disposition, cutoff in targets:
        if kind not in ("all", store_name):
            continue
        purged = 0
        while True:
            rc = int(
                (
                    await session.execute(
                        text("SELECT infra.purge_expired_chunk(:kind, :cutoff, :lim)"),
                        {"kind": store_name, "cutoff": cutoff, "lim": batch_size},
                    )
                ).scalar_one()
            )
            purged += rc
            if rc < batch_size:
                break
        counts[store_name] = purged
        total_deleted += purged
        await session.execute(
            text(
                "INSERT INTO infra.purge_receipts "
                "(id, run_id, store_name, disposition, purged_count, recorded_at) "
                "VALUES (:id, :rid, :sn, :disp, :cnt, :ts)"
            ),
            {
                "id": uuid4(),
                "rid": run_id,
                "sn": store_name,
                "disp": disposition,
                "cnt": purged,
                "ts": ts,
            },
        )

    await session.execute(
        text(
            "UPDATE infra.retention_runs "
            "SET status = 'completed', deleted_count = :tot, finished_at = :ts "
            "WHERE id = :rid"
        ),
        {"tot": total_deleted, "ts": ts, "rid": run_id},
    )
    return counts
