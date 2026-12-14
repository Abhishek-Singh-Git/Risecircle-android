"""S09 foundation checkpoint backend, schema fuzzing, database and worker suite."""

from __future__ import annotations

import ast
import asyncio
import json
import logging
import secrets
import sys
import tempfile
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import schemathesis
from httpx import ASGITransport, AsyncClient
from hypothesis import HealthCheck, Phase, given, settings
from hypothesis.errors import Unsatisfiable
from schemathesis import GenerationMode
from schemathesis.checks import (
    content_type_conformance,
    not_a_server_error,
    response_schema_conformance,
    status_code_conformance,
)
from schemathesis.core.result import Ok
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import Environment  # noqa: E402
from app.core.db.runtime import Database  # noqa: E402
from app.core.http.boundary import PROTECTED, PUBLIC  # noqa: E402
from app.core.http.contracts import ROOT as CONTRACTS_ROOT  # noqa: E402
from app.core.http.contracts import artifacts  # noqa: E402
from app.core.http.wire import Envelope, Page, Resource  # noqa: E402
from app.core.outbox.events import Event, enqueue  # noqa: E402
from app.core.security.context import Actor, scoped  # noqa: E402
from app.main import create_app, create_internal_app  # noqa: E402

from .emulator_session import (  # noqa: E402
    verify_foundation_db_state,
    wait_for_effects,
)
from .fixture_app import (  # noqa: E402
    FOUNDATION_HANDLER,
    TokenAuthority,
    build_schema_fuzz_asgi,
    create_foundation_app,
)
from .stack import foundation_stack  # noqa: E402
from .worker_proc import make_probe_event, race_two_schedulers  # noqa: E402

CANARY = "foundation-secret-canary"


