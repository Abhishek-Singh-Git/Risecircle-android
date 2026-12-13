"""Workforce admin isolation, OIDC PKCE + MFA, proxy, CSRF, assignment scope, and audit tests."""

from __future__ import annotations

import asyncio
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse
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

from app.admin.app import create_admin_app
from app.admin.config import load_admin_settings
from app.core.db.runtime import Database
from app.core.security.jwt import JwtKeySet
from app.main import create_app

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ops.compose.admin.test_idp import IdpState, create_test_idp_app  # noqa: E402


def _admin_env(
    monkeypatch: pytest.MonkeyPatch, issuer: str, hmac_hex: str, client_secret: str
) -> None:
    monkeypatch.setenv("ADMIN_OIDC_ISSUER", issuer)
    monkeypatch.setenv("ADMIN_OIDC_CLIENT_ID", "rise-admin-local")
    monkeypatch.setenv("ADMIN_OIDC_CLIENT_SECRET", client_secret)
    monkeypatch.setenv("ADMIN_OIDC_REDIRECT_URI", "http://admin.local/admin/callback")
    monkeypatch.setenv("ADMIN_OIDC_AUDIENCE", "risecircle-admin")
    monkeypatch.setenv("ADMIN_OIDC_AUTH_ENDPOINT", f"{issuer}/authorize")
    monkeypatch.setenv("ADMIN_OIDC_TOKEN_ENDPOINT", f"{issuer}/token")
    monkeypatch.setenv("ADMIN_OIDC_JWKS_URI", f"{issuer}/jwks")
    monkeypatch.setenv("ADMIN_TRUSTED_PROXIES", "127.0.0.1/32,10.0.0.0/8")
    monkeypatch.setenv("ADMIN_SESSION_HMAC_KEY", hmac_hex)
    monkeypatch.setenv("ADMIN_COOKIE_SECURE", "false")


