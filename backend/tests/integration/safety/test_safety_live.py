"""Live PostgreSQL + Redis + Admin IdP integration tests for S17 safety & moderation."""

from __future__ import annotations

import asyncio
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy.ext.asyncio import AsyncSession
from testcontainers.core.container import DockerContainer

from app.admin.app import create_admin_app
from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.domains.safety.contact import is_blocked, require_unblocked_interaction
from app.domains.safety.registry import (
    ResolvedTarget,
    TermsRequiredError,
    UgcPolicy,
    clear_block_cleanup_hooks,
    clear_target_resolvers,
    clear_ugc_policies,
    enforce_ugc_policy,
    register_block_cleanup_hook,
    register_target_resolver,
    register_ugc_policy,
)
from app.jobs.queue import claim, schedule
from app.jobs.registry import installed
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ops.compose.admin.test_idp import IdpState, create_test_idp_app  # noqa: E402


def test_live_safety_and_moderation(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_live_safety(monkeypatch))


async def _exercise_live_safety(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    hmac_hex = secrets.token_hex(32)
    issuer = "https://idp.safety.test"
    client_secret = secrets.token_urlsafe(16)

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")
    monkeypatch.setenv("ADMIN_OIDC_ISSUER", issuer)
    monkeypatch.setenv("ADMIN_OIDC_CLIENT_ID", "rise-admin-local")
    monkeypatch.setenv("ADMIN_OIDC_CLIENT_SECRET", client_secret)
    monkeypatch.setenv("ADMIN_OIDC_REDIRECT_URI", "http://admin.local/admin/callback")
    monkeypatch.setenv("ADMIN_OIDC_AUDIENCE", "risecircle-admin")
    monkeypatch.setenv("ADMIN_OIDC_AUTH_ENDPOINT", f"{issuer}/authorize")
    monkeypatch.setenv("ADMIN_OIDC_TOKEN_ENDPOINT", f"{issuer}/token")
    monkeypatch.setenv("ADMIN_OIDC_JWKS_URI", f"{issuer}/jwks")
    monkeypatch.setenv("ADMIN_TRUSTED_PROXIES", "127.0.0.1/32")
    monkeypatch.setenv("ADMIN_SESSION_HMAC_KEY", hmac_hex)
    monkeypatch.setenv("ADMIN_COOKIE_SECURE", "false")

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

    clear_target_resolvers()
    clear_ugc_policies()
    clear_block_cleanup_hooks()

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

        alice_id = uuid4()
        bob_id = uuid4()
        alice_sid = uuid4()
        bob_sid = uuid4()
        mod_a_id = uuid4()
        mod_b_id = uuid4()
        visible_target = uuid4()
        invisible_target = uuid4()
        cleanup_calls: list[tuple[UUID, UUID]] = []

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

            # Seed Alice (with terms) & Bob (without terms) + active sessions.
            for uid, sid, email, name, with_terms in (
                (alice_id, alice_sid, "alice-s17@example.com", "Alice", True),
                (bob_id, bob_sid, "bob-s17@example.com", "Bob", False),
            ):
                admin.execute(
                    "INSERT INTO identity.principals(id, kind, state, created_at, activated_at) "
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
                if with_terms:
                    admin.execute(
                        "INSERT INTO identity.terms_acceptances("
                        "id, principal_id, terms_version, accepted_at"
                        ") VALUES (%s, %s, '2026-12-01', now())",
                        (uuid4(), uid),
                    )
                admin.execute(
                    "INSERT INTO sessions.sessions("
                    "id, principal_id, family_id, created_at, last_seen_at, expires_at, revoked_at"
                    ") VALUES (%s, %s, %s, now(), now(), now() + interval '30 days', NULL)",
                    (sid, uid, uuid4()),
                )

            # Seed two moderators: mod_a (created earlier -> auto-assigned) & mod_b (unrelated).
            admin.execute(
                "INSERT INTO admin.admin_principals"
                "(id, oidc_issuer, oidc_sub, email, display_name, active, created_at) VALUES "
                "(%s, %s, 'sub-moda', 'moda@risecircle.test', 'Mod A', true, "
                "now() - interval '1 hour'), "
                "(%s, %s, 'sub-modb', 'modb@risecircle.test', 'Mod B', true, now())",
                (mod_a_id, issuer, mod_b_id, issuer),
            )
            admin.execute(
                "INSERT INTO admin.role_bindings(id, admin_principal_id, role, active) VALUES "
                "(%s, %s, 'moderator', true), (%s, %s, 'moderator', true)",
                (uuid4(), mod_a_id, uuid4(), mod_b_id),
            )

            async def _resolve_synthetic(
                _s: AsyncSession, _reporter: UUID, target: UUID
            ) -> ResolvedTarget | None:
                if target == visible_target:
                    return ResolvedTarget(kind="synthetic_ugc", target_id=target, owner_id=bob_id)
                return None

            async def _cleanup_hook(_s: AsyncSession, blocker: UUID, blocked: UUID) -> None:
                cleanup_calls.append((blocker, blocked))

            register_target_resolver("synthetic_ugc", _resolve_synthetic)
            register_ugc_policy(UgcPolicy(kind="synthetic_ugc", report_kind="synthetic_ugc"))
            register_block_cleanup_hook(_cleanup_hook)

            keys = JwtKeySet.from_env()
            alice_token, _ = keys.issue_access(alice_id, alice_sid)
            bob_token, _ = keys.issue_access(bob_id, bob_sid)

            idp_state = IdpState(
                issuer=issuer,
                client_id="rise-admin-local",
                client_secret=client_secret,
                audience="risecircle-admin",
            )
            idp_app = create_test_idp_app(idp_state)
            public_app = create_app()
            admin_app = create_admin_app(oidc_transport=ASGITransport(app=idp_app))
            worker_db = Database("worker")

            try:
                async with (
                    public_app.router.lifespan_context(public_app),
                    AsyncClient(
                        transport=ASGITransport(app=public_app),
                        base_url="http://localhost",
                    ) as pub,
                ):
                    alice_hdr = {"Authorization": f"Bearer {alice_token}"}
                    bob_hdr = {"Authorization": f"Bearer {bob_token}"}

                    # 1. Unknown / invisible target and unregistered kind fail closed (404).
                    r_unk_kind = await pub.post(
                        "/v1/reports",
                        headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                        json={
                            "kind": "unregistered_kind",
                            "target_id": str(visible_target),
                            "reason": "test",
                        },
                    )
                    assert r_unk_kind.status_code == 404

                    r_invis = await pub.post(
                        "/v1/reports",
                        headers={**alice_hdr, "Idempotency-Key": str(uuid4())},
                        json={
                            "kind": "synthetic_ugc",
                            "target_id": str(invisible_target),
                            "reason": "test",
                        },
                    )
                    assert r_invis.status_code == 404

                    # 2. Valid report with XSS canary in reason succeeds and replays idempotently.
                    rep_key = str(uuid4())
                    r_rep = await pub.post(
                        "/v1/reports",
                        headers={**alice_hdr, "Idempotency-Key": rep_key},
                        json={
                            "kind": "synthetic_ugc",
                            "target_id": str(visible_target),
                            "reason": "Abuse <script>alert(1)</script>",
                        },
                    )
                    assert r_rep.status_code == 202
                    report_id = r_rep.json()["report_id"]

                    r_rep_replay = await pub.post(
                        "/v1/reports",
                        headers={**alice_hdr, "Idempotency-Key": rep_key},
                        json={
                            "kind": "synthetic_ugc",
                            "target_id": str(visible_target),
                            "reason": "Abuse <script>alert(1)</script>",
                        },
                    )
                    assert r_rep_replay.status_code == 202
                    assert r_rep_replay.json()["report_id"] == report_id

                    # 3. Self-block denied (422); block is idempotent & triggers cleanup once.
                    r_self = await pub.put(f"/v1/blocks/{alice_id}", headers=alice_hdr)
                    assert r_self.status_code == 422

                    r_blk1 = await pub.put(f"/v1/blocks/{bob_id}", headers=alice_hdr)
                    assert r_blk1.status_code == 200
                    assert r_blk1.json()["active"] is True
                    r_blk2 = await pub.put(f"/v1/blocks/{bob_id}", headers=alice_hdr)
                    assert r_blk2.status_code == 200
                    assert len(cleanup_calls) == 1

                    # 4. GET /v1/blocks returns Alice's blocks only, not Bob's.
                    alice_list = await pub.get("/v1/blocks", headers=alice_hdr)
                    assert [i["blocked_principal_id"] for i in alice_list.json()["items"]] == [
                        str(bob_id)
                    ]
                    bob_list = await pub.get("/v1/blocks", headers=bob_hdr)
                    assert bob_list.json()["items"] == []

                    # 5. Bidirectional block + terms gate enforcement via API DB role.
                    api_db: Database = public_app.state.database
                    async with api_db.transaction() as s:
                        assert await is_blocked(s, alice_id, bob_id) is True
                        assert await is_blocked(s, bob_id, alice_id) is True
                        with pytest.raises(PermissionError, match="contact_blocked"):
                            await require_unblocked_interaction(s, bob_id, alice_id)
                        with pytest.raises(PermissionError, match="blocked_relationship"):
                            await enforce_ugc_policy(s, alice_id, "synthetic_ugc", peer_id=bob_id)
                        with pytest.raises(TermsRequiredError):
                            await enforce_ugc_policy(s, bob_id, "synthetic_ugc")

                    # 6. Idempotent unblock restores unblocked state.
                    assert (
                        await pub.delete(f"/v1/blocks/{bob_id}", headers=alice_hdr)
                    ).status_code == 204
                    assert (
                        await pub.delete(f"/v1/blocks/{bob_id}", headers=alice_hdr)
                    ).status_code == 204
                    async with api_db.transaction() as s:
                        assert await is_blocked(s, alice_id, bob_id) is False

                    # 7. Worker drains safety outbox jobs.
                    assert await schedule(worker_db) >= 2
                    handlers = installed()
                    while (item := await claim(worker_db)) is not None:
                        async with worker_db.transaction() as ws:
                            await handlers[item.handler].effect(ws, item.event)

                # 8. Private admin safety queue: Mod A sees report (no reporter_id, HTML escaped),
                #    Mod B (unassigned) is denied (403).
                async with (
                    admin_app.router.lifespan_context(admin_app),
                    AsyncClient(
                        transport=ASGITransport(app=admin_app, client=("127.0.0.1", 50000)),
                        base_url="http://admin.local",
                    ) as mod_a_client,
                    AsyncClient(
                        transport=ASGITransport(app=admin_app, client=("127.0.0.1", 50000)),
                        base_url="http://admin.local",
                    ) as mod_b_client,
                ):
                    for client, sub in ((mod_a_client, "sub-moda"), (mod_b_client, "sub-modb")):
                        lg = await client.get("/admin/login", follow_redirects=False)
                        q = parse_qs(urlparse(lg.headers["location"]).query)
                        cd = idp_state.issue_code(
                            sub=sub, nonce=q["nonce"][0], code_challenge=q["code_challenge"][0]
                        )
                        cb = await client.get(
                            f"/admin/callback?code={cd}&state={q['state'][0]}",
                            follow_redirects=False,
                        )
                        assert cb.status_code == 302

                    q_html = await mod_a_client.get("/admin/cases/safety")
                    assert q_html.status_code == 200
                    assert report_id in q_html.text
                    assert str(alice_id) not in q_html.text
                    assert "<script>alert(1)</script>" not in q_html.text
                    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in q_html.text

                    detail_ok = await mod_a_client.get(f"/admin/cases/safety/{report_id}")
                    assert detail_ok.status_code == 200
                    marker = 'name="csrf_token" value="'
                    pos = detail_ok.text.index(marker) + len(marker)
                    csrf_a = detail_ok.text[pos : detail_ok.text.index('"', pos)]

                    # Unassigned Mod B denied on queue & action.
                    q_b = await mod_b_client.get("/admin/cases/safety")
                    assert report_id not in q_b.text
                    assert (
                        await mod_b_client.get(f"/admin/cases/safety/{report_id}")
                    ).status_code == 403

                    # Mod A restricts content with CSRF.
                    act_resp = await mod_a_client.post(
                        f"/admin/cases/safety/{report_id}/action",
                        headers={"X-CSRF-Token": csrf_a},
                        json={"action": "restrict_content", "reason": "Confirmed harassment"},
                    )
                    assert act_resp.status_code == 200
                    assert act_resp.json()["status"] == "restricted"
            finally:
                clear_target_resolvers()
                clear_ugc_policies()
                clear_block_cleanup_hooks()
                await worker_db.engine.dispose()
