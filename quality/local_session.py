"""Disposable emulator session. Run from the repository root with the backend venv."""

import json
import os
import secrets
import ssl
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import docker
import httpx
import psycopg
from psycopg import sql
from quality.e2e.auth.test_auth_checkpoint import (
    MAILPIT_IMAGE,
    POSTGRES_IMAGE,
    REDIS_IMAGE,
    ROOT,
    _mailpit_latest_code,
    _rsa_key_pair,
)
from quality.e2e.foundation.tls import generate_loopback_tls

HOST = "127.0.0.1"


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def journey(http: httpx.Client, mail_port: int) -> None:
    """Use only synthetic identities and the disposable session's real endpoints."""

    def post(path, payload, expected, auth=None):
        headers = {"Idempotency-Key": str(uuid4()), **(auth or {})}
        response = http.post(path, json=payload, headers=headers)
        if response.status_code != expected:
            raise RuntimeError(f"Local journey {path} returned {response.status_code}")
        return response.json() if expected != 204 else None

    def register(label):
        email = f"rise.{label.lower()}@example.com"
        credentials = {"email": email, "password": secrets.token_urlsafe(24)}
        post(
            "/v1/auth/register",
            dict(
                credentials,
                display_name=label,
                zone="Asia/Kolkata",
                terms_version="2026-12-01",
                adult_confirmed=True,
            ),
            202,
        )
        code = _mailpit_latest_code(mail_port, email)
        post("/v1/auth/verify", {"email": email, "code": code}, 204)
        login = post("/v1/auth/login", dict(credentials, device_id=label), 200)
        auth = {"Authorization": "Bearer " + login["access_token"]}
        me = http.get("/v1/me", headers=auth)
        if me.status_code != 200 or me.json()["email"] != email:
            raise RuntimeError("Local account identity mismatch")
        return auth

    owner = register("PilotOne")
    guest = register("PilotTwo")
    invitation = {"name": "Local check", "password": secrets.token_urlsafe(24)}
    circle = post("/v1/circles", dict(invitation, capacity=3), 201, owner)
    request = post("/v1/join-requests", invitation, 201, guest)
    post(f"/v1/join-requests/{request['id']}/decision", {"decision": "accept"}, 200, owner)
    path = f"/v1/circles/{circle['id']}/messages"
    sent = post(path, {"text": "Hello, circle", "client_uuid": str(uuid4())}, 201, owner)
    received = http.get(path, headers=guest)
    if received.status_code != 200 or not any(
        row["id"] == sent["id"] and row["text"] == "Hello, circle"
        for row in received.json()["items"]
    ):
        raise RuntimeError("Local guest could not read the owner's message")


