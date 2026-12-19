"""Live contention, capacity lock, transfer, exit, and disband tests for S19."""

from __future__ import annotations

import asyncio
import secrets
import time
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from testcontainers.core.container import DockerContainer

from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.core.security.jwt import JwtKeySet
from app.jobs.membership.processor import (
    clear_membership_cleanup_hooks,
    register_membership_cleanup_hook,
)
from app.jobs.queue import claim, schedule
from app.jobs.registry import installed
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]


def test_live_membership_serialization(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_live_membership(monkeypatch))


async def _exercise_live_membership(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")

    pg_box = (
        DockerContainer("postgres:17.6-bookworm")
        .with_exposed_ports(5432)
        .with_env("POSTGRES_PASSWORD", pg_secret)
        .with_env("POSTGRES_DB", "rise_test")
    )
    redis_box = (
        DockerContainer("redis:7.4.12-bookworm")
        .with_exposed_ports(6379)
        .with_command(f"redis-server --requirepass {redis_secret}")
    )

    clear_membership_cleanup_hooks()
    cleanup_events: list[str] = []

    async def _cleanup_hook(_s: object, event: Event) -> None:
        cleanup_events.append(event.kind)

    register_membership_cleanup_hook(_cleanup_hook)

    try:
        with pg_box, redis_box:
            pg_port = int(pg_box.get_exposed_port(5432))
            redis_port = int(redis_box.get_exposed_port(6379))
            monkeypatch.setenv("DB_PORT", str(pg_port))
            monkeypatch.setenv("REDIS_PORT", str(redis_port))

            for _ in range(60):
                try:
                    admin = psycopg.connect(
                        host="127.0.0.1",
                        port=pg_port,
                        user="postgres",
                        password=pg_secret,
                        dbname="rise_test",
                        connect_timeout=2,
                        autocommit=True,
                    )
                    break
                except psycopg.OperationalError:
                    time.sleep(0.5)
            else:
                pytest.fail("postgres unavailable")

            alice_id, bob_id, carol_id = uuid4(), uuid4(), uuid4()
            alice_sid, bob_sid, carol_sid = uuid4(), uuid4(), uuid4()

            with admin:
                admin.execute((ROOT / "ops/compose/bootstrap.sql").read_text())
                for role in ("api", "worker", "restricted_admin", "migrator"):
                    pw = secrets.token_hex(32)
                    monkeypatch.setenv("DB_" + role.upper() + "_PASSWORD", pw)
                    admin.execute(
                        sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                            sql.Identifier(role), sql.Literal(pw)
                        )
                    )
                cfg = Config(str(ROOT / "backend/alembic.ini"))
                cfg.set_main_option("script_location", str(ROOT / "backend/migrations"))
                command.upgrade(cfg, "head")
                monkeypatch.delenv("DB_MIGRATOR_PASSWORD")

                for uid, sid, email, name in (
                    (alice_id, alice_sid, "alice-m@example.com", "Alice"),
                    (bob_id, bob_sid, "bob-m@example.com", "Bob"),
                    (carol_id, carol_sid, "carol-m@example.com", "Carol"),
                ):
                    admin.execute(
                        "INSERT INTO identity.principals"
                        "(id, kind, state, created_at, activated_at) "
                        "VALUES (%s, 'user', 'active', now(), now())",
                        (uid,),
                    )
                    admin.execute(
                        "INSERT INTO identity.users("
                        "principal_id, email_normalized, password_hash, display_name, zone, "
                        "adult_confirmed, version, created_at, updated_at"
                        ") VALUES (%s, %s, 'hash', %s, 'UTC', true, 1, now(), now())",
                        (uid, email, name),
                    )
                    admin.execute(
                        "INSERT INTO sessions.sessions("
                        "id, principal_id, family_id, created_at, "
                        "last_seen_at, expires_at, revoked_at"
                        ") VALUES (%s, %s, %s, now(), now(), now() + interval '30 days', NULL)",
                        (sid, uid, uuid4()),
                    )

                keys = JwtKeySet.from_env()
                alice_hdr = {"Authorization": f"Bearer {keys.issue_access(alice_id, alice_sid)[0]}"}
                bob_hdr = {"Authorization": f"Bearer {keys.issue_access(bob_id, bob_sid)[0]}"}
                carol_hdr = {"Authorization": f"Bearer {keys.issue_access(carol_id, carol_sid)[0]}"}

                app = create_app()
                worker_db = Database("worker")
                try:
                    async with (
                        app.router.lifespan_context(app),
                        AsyncClient(
                            transport=ASGITransport(app=app), base_url="http://localhost"
                        ) as cli,
                    ):
                        secret = secrets.token_urlsafe(16)
                        c = await cli.post(
                            "/v1/circles",
                            headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                            json={"name": "Two Slot Club", "capacity": 2, "password": secret},
                        )
                        assert c.status_code == 201
                        cid = c.json()["id"]

                        # Both Bob and Carol request the single remaining slot.
                        rb = await cli.post(
                            "/v1/join-requests",
                            headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                            json={"name": "Two Slot Club", "password": secret},
                        )
                        rc = await cli.post(
                            "/v1/join-requests",
                            headers={**carol_hdr, "Idempotency-Key": str(uuid4())},
                            json={"name": "Two Slot Club", "password": secret},
                        )
                        assert rb.status_code == 201 and rc.status_code == 201
                        req_bob = rb.json()["id"]
                        req_carol = rc.json()["id"]

                        # Non-leader cannot list requests or decide.
                        assert (
                            await cli.get(f"/v1/circles/{cid}/requests", headers=bob_hdr)
                        ).status_code == 404
                        assert (
                            await cli.post(
                                f"/v1/join-requests/{req_bob}/decision",
                                headers={**bob_hdr, "Idempotency-Key": str(uuid4())},
                                json={"decision": "accept"},
                            )
                        ).status_code == 403

                        # Concurrent approvals for last slot: exactly 1 wins (200), 1 loses (409).
                        res_b, res_c = await asyncio.gather(
                            cli.post(
                                f"/v1/join-requests/{req_bob}/decision",
                                headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                                json={"decision": "accept"},
                            ),
                            cli.post(
                                f"/v1/join-requests/{req_carol}/decision",
                                headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                                json={"decision": "accept"},
                            ),
                        )
                        statuses = sorted([res_b.status_code, res_c.status_code])
                        assert statuses == [200, 409]
                        winner_id = bob_id if res_b.status_code == 200 else carol_id
                        winner_hdr = bob_hdr if res_b.status_code == 200 else carol_hdr
                        loser_hdr = carol_hdr if winner_id == bob_id else bob_hdr

                        members = await cli.get(f"/v1/circles/{cid}/members", headers=alice_hdr)
                        assert len(members.json()["items"]) == 2
                        assert (
                            await cli.get(f"/v1/circles/{cid}/members", headers=loser_hdr)
                        ).status_code == 404

                        # Owner cannot leave until transfer or disband.
                        assert (
                            await cli.post(
                                f"/v1/circles/{cid}/leave",
                                headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                            )
                        ).status_code == 409

                        # Transfer offer to winner; loser cannot accept (403); winner accepts.
                        off = await cli.post(
                            f"/v1/circles/{cid}/transfer",
                            headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                            json={"successor_id": str(winner_id)},
                        )
                        assert off.status_code == 201
                        offer_id = off.json()["id"]

                        assert (
                            await cli.post(
                                f"/v1/transfers/{offer_id}/accept",
                                headers={**loser_hdr, "Idempotency-Key": str(uuid4())},
                            )
                        ).status_code == 403

                        mine = await cli.get("/v1/me/transfers", headers=winner_hdr)
                        assert [t["id"] for t in mine.json()["items"]] == [offer_id]

                        acc = await cli.post(
                            f"/v1/transfers/{offer_id}/accept",
                            headers={**winner_hdr, "Idempotency-Key": str(uuid4())},
                        )
                        assert acc.status_code == 200

                        # Now winner is leader; winner offers back to Alice, then removes Alice ->
                        # offer cancelled and Alice loses next access!
                        off2 = await cli.post(
                            f"/v1/circles/{cid}/transfer",
                            headers={**winner_hdr, "Idempotency-Key": str(uuid4())},
                            json={"successor_id": str(alice_id)},
                        )
                        assert off2.status_code == 201
                        offer2_id = off2.json()["id"]

                        rem = await cli.post(
                            f"/v1/circles/{cid}/remove",
                            headers={**winner_hdr, "Idempotency-Key": str(uuid4())},
                            json={"member_id": str(alice_id)},
                        )
                        assert rem.status_code == 200
                        assert (
                            await cli.get(f"/v1/circles/{cid}/members", headers=alice_hdr)
                        ).status_code == 404
                        assert (
                            await cli.post(
                                f"/v1/transfers/{offer2_id}/accept",
                                headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                            )
                        ).status_code == 409

                        # Disband circle (200); repeated disband returns 409; winner loses access.
                        dis1 = await cli.post(
                            f"/v1/circles/{cid}/disband",
                            headers={**winner_hdr, "Idempotency-Key": str(uuid4())},
                        )
                        assert dis1.status_code == 200
                        dis2 = await cli.post(
                            f"/v1/circles/{cid}/disband",
                            headers={**winner_hdr, "Idempotency-Key": str(uuid4())},
                        )
                        assert dis2.status_code == 409
                        assert (
                            await cli.get(f"/v1/circles/{cid}/members", headers=winner_hdr)
                        ).status_code == 404

                        await _check_voluntary_exit_after_transfer(
                            cli, alice_hdr, bob_hdr, str(bob_id)
                        )

                        # Drain worker cleanup events.
                        assert await schedule(worker_db) >= 2
                        handlers = installed()
                        while (item := await claim(worker_db)) is not None:
                            async with worker_db.transaction() as ws:
                                await handlers[item.handler].effect(ws, item.event)
                        assert "circles.membership.revoked" in cleanup_events
                        assert "circles.disbanded" in cleanup_events

                        # Direct write denial on ownership_offers for api role.
                        api_db: Database = app.state.database
                        with pytest.raises(DBAPIError):
                            async with api_db.transaction() as s:
                                await s.execute(
                                    text("SELECT count(*) FROM circles.ownership_offers")
                                )
                finally:
                    await worker_db.engine.dispose()
    finally:
        clear_membership_cleanup_hooks()


