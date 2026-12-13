"""Host orchestrator connecting the disposable foundation stack to the Android emulator."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from uuid import uuid4

import psycopg

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.security.context import Actor  # noqa: E402

from .fixture_app import FOUNDATION_OPERATION  # noqa: E402
from .stack import (  # noqa: E402
    FoundationStack,
    foundation_stack,
    verify_pooled_isolation,
)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


async def wait_for_effects(
    admin: psycopg.Connection[tuple[object, ...]], expected_count: int, timeout: float = 20.0
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        done = admin.execute("SELECT count(*) FROM infra.jobs WHERE state='done'").fetchone()
        effects = admin.execute("SELECT count(*) FROM public.foundation_effects").fetchone()
        receipts = admin.execute("SELECT count(*) FROM infra.handler_receipts").fetchone()
        if (
            done == (expected_count,)
            and effects == (expected_count,)
            and receipts == (expected_count,)
        ):
            return
        await asyncio.sleep(0.1)
    raise AssertionError("timed out waiting for worker delivery and receipts")


async def verify_foundation_db_state(
    admin: psycopg.Connection[tuple[object, ...]],
    actor_a: Actor,
    expected_records: int,
    *,
    expect_replay_conflict: bool = True,
) -> None:
    """Assert single logical effect, single receipt, rollback safety, and RLS isolation."""
    await wait_for_effects(admin, expected_records)
    records = admin.execute(
        "SELECT actor_id, count(*) FROM public.foundation_records GROUP BY actor_id"
    ).fetchall()
    _require(records == [(actor_a.subject, expected_records)], f"unexpected records: {records}")

    outbox = admin.execute("SELECT count(*) FROM infra.outbox_events").fetchone()
    jobs = admin.execute("SELECT state, count(*) FROM infra.jobs GROUP BY state").fetchall()
    effects = admin.execute("SELECT count(*) FROM public.foundation_effects").fetchone()
    receipts = admin.execute("SELECT count(*) FROM infra.handler_receipts").fetchone()
    _require(outbox == (expected_records,), f"unexpected outbox count: {outbox}")
    _require(jobs == [("done", expected_records)], f"unexpected job states: {jobs}")
    _require(effects == (expected_records,), f"unexpected effects count: {effects}")
    _require(receipts == (expected_records,), f"unexpected receipts count: {receipts}")

    outcomes = {
        row[0]: row[1]
        for row in admin.execute(
            "SELECT outcome, count(*) FROM infra.audit_events WHERE operation=%s GROUP BY outcome",
            (FOUNDATION_OPERATION,),
        ).fetchall()
    }
    if expect_replay_conflict:
        _require(
            outcomes == {"applied": expected_records, "replayed": 1, "conflict": 1},
            f"unexpected audit outcomes: {outcomes}",
        )
    else:
        _require(
            outcomes == {"applied": expected_records},
            f"unexpected audit outcomes: {outcomes}",
        )

    rollback_audits = admin.execute(
        "SELECT count(*) FROM infra.audit_events WHERE operation='foundation.rollback'"
    ).fetchone()
    _require(rollback_audits == (0,), f"unexpected rollback audit count: {rollback_audits}")
    await verify_pooled_isolation(admin)


async def _run_session(workdir: Path) -> None:
    actor_a = Actor(uuid4())
    actor_b = Actor(uuid4())
    op_drop = uuid4()
    op_queue = uuid4()
    op_rollback = uuid4()
    op_safety = uuid4()

    async with foundation_stack(run_matrix=True, start_workers=True) as stack:
        stack.arm_drop_after_commit()
        ready_payload = {
            "asgi1_port": stack.asgi1_port,
            "asgi2_port": stack.asgi2_port,
            "cert_der_b64": stack.tls.cert_der_b64,
            "token_a": stack.issue_token(actor_a),
            "token_b": stack.issue_token(actor_b),
            "op_drop": str(op_drop),
            "op_queue": str(op_queue),
            "op_rollback": str(op_rollback),
            "op_safety": str(op_safety),
        }
        (workdir / "ready.json").write_text(json.dumps(ready_payload), encoding="utf-8")

        outage_done = False
        finish_req = workdir / "finish.req"
        outage_req = workdir / "outage.req"
        abort_req = workdir / "abort.req"

        while not finish_req.exists():
            if abort_req.exists():
                raise RuntimeError("emulator harness aborted")
            if outage_req.exists() and not outage_done:
                await _trigger_outage(stack)
                (workdir / "outage.ack").touch()
                outage_done = True
            await asyncio.sleep(0.1)

        await verify_foundation_db_state(stack.admin, actor_a, expected_records=2)
        safety_rows = stack.admin.execute(
            "SELECT count(*) FROM infra.safety_limit_buckets WHERE operation='safety.revoke'"
        ).fetchone()
        _require(safety_rows == (1,), f"unexpected safety rows: {safety_rows}")
        (workdir / "finish.ok").touch()


async def _trigger_outage(stack: FoundationStack) -> None:
    if stack._workers:
        stack._workers[0].kill()
    stack.spawn_worker()
    stack.stop_redis()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", type=Path, required=True)
    args = parser.parse_args()
    with asyncio.Runner(
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None
    ) as runner:
        runner.run(_run_session(args.workdir))


if __name__ == "__main__":
    main()