def main():
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="rise-session-")))
        api_tls = generate_loopback_tls(tmp)
        proof_dir = tmp / "proof"
        proof_dir.mkdir()
        proof_tls = generate_loopback_tls(proof_dir)
        client = docker.from_env()
        stack.callback(client.close)
        client.ping()

        def container(image, ports, **kwargs):
            obj = client.containers.run(
                image, detach=True, ports={f"{p}/tcp": (HOST, None) for p in ports}, **kwargs
            )
            stack.callback(obj.remove, force=True, v=True)
            obj.reload()
            return {p: obj.ports[f"{p}/tcp"][0]["HostPort"] for p in ports}

        pg_secret = secrets.token_hex(32)
        redis_secret = secrets.token_hex(32)
        pg = container(
            POSTGRES_IMAGE,
            [5432],
            environment={"POSTGRES_PASSWORD": pg_secret, "POSTGRES_DB": "rise_test"},
        )
        redis = container(
            REDIS_IMAGE,
            [6379],
            command=[
                "redis-server",
                "--requirepass",
                redis_secret,
                "--save",
                "",
                "--appendonly",
                "no",
            ],
        )
        mail = container(MAILPIT_IMAGE, [1025, 8025])
        # Child processes never inherit unrelated developer credentials.
        os_env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "PATH",
                "PATHEXT",
                "SYSTEMROOT",
                "SYSTEMDRIVE",
                "WINDIR",
                "TEMP",
                "TMP",
                "USERPROFILE",
                "LOCALAPPDATA",
                "APPDATA",
                "COMSPEC",
                "PROCESSOR_ARCHITECTURE",
                "NUMBER_OF_PROCESSORS",
            }
        }
        base = dict(os_env, APP_ENV="test", DB_HOST=HOST, DB_PORT=pg[5432])
        passwords = {
            role: secrets.token_hex(32)
            for role in ("api", "worker", "migrator", "restricted_admin")
        }

        for attempt in range(60):
            try:
                conn = psycopg.connect(
                    host=HOST,
                    port=int(pg[5432]),
                    user="postgres",
                    password=pg_secret,
                    dbname="rise_test",
                    connect_timeout=2,
                    autocommit=True,
                )
                break
            except psycopg.OperationalError:
                if attempt == 59:
                    raise
                time.sleep(0.5)
        with conn:
            conn.execute((ROOT / "ops/compose/bootstrap.sql").read_text(encoding="utf-8"))
            for role, pw in passwords.items():
                conn.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(pw)
                    )
                )
        subprocess.run(
            [sys.executable, "-B", "-m", "alembic", "upgrade", "head"],
            env=dict(base, DB_MIGRATOR_PASSWORD=passwords["migrator"]),
            cwd=ROOT / "backend",
            check=True,
        )
        shared = dict(
            base,
            APP_SECRET=secrets.token_hex(32),
            RISE_LOCAL_PROOF_DIR=str(proof_dir),
            REDIS_HOST=HOST,
            REDIS_PORT=redis[6379],
            REDIS_PASSWORD=redis_secret,
            OTP_HMAC_KEY=secrets.token_hex(32),
            LIMIT_HMAC_KEY=secrets.token_hex(32),
            SAFETY_LIMIT_PER_MINUTE="120",
        )
        private, public = _rsa_key_pair()
        api = dict(
            shared,
            DB_API_PASSWORD=passwords["api"],
            RISECIRCLE_HTTP_HOST=HOST,
            JWT_ACTIVE_KID="local-1",
            JWT_PRIVATE_KEY=private,
            JWT_PUBLIC_KEYS=json.dumps({"local-1": public}),
            REFRESH_HMAC_KEY=secrets.token_hex(32),
        )
        worker = dict(
            shared,
            DB_WORKER_PASSWORD=passwords["worker"],
            MAIL_ADAPTER="smtp",
            MAIL_SMTP_HOST=HOST,
            MAIL_SMTP_PORT=mail[1025],
            FCM_ADAPTER="fake",
        )
        children = []

        def start(env, *args):
            proc = subprocess.Popen(  # noqa: S603 - fixed module names below
                [sys.executable, "-B", "-m", *args], cwd=ROOT / "backend", env=env
            )
            stack.callback(stop, proc)
            children.append(proc)

        start(api, "app.local_api", str(api_tls.cert_path), str(api_tls.key_path))
        start(
            dict(os_env, APP_ENV="test", RISE_LOCAL_PROOF_DIR=str(proof_dir)),
            "app.local_upload",
            "--cert",
            str(proof_tls.cert_path),
            "--key",
            str(proof_tls.key_path),
        )
        start(worker, "app.jobs", "worker")
        start(worker, "app.jobs", "scheduler")

        def check():
            if any(child.poll() is not None for child in children):
                raise RuntimeError("Local service stopped. Check the preceding error.")

        for port, tls, path, status in [
            (8443, api_tls, "/v1/me", 401),
            (9443, proof_tls, "/", 404),
        ]:
            with httpx.Client(
                verify=ssl.create_default_context(cafile=str(tls.cert_path)),
                trust_env=False,
                timeout=3,
            ) as http:
                for _ in range(90):
                    check()
                    try:
                        reply = http.get(f"https://{HOST}:{port}{path}")
                        if reply.status_code != status:
                            raise RuntimeError(f"Unexpected service response on {port}")
                        break
                    except httpx.TransportError:
                        time.sleep(0.5)
                else:
                    raise RuntimeError(f"Local service timeout on {port}")
        print(f"Local OTP inbox http://{HOST}:{mail[8025]}  |  synthetic data only", flush=True)
        with httpx.Client(
            base_url=f"https://{HOST}:8443",
            trust_env=False,
            timeout=20,
            verify=ssl.create_default_context(cafile=str(api_tls.cert_path)),
        ) as http:
            journey(http, int(mail[8025]))
        print("PASS local API journey: registration, OTP, login, circle, join and chat", flush=True)
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        subprocess.run(  # noqa: S603 - repository script and generated public certificates
            [
                str(shell),
                "-NoProfile",
                "-File",
                str(ROOT / "scripts/install-local.ps1"),
                api_tls.cert_der_b64,
                proof_tls.cert_der_b64,
            ],
            cwd=ROOT,
            check=True,
        )
        print("Keep this terminal open. Ctrl+C ends the disposable session.", flush=True)
        while True:
            check()
            time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Session stopped.")