def test_shipping_apps_have_no_fixture_or_unclassified_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify shipping apps stay closed, exclude test fixtures, and keep compatible contracts."""
    expected_public = {
        ("POST", "/v1/auth/register"),
        ("POST", "/v1/auth/otp/send"),
        ("POST", "/v1/auth/verify"),
        ("POST", "/v1/auth/login"),
        ("POST", "/v1/auth/refresh"),
        ("POST", "/v1/auth/password/request"),
        ("POST", "/v1/auth/password/verify"),
        ("POST", "/v1/auth/password/confirm"),
    }
    expected_protected = {
        ("POST", "/v1/auth/logout"),
        ("POST", "/v1/auth/logout-all"),
        ("GET", "/v1/me"),
        ("PATCH", "/v1/me"),
        ("POST", "/v1/reports"),
        ("PUT", "/v1/blocks/{principal}"),
        ("DELETE", "/v1/blocks/{principal}"),
        ("GET", "/v1/blocks"),
        ("POST", "/v1/circles"),
        ("GET", "/v1/circles"),
        ("GET", "/v1/circles/{circle_id}"),
        ("POST", "/v1/join-requests"),
        ("GET", "/v1/me/join-requests"),
        ("DELETE", "/v1/join-requests/{request_id}"),
        ("POST", "/v1/circles/{circle_id}/rotate-secret"),
        ("GET", "/v1/circles/{circle_id}/members"),
        ("GET", "/v1/circles/{circle_id}/requests"),
        ("POST", "/v1/join-requests/{request_id}/decision"),
        ("POST", "/v1/circles/{circle_id}/leave"),
        ("POST", "/v1/circles/{circle_id}/remove"),
        ("POST", "/v1/circles/{circle_id}/transfer"),
        ("POST", "/v1/transfers/{offer_id}/accept"),
        ("GET", "/v1/me/transfers"),
        ("POST", "/v1/circles/{circle_id}/disband"),
        ("GET", "/v1/inbox"),
        ("POST", "/v1/inbox/{item_id}/read"),
        ("GET", "/v1/me/notification-preferences"),
        ("PUT", "/v1/me/notification-preferences"),
    }
    assert set(PUBLIC) == expected_public
    assert set(PROTECTED) == expected_protected
    for py_file in (BACKEND / "app").rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(("quality", "tests")), py_file
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(("quality", "tests")), py_file

    async def verify_modes() -> None:
        for mode in (Environment.LOCAL, Environment.TEST, Environment.STAGE, Environment.PROD):
            monkeypatch.setenv("APP_ENV", mode.value)
            monkeypatch.setenv(
                "DB_HOST",
                "db.invalid" if mode in {Environment.STAGE, Environment.PROD} else "127.0.0.1",
            )
            monkeypatch.setenv("DB_API_PASSWORD", secrets.token_hex(32))
            monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
            monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "2")
            monkeypatch.setenv(
                "REDIS_HOST",
                "test.upstash.io" if mode in {Environment.STAGE, Environment.PROD} else "127.0.0.1",
            )
            monkeypatch.setenv("REDIS_PASSWORD", secrets.token_hex(32))
            monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)
            monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
            if mode is Environment.PROD:
                monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
            else:
                monkeypatch.delenv("APP_SECRET", raising=False)

            if mode is not Environment.TEST:
                with pytest.raises(RuntimeError, match="APP_ENV=test"):
                    create_foundation_app(
                        tokens=TokenAuthority(secrets.token_bytes(32)),
                        secret=secrets.token_bytes(32),
                        use_backends=False,
                    )

            public_app = create_app()
            internal_app = create_internal_app()
            assert not public_app.debug and not internal_app.debug
            assert set(public_app.openapi()["paths"]) == {
                path for _, path in (expected_public | expected_protected)
            }
            assert internal_app.openapi()["paths"] == {}
            if mode is Environment.TEST:
                for name, content in artifacts(public_app).items():
                    assert (CONTRACTS_ROOT / name).read_bytes() == content

            async with (
                AsyncClient(
                    transport=ASGITransport(app=public_app), base_url="http://localhost"
                ) as http,
            ):
                for path in (
                    "/v1/foundation/items",
                    "/v1/foundation/safety-revoke",
                    "/v1/accounts",
                ):
                    denied = await http.get(path)
                    assert denied.status_code == 401
                    Envelope.model_validate_json(denied.text)
                for hidden in (
                    "/internal/live",
                    "/internal/ready",
                    "/docs",
                    "/redoc",
                    "/openapi.json",
                ):
                    assert (await http.get(hidden)).status_code == 404

    with asyncio.Runner(
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None
    ) as runner:
        runner.run(verify_modes())

    # Old supported S03-era fixtures remain backward-compatible.
    old_429 = json.dumps(
        {
            "error": {
                "code": "rate_limited",
                "message": "Too many requests.",
                "request_id": "4c582031-672e-42fc-bf87-ec51f9bf2b0a",
                "fields": [],
            }
        }
    )
    assert Envelope.model_validate_json(old_429).error.code == "rate_limited"
    assert Page[Resource].model_validate_json((CONTRACTS_ROOT / "page.json").read_bytes()).items
    Event.model_validate_json((ROOT / "quality/fixtures/jobs/event.json").read_bytes())


def test_schemathesis_contract_fuzzing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run Schemathesis property checks against the isolated authenticated fixture contract."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("DB_MIGRATOR_PASSWORD", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.delenv("RISECIRCLE_HTTP_HOST", raising=False)

    tokens = TokenAuthority(secrets.token_bytes(32))
    token = tokens.issue(Actor(uuid4()))
    app, asgi = build_schema_fuzz_asgi(tokens=tokens, secret=secrets.token_bytes(32))
    schema = schemathesis.openapi.from_dict(app.openapi())
    checks = [
        not_a_server_error,
        status_code_conformance,
        content_type_conformance,
        response_schema_conformance,
    ]

    async def dispatch_case(
        case: schemathesis.Case[Any], headers: dict[str, str]
    ) -> httpx.Response:
        kwargs = case.as_transport_kwargs(base_url="http://localhost", headers=headers)
        cookies = kwargs.pop("cookies", None)
        if "data" in kwargs and "content" not in kwargs:
            kwargs["content"] = kwargs.pop("data")
        async with AsyncClient(
            transport=ASGITransport(app=asgi), base_url="http://localhost", cookies=cookies
        ) as client:
            return await client.request(**kwargs)

    with asyncio.Runner(
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None
    ) as runner:
        for result in schema.get_all_operations():
            assert isinstance(result, Ok)
            operation = result.ok()
            for mode in (GenerationMode.POSITIVE, GenerationMode.NEGATIVE):
                strategy = operation.as_strategy(generation_mode=mode)

                def run_mode(auth_mode: GenerationMode, case_strategy: Any) -> None:
                    @given(case=case_strategy)
                    @settings(
                        max_examples=8,
                        deadline=None,
                        phases=[Phase.explicit, Phase.generate],
                        suppress_health_check=[
                            HealthCheck.too_slow,
                            HealthCheck.filter_too_much,
                            HealthCheck.data_too_large,
                        ],
                    )
                    def check_case(case: schemathesis.Case[Any]) -> None:
                        headers = {"Host": "localhost"}
                        if auth_mode == GenerationMode.POSITIVE:
                            headers["Authorization"] = f"Bearer {token}"
                            if case.method == "POST":
                                headers["Idempotency-Key"] = str(uuid4())
                                headers["Content-Type"] = "application/json"
                        response = runner.run(dispatch_case(case, headers))
                        if auth_mode == GenerationMode.POSITIVE:
                            case.validate_response(response, checks=checks)
                        else:
                            assert response.status_code < 500
                        if response.status_code >= 400:
                            req_id = UUID(response.headers["x-request-id"])
                            assert req_id.version == 4
                            parsed = Envelope.model_validate_json(response.text)
                            assert parsed.error.request_id == req_id
                            assert parsed.error.fields == []

                    try:
                        check_case()
                    except Unsatisfiable:
                        if auth_mode == GenerationMode.POSITIVE:
                            raise

                run_mode(mode, strategy)


def test_foundation_e2e_and_edge_cases(caplog: pytest.LogCaptureFixture) -> None:
    """Verify TLS, dual ASGI, DB migrations/RLS, dual schedulers, worker restart & Redis outage."""
    caplog.set_level(logging.INFO, logger="risecircle.http")

    async def exercise() -> None:
        actor_a = Actor(uuid4())
        actor_b = Actor(uuid4())

        async with foundation_stack(run_matrix=True, start_workers=False) as stack:
            token_a = stack.issue_token(actor_a)
            token_b = stack.issue_token(actor_b)

            # Untrusted TLS against ephemeral cert must fail closed.
            async with AsyncClient(
                base_url=f"https://localhost:{stack.asgi1_port}",
                trust_env=False,
                verify=True,
            ) as untrusted:
                with pytest.raises(httpx.ConnectError):
                    await untrusted.get("/v1/foundation/items")

            async with (
                stack.client(stack.asgi1_port) as anon,
                stack.client(stack.asgi1_port, token_a) as asgi1_a,
                stack.client(stack.asgi2_port, token_a) as asgi2_a,
                stack.client(stack.asgi2_port, token_b) as asgi2_b,
            ):
                # Null/forged actor & spoofed X-Actor header fail closed with 401.
                assert (
                    await anon.get(
                        "/v1/foundation/items", headers={"x-actor": str(actor_a.subject)}
                    )
                ).status_code == 401
                assert (
                    await anon.get(
                        "/v1/foundation/items", headers={"Authorization": "Bearer forged.token"}
                    )
                ).status_code == 401

                # Drop response after commit on ASGI #1, then retry same key on ASGI #2.
                op_drop = uuid4()
                stack.arm_drop_after_commit()
                with pytest.raises(httpx.HTTPError):
                    await asgi1_a.post(
                        "/v1/foundation/items",
                        headers={"Idempotency-Key": str(op_drop)},
                        json={"item": "drop-after-commit"},
                    )
                replayed = await asgi2_a.post(
                    "/v1/foundation/items",
                    headers={"Idempotency-Key": str(op_drop)},
                    json={"item": "drop-after-commit"},
                )
                assert replayed.status_code == 201
                created = Resource.model_validate_json(replayed.text)

                conflict = await asgi2_a.post(
                    "/v1/foundation/items",
                    headers={"Idempotency-Key": str(op_drop)},
                    json={"item": "mutated"},
                )
                assert conflict.status_code == 409

                # Tenant isolation across pooled connections.
                assert (
                    await asgi2_b.get("/v1/foundation/item", params={"cursor": str(created.id)})
                ).status_code == 404
                assert (
                    Page[Resource]
                    .model_validate_json((await asgi2_b.get("/v1/foundation/items")).text)
                    .items
                    == []
                )
                assert [
                    r.id
                    for r in Page[Resource]
                    .model_validate_json((await asgi2_a.get("/v1/foundation/items")).text)
                    .items
                ] == [created.id]

                # Rollback leaves zero rows, zero events, zero jobs.
                rolled_back = await asgi2_a.post(
                    "/v1/foundation/rollback",
                    headers={"Idempotency-Key": str(uuid4())},
                    json={"item": CANARY},
                )
                assert rolled_back.status_code == 500
                assert CANARY not in rolled_back.text
                assert "Traceback" not in rolled_back.text

                # Race two schedulers concurrently on the committed job -> exact sum 1.
                sched_a, sched_b = Database("worker"), Database("worker")
                try:
                    p1, p2 = await race_two_schedulers(sched_a, sched_b)
                    assert p1 + p2 == 1
                finally:
                    await sched_a.engine.dispose()
                    await sched_b.engine.dispose()

                # Crash worker #1 mid-delivery, expire lease, restart worker #2 -> 1 receipt.
                with tempfile.TemporaryDirectory(prefix="rise-s09-crash-") as crash_tmp:
                    crash_dir = Path(crash_tmp)
                    crashing = stack.spawn_worker(crash_dir=crash_dir)
                    deadline = asyncio.get_running_loop().time() + 20.0
                    while not (crash_dir / "claimed").exists():
                        if asyncio.get_running_loop().time() > deadline:
                            raise AssertionError("crashing worker did not claim job")
                        await asyncio.sleep(0.05)
                    crashing.kill()
                    stack.admin.execute("UPDATE infra.jobs SET expires=now()-interval '1 second'")
                    healthy = stack.spawn_worker()
                    await wait_for_effects(stack.admin, 1)

                    # Also verify a rolled-back direct outbox enqueue leaves 0 jobs.
                    api_db = Database("api")
                    try:
                        with pytest.raises(RuntimeError):
                            async with scoped(
                                api_db, actor_a, "foundation.rollback", actor_a.subject
                            ) as session:
                                await enqueue(
                                    session,
                                    make_probe_event(str(actor_a.subject)).model_copy(
                                        update={"seq": 99}
                                    ),
                                    (FOUNDATION_HANDLER,),
                                )
                                raise RuntimeError("abort enqueue")
                    finally:
                        await api_db.engine.dispose()

                    await verify_foundation_db_state(stack.admin, actor_a, expected_records=1)
                    healthy.stop()

                # Rate limit 429 Retry-After, then Redis disconnect -> 503 ordinary, 200 safety.
                assert (await asgi2_a.get("/v1/foundation/burst")).status_code == 200
                assert (await asgi2_a.get("/v1/foundation/burst")).status_code == 200
                limited = await asgi2_a.get("/v1/foundation/burst")
                assert limited.status_code == 429
                assert int(limited.headers["retry-after"]) >= 1

                stack.stop_redis()
                outage = await asgi2_a.get("/v1/foundation/items")
                assert outage.status_code == 503
                Envelope.model_validate_json(outage.text)

                safety = await asgi2_a.post(
                    "/v1/foundation/safety-revoke",
                    headers={"Idempotency-Key": str(uuid4())},
                    json={"item": "revoke"},
                )
                assert safety.status_code == 200
                assert (
                    await asgi2_a.post(
                        "/v1/foundation/safety-revoke",
                        headers={"Idempotency-Key": str(uuid4())},
                        json={"item": "revoke"},
                    )
                ).status_code == 200
                assert (
                    await asgi2_a.post(
                        "/v1/foundation/safety-revoke",
                        headers={"Idempotency-Key": str(uuid4())},
                        json={"item": "revoke"},
                    )
                ).status_code == 429
                # Verify pool did not retain actor context across ordinary query.
                check_db = Database("api")
                try:
                    async with check_db.transaction() as session:
                        assert (
                            await session.scalar(
                                text("SELECT count(*) FROM public.foundation_records")
                            )
                            == 0
                        )
                finally:
                    await check_db.engine.dispose()

    with asyncio.Runner(
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None
    ) as runner:
        runner.run(exercise())

    # Assert no leaked secret/canary/stack traces in captured HTTP boundary logs.
    log_text = "\n".join(r.getMessage() for r in caplog.records if r.name == "risecircle.http")
    assert CANARY not in log_text
    assert "Traceback" not in log_text
    assert "Bearer" not in log_text