async def _check_voluntary_exit_after_transfer(
    cli: AsyncClient, leader: dict[str, str], successor: dict[str, str], successor_id: str
) -> None:
    """S20: voluntary departure must revoke access even for the original creator."""

    def command_headers(actor: dict[str, str]) -> dict[str, str]:
        return {**actor, "Idempotency-Key": str(uuid4())}

    invite = {"name": "Morning Walkers", "password": secrets.token_urlsafe(16)}
    created = await cli.post(
        "/v1/circles", headers=command_headers(leader), json={**invite, "capacity": 2}
    )
    assert created.status_code == 201
    circle = f"/v1/circles/{created.json()['id']}"
    joined = await cli.post("/v1/join-requests", headers=command_headers(successor), json=invite)
    assert joined.status_code == 201
    assert (await cli.get(f"{circle}/members", headers=successor)).status_code == 404
    approved = await cli.post(
        f"/v1/join-requests/{joined.json()['id']}/decision",
        headers=command_headers(leader),
        json={"decision": "accept"},
    )
    assert approved.status_code == 200
    roster = await cli.get(f"{circle}/members", headers=successor)
    assert roster.status_code == 200 and len(roster.json()["items"]) == 2
    offered = await cli.post(
        f"{circle}/transfer", headers=command_headers(leader), json={"successor_id": successor_id}
    )
    assert offered.status_code == 201
    accepted = await cli.post(
        f"/v1/transfers/{offered.json()['id']}/accept", headers=command_headers(successor)
    )
    assert accepted.status_code == 200
    left = await cli.post(f"{circle}/leave", headers=command_headers(leader))
    assert left.status_code == 200 and left.json()["status"] == "left"
    assert (await cli.get(f"{circle}/members", headers=leader)).status_code == 404
    remaining = await cli.get(f"{circle}/members", headers=successor)
    assert remaining.status_code == 200
    (owner,) = remaining.json()["items"]
    assert owner["principal_id"] == successor_id and owner["role"] == "leader"