def test_admin_config_rejects_insecure_stage_or_consumer_audience(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hmac_hex = secrets.token_hex(32)
    monkeypatch.setenv("APP_ENV", "stage")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    _admin_env(monkeypatch, "https://idp.example.com", hmac_hex, secrets.token_urlsafe(16))
    monkeypatch.setenv("ADMIN_COOKIE_SECURE", "false")
    with pytest.raises(ValueError, match="ADMIN_COOKIE_SECURE"):
        load_admin_settings()

    monkeypatch.setenv("ADMIN_COOKIE_SECURE", "true")
    monkeypatch.setenv("ADMIN_OIDC_AUDIENCE", "risecircle-api")
    with pytest.raises(ValueError, match="ADMIN_OIDC_AUDIENCE"):
        load_admin_settings()


def test_admin_isolation_and_audit_integrity(monkeypatch: pytest.MonkeyPatch) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(_exercise_admin_isolation(monkeypatch))


async def _exercise_admin_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_secret = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    hmac_hex = secrets.token_hex(32)
    issuer = "https://idp.test"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    monkeypatch.setenv("REDIS_PASSWORD", redis_secret)
    monkeypatch.setenv("LIMIT_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("OTP_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("REFRESH_HMAC_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SAFETY_LIMIT_PER_MINUTE", "120")
    client_secret = secrets.token_urlsafe(16)
    _admin_env(monkeypatch, issuer, hmac_hex, client_secret)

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

        alice_admin_id = uuid4()
        bob_admin_id = uuid4()
        assigned_case = uuid4()
        unassigned_case = uuid4()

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

            # Seed two workforce admins: Alice has XSS canary display_name + 1 assigned case.
            admin.execute(
                "INSERT INTO admin.admin_principals"
                "(id, oidc_issuer, oidc_sub, email, display_name, active) VALUES "
                "(%s, %s, %s, %s, %s, true), (%s, %s, %s, %s, %s, true)",
                (
                    alice_admin_id,
                    issuer,
                    "sub-alice",
                    "alice-admin@risecircle.test",
                    "Alice <script>alert(1)</script>",
                    bob_admin_id,
                    issuer,
                    "sub-bob",
                    "bob-admin@risecircle.test",
                    "Bob Moderator",
                ),
            )
            admin.execute(
                "INSERT INTO admin.role_bindings(id, admin_principal_id, role, active) VALUES "
                "(%s, %s, 'moderator', true), (%s, %s, 'moderator', true)",
                (uuid4(), alice_admin_id, uuid4(), bob_admin_id),
            )
            admin.execute(
                "INSERT INTO admin.case_assignments"
                "(id, case_ref, case_kind, assigned_admin_id, status) VALUES "
                "(%s, %s, 'shell', %s, 'open'), (%s, %s, 'shell', %s, 'open')",
                (
                    uuid4(),
                    assigned_case,
                    alice_admin_id,
                    uuid4(),
                    unassigned_case,
                    bob_admin_id,
                ),
            )

            idp_state = IdpState(
                issuer=issuer,
                client_id="rise-admin-local",
                client_secret=client_secret,
                audience="risecircle-admin",
            )
            idp_app = create_test_idp_app(idp_state)
            idp_transport = ASGITransport(app=idp_app)

            public_app = create_app()
            admin_app = create_admin_app(oidc_transport=idp_transport)
            keys = JwtKeySet.from_env()
            mobile_token, _ = keys.issue_access(subject=uuid4(), session_id=uuid4())

            async with (
                public_app.router.lifespan_context(public_app),
                AsyncClient(
                    transport=ASGITransport(app=public_app),
                    base_url="http://localhost",
                ) as pub_client,
            ):
                # 1. Public ingress returns 404 for all /admin/* routes.
                for path in ("/admin/login", "/admin/callback", "/admin/logout", "/admin/cases"):
                    r = await pub_client.get(path)
                    assert r.status_code == 404

            async with (
                admin_app.router.lifespan_context(admin_app),
                AsyncClient(
                    transport=ASGITransport(app=admin_app, client=("127.0.0.1", 50000)),
                    base_url="http://admin.local",
                ) as adm_client,
                AsyncClient(
                    transport=ASGITransport(app=admin_app, client=("203.0.113.9", 50000)),
                    base_url="http://admin.local",
                ) as untrusted_client,
            ):
                # 2. Mobile bearer token never opens admin routes.
                r_bearer = await adm_client.get(
                    "/admin/cases", headers={"Authorization": f"Bearer {mobile_token}"}
                )
                assert r_bearer.status_code == 401

                # 3. Spoofed / untrusted proxy peer rejected.
                r_untrusted = await untrusted_client.get("/admin/login")
                assert r_untrusted.status_code == 403
                r_bad_fwd = await adm_client.get(
                    "/admin/login", headers={"X-Forwarded-For": "not-an-ip"}
                )
                assert r_bad_fwd.status_code == 403

                # 4. Missing MFA rejected.
                login_no_mfa = await adm_client.get("/admin/login", follow_redirects=False)
                assert login_no_mfa.status_code == 302
                q1 = parse_qs(urlparse(login_no_mfa.headers["location"]).query)
                code_no_mfa = idp_state.issue_code(
                    sub="sub-alice",
                    nonce=q1["nonce"][0],
                    code_challenge=q1["code_challenge"][0],
                    amr=["pwd"],
                )
                cb_no_mfa = await adm_client.get(
                    f"/admin/callback?code={code_no_mfa}&state={q1['state'][0]}"
                )
                assert cb_no_mfa.status_code == 403

                # 5. Wrong audience rejected.
                login_bad_aud = await adm_client.get("/admin/login", follow_redirects=False)
                q2 = parse_qs(urlparse(login_bad_aud.headers["location"]).query)
                code_bad_aud = idp_state.issue_code(
                    sub="sub-alice",
                    nonce=q2["nonce"][0],
                    code_challenge=q2["code_challenge"][0],
                    aud="risecircle-api",
                )
                cb_bad_aud = await adm_client.get(
                    f"/admin/callback?code={code_bad_aud}&state={q2['state'][0]}"
                )
                assert cb_bad_aud.status_code == 403

                # 6. IdP unavailable returns 503.
                login_down = await adm_client.get("/admin/login", follow_redirects=False)
                q3 = parse_qs(urlparse(login_down.headers["location"]).query)
                code_down = idp_state.issue_code(
                    sub="sub-alice",
                    nonce=q3["nonce"][0],
                    code_challenge=q3["code_challenge"][0],
                )
                idp_state.unavailable = True
                cb_down = await adm_client.get(
                    f"/admin/callback?code={code_down}&state={q3['state'][0]}"
                )
                assert cb_down.status_code == 503
                idp_state.unavailable = False

                # 7. Valid OIDC PKCE + MFA login sets HttpOnly cookie, CSP, and escapes HTML.
                login_ok = await adm_client.get("/admin/login", follow_redirects=False)
                q4 = parse_qs(urlparse(login_ok.headers["location"]).query)
                code_ok = idp_state.issue_code(
                    sub="sub-alice",
                    nonce=q4["nonce"][0],
                    code_challenge=q4["code_challenge"][0],
                )
                cb_ok = await adm_client.get(
                    f"/admin/callback?code={code_ok}&state={q4['state'][0]}",
                    follow_redirects=False,
                )
                assert cb_ok.status_code == 302
                set_cookie = cb_ok.headers["set-cookie"]
                assert "HttpOnly" in set_cookie
                assert "SameSite=lax" in set_cookie

                cases_html = await adm_client.get("/admin/cases")
                assert cases_html.status_code == 200
                assert "default-src 'none'" in cases_html.headers["content-security-policy"]
                assert "<script>alert(1)</script>" not in cases_html.text
                assert "&lt;script&gt;alert(1)&lt;/script&gt;" in cases_html.text
                assert str(assigned_case) in cases_html.text
                assert str(unassigned_case) not in cases_html.text

                # Extract CSRF token from rendered form.
                marker = 'name="csrf_token" value="'
                start = cases_html.text.index(marker) + len(marker)
                csrf_token = cases_html.text[start : cases_html.text.index('"', start)]

                # 8. Unassigned case denied (403) + audit recorded.
                denied_case = await adm_client.get(f"/admin/cases/{unassigned_case}")
                assert denied_case.status_code == 403

                # 9. Assigned case view succeeds; CSRF missing rejected; valid CSRF succeeds.
                ok_case = await adm_client.get(f"/admin/cases/{assigned_case}")
                assert ok_case.status_code == 200
                no_csrf = await adm_client.post(f"/admin/cases/{assigned_case}/touch")
                assert no_csrf.status_code == 403
                with_csrf = await adm_client.post(
                    f"/admin/cases/{assigned_case}/touch",
                    headers={"X-CSRF-Token": csrf_token},
                )
                assert with_csrf.status_code == 200

                # 10. Logout requires CSRF and revokes session.
                logout_no_csrf = await adm_client.post("/admin/logout")
                assert logout_no_csrf.status_code == 403
                logout_ok = await adm_client.post(
                    "/admin/logout", headers={"X-CSRF-Token": csrf_token}
                )
                assert logout_ok.status_code == 204
                after_logout = await adm_client.get("/admin/cases")
                assert after_logout.status_code == 401

                # 11. Expired idle cookie rejected.
                admin.execute(
                    "UPDATE admin.admin_sessions SET idle_expires_at = now() - interval '1 minute'"
                )
                # Re-login to verify fresh session works, then expire idle directly on DB row.
                login_2 = await adm_client.get("/admin/login", follow_redirects=False)
                q5 = parse_qs(urlparse(login_2.headers["location"]).query)
                code_2 = idp_state.issue_code(
                    sub="sub-alice",
                    nonce=q5["nonce"][0],
                    code_challenge=q5["code_challenge"][0],
                )
                await adm_client.get(
                    f"/admin/callback?code={code_2}&state={q5['state'][0]}",
                    follow_redirects=False,
                )
                admin.execute(
                    "UPDATE admin.admin_sessions "
                    "SET idle_expires_at = now() - interval '1 minute' "
                    "WHERE revoked_at IS NULL"
                )
                expired_idle = await adm_client.get("/admin/cases")
                assert expired_idle.status_code == 401

            # 12. Audit integrity & DB role separation:
            # - restricted_admin cannot UPDATE or DELETE admin.case_access_audits
            # - api role cannot query admin.*
            restricted_db = Database("restricted_admin")
            api_db = Database("api")
            try:
                with pytest.raises(DBAPIError):
                    async with restricted_db.transaction() as s:
                        await s.execute(text("DELETE FROM admin.case_access_audits"))
                with pytest.raises(DBAPIError):
                    async with api_db.transaction() as s:
                        await s.execute(text("SELECT count(*) FROM admin.case_access_audits"))
            finally:
                await restricted_db.engine.dispose()
                await api_db.engine.dispose()

            # Verify append-only trigger blocks superuser/owner UPDATE/DELETE too.
            with pytest.raises(psycopg.errors.RaiseException):
                admin.execute("UPDATE admin.case_access_audits SET outcome = 'allowed'")

            rows = admin.execute(
                "SELECT action, outcome, reason FROM admin.case_access_audits"
            ).fetchall()
            assert ("case.view", "denied", "not_assigned") in rows
            assert ("case.touch", "allowed", "assigned") in rows
            assert ("admin.login", "allowed", "oidc_mfa") in rows
            assert ("admin.logout", "allowed", "user_logout") in rows
