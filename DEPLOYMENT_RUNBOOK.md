# RiseCircle Staging Deployment Runbook (Option B — Non-Play-Store Android APK)

> **Scope:** Approved under [D22 Amendment 1](docs/decisions/D22.md) (2026-12-25) for **staging/testing deployment**.
> **Owner executes all cloud steps below.** Zero cloud resources, secrets, or keys are created by AI.
> **Goal:** Real users sideload a signed `release` APK, register with real Gmail, receive real OTP emails, and use the full app over HTTPS/WSS.

---

## Architecture Overview (Option B)

```
Signed Android APK (HTTPS + WSS)
        │
        ├──► api (Railway/Render — backend/Dockerfile) ──► Managed PostgreSQL 17 (RLS roles)
        │                                               ├──► Upstash Redis (TLS)
        │                                               └──► Cloudflare R2 (private proof GET)
        │
        ├──► worker (Railway/Render — python -m app.jobs worker) ──► PG17 + R2 + Resend + FCM
        ├──► scheduler (Railway/Render — python -m app.jobs scheduler) ──► PG17
        └──► Direct Proof PUT ──► Cloudflare R2 (presigned conditional PUT, port 443)
```

---

## Step 1 — Generate Secrets Locally (Never Commit)

Run locally (store output in your password manager, never in git):

```powershell
# 4 distinct 32-byte hex secrets (APP_SECRET, LIMIT_HMAC_KEY, OTP_HMAC_KEY, REFRESH_HMAC_KEY):
1..4 | ForEach-Object { python -c "import secrets; print(secrets.token_hex(32))" }

# 3 distinct strong DB role passwords (migrator, api, worker; rise_owner & restricted_admin are NOLOGIN):
1..3 | ForEach-Object { python -c "import secrets; print(secrets.token_hex(24))" }

# RS256 JWT keypair (2048-bit):
python -c "
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
print('PRIVATE:\n' + k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())
print('PUBLIC:\n' + k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode())
"
```

---

## Step 2 — Managed PostgreSQL 17 + RLS Roles Check

Choose **Railway Postgres**, **Render Postgres**, **Neon**, or **Supabase Postgres** (PostgreSQL 17 recommended).

> [!CAUTION]
> **MANDATORY ROLE CHECK:** RiseCircle enforces PostgreSQL `FORCE ROW LEVEL SECURITY` using custom roles: `rise_owner`, `migrator`, `api`, `worker`, `restricted_admin`.
> **Do NOT bypass role checks.** Connect using your provider's **browser SQL Console / Query Editor** (or `psql` if installed locally) as the admin user and run:

```sql
CREATE ROLE rise_owner NOLOGIN;
CREATE ROLE restricted_admin NOLOGIN;
CREATE ROLE migrator LOGIN PASSWORD '<MIGRATOR_PASSWORD>';
CREATE ROLE api LOGIN PASSWORD '<API_PASSWORD>';
CREATE ROLE worker LOGIN PASSWORD '<WORKER_PASSWORD>';
GRANT rise_owner TO migrator;

-- Check DB name matches DB_NAME (e.g. rise_stage):
SELECT current_database();
GRANT CONNECT ON DATABASE rise_stage TO migrator, api, worker;
```

- If `CREATE ROLE` fails with permission denied, **STOP and switch provider** (e.g., Railway/Render self-managed PG17 or Supabase superuser role allows custom roles; some serverless free tiers restrict them).
- Confirm TLS certificate verification: use `DB_SSLMODE=verify-full` (default). Only use `DB_SSLMODE=require` in `stage` if the provider uses a private CA not in the container trust store.

### Run Alembic Migrations Once (One-Shot from Your Machine)

From `C:\Users\Abhishek\Desktop\GrowCircle2.0\Risecircle-android\backend`:

```powershell
$env:APP_ENV = "stage"
$env:MIGRATOR_ALLOW_REMOTE = "true"
$env:DB_HOST = "<PG_HOST>"
$env:DB_PORT = "5432"
$env:DB_NAME = "rise_stage"
$env:DB_SSLMODE = "verify-full"
$env:DB_MIGRATOR_PASSWORD = "<MIGRATOR_PASSWORD>"
.\.venv\Scripts\alembic.exe upgrade head
Remove-Item Env:DB_MIGRATOR_PASSWORD, Env:MIGRATOR_ALLOW_REMOTE
```

Verify current head is **`s67_001`**.

*(Note: `backend/migrations/env.py` requires the explicit opt-in `MIGRATOR_ALLOW_REMOTE=true` for remote PG17 runs while keeping `runtime.py`'s `migrator` ban intact for `api`, `worker`, and `scheduler`.)*

---

## Step 3 — Redis (Upstash Recommended)

1. Create a Redis database on **Upstash** (`ap-south-1` / Mumbai or closest region to your API host).
2. Enable TLS (enabled by default on Upstash).
3. Copy:
   - `REDIS_HOST` (e.g. `xxx.upstash.io`)
   - `REDIS_PORT` (`6379`)
   - `REDIS_PASSWORD`
4. Confirm plan supports `EVAL` Lua scripting (Upstash supports it).
5. **If using a non-Upstash TLS Redis** (e.g., Redis Cloud / Railway TLS Redis FQDN): also set `REDIS_ALLOW_CUSTOM_HOST=true` and optional `REDIS_USERNAME=default`. Never use an IP address or `localhost`.

---

## Step 4 — Cloudflare R2 Private Bucket (Proof Media)

1. In Cloudflare Dashboard → **R2** → Create bucket: `risecircle-stage-proofs` (region: auto / APAC).
2. **Keep public access OFF** (no `r2.dev` subdomain, no custom public domain).
3. **Do NOT enable object versioning** (per `D21`/`S67`, hard deletes must be irreversible).
4. Create an **R2 API Token** with **Object Read & Write** scoped **only** to `risecircle-stage-proofs`.
5. Save:
   - `STORAGE_BUCKET=risecircle-stage-proofs`
   - `STORAGE_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
   - `STORAGE_REGION=auto`
   - `STORAGE_ACCESS_KEY_ID`
   - `STORAGE_SECRET_ACCESS_KEY`
6. Check CORS on the bucket if needed (Android direct `PUT` does not require browser CORS, only HTTPS port 443).

---

## Step 5 — Resend Email (Real Gmail OTP Delivery)

1. Create a free account at <https://resend.com>.
2. **Domains → Add Domain** (e.g. `yourdomain.com` or `mail.yourdomain.com`).
   - Add the exact **SPF (`TXT`)**, **DKIM (`TXT`)**, and **DMARC (`TXT`)** DNS records Resend gives you in your domain registrar/Cloudflare DNS.
   - Wait until Resend shows **Verified**. *(Without a verified domain, Resend's sandbox sender only delivers to your own signup email — real users' Gmail addresses will be rejected.)*
3. **API Keys → Create API Key** (permission: **Sending access**, scoped to your verified domain).
4. Save:
   - `MAIL_ADAPTER=resend`
   - `RESEND_API_KEY=re_...`
   - `MAIL_FROM=no-reply@yourdomain.com`

---

## Step 6 — Firebase Project & FCM Credentials

1. Open <https://console.firebase.google.com> → **Create project** (e.g., `risecircle-stage`).
2. **Project Settings → Your apps → Add Android app**:
   - Android package name: **`dev.risecircle.shell`** (exact match — do NOT use `.local`!).
   - Download **`google-services.json`** and place it at:
     `C:\Users\Abhishek\Desktop\GrowCircle2.0\Risecircle-android\android\app\google-services.json`
     *(Already gitignored — never commit!)*
3. **Project Settings → Service accounts → Generate new private key**:
   - Download the JSON key file.
   - Minify it into a single line (without printing it in logs) for `FCM_SERVICE_ACCOUNT_JSON`.
   - Store securely — never commit!
4. Keep **Firebase Cloud Messaging API (V1)** enabled (default on new projects).

---

## Step 7 — Deploy 3 Services on Railway or Render

Build all 3 services from **`backend/Dockerfile`** (root directory: `backend`):

| Service | Start Command | Public Ingress? | Replicas |
| --- | --- | --- | --- |
| **`api`** | `python -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers --timeout-graceful-shutdown 30` | **YES** (HTTPS domain, supports WSS) | 1 (stage) / 2 (prod) |
| **`worker`** | `python -m app.jobs worker` | **NO** | 1 |
| **`scheduler`** | `python -m app.jobs scheduler` (always-on) **or** Cron Job `* * * * *`: `python -m app.jobs scheduler --once` *(fits Northflank $0 Sandbox!)* | **NO** | **1 only** |

> [!WARNING]
> **Dockerfile `HEALTHCHECK` & `CMD` note:** The image's default `CMD` includes `--proxy-headers` (matching `api` above), and `ffmpeg`/`ffprobe` are installed in the runtime image for video proof sanitization (verify locally with `docker run --rm --entrypoint ffmpeg <image> -version`). Because `create_app()` does not expose `/health/live` (and `Boundary` enforces `Host == RISECIRCLE_HTTP_HOST`), configure Railway/Render to use **TCP healthcheck on port 8000** for `api`, and **disable HTTP healthcheck** on `worker` and `scheduler` (background processes have no listening port).

### Environment Variables Per Service

Reference [backend/.env.stage.example](backend/.env.stage.example):

| Variable | `api` | `worker` | `scheduler` | Notes |
| --- | :---: | :---: | :---: | --- |
| `APP_ENV=stage` | Required | Required | Required | |
| `APP_SECRET` | Required | Required | Required | 64-hex secret #1 |
| `LIMIT_HMAC_KEY` | Required | Optional | Optional | 64-hex secret #2 (distinct!) |
| `OTP_HMAC_KEY` | **Required** | **Required** | — | 64-hex secret #3 (distinct from #1 & #2!; used by `api` for register/verify/reset/delete OTP & `worker` for email stamping) |
| `REFRESH_HMAC_KEY` | **Required** | — | — | 64-hex secret #4 (distinct from #1 & #2!) |
| `RISECIRCLE_HTTP_HOST` | Required | — | — | Hostname only, no `https://` |
| `SAFETY_LIMIT_PER_MINUTE` | Required | — | — | Default `120` |
| `TRUSTED_PROXY_CIDRS` | Optional | — | — | Railway/Render proxy CIDR only (never `0.0.0.0/0`) |
| `JWT_ACTIVE_KID` | Required | — | — | e.g. `stage-2026-01` |
| `JWT_PRIVATE_KEY` | Required | — | — | RSA-2048 private PEM (multiline or literal `\n`) |
| `JWT_PUBLIC_KEYS` | Required | — | — | JSON `{kid: public_pem}` (multiline or literal `\n`) |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_SSLMODE` | Required | Required | Required | `verify-full` default |
| `DB_API_PASSWORD` | **Required** | **FORBIDDEN** | **FORBIDDEN** | Isolated role! |
| `DB_WORKER_PASSWORD` | — | **Required** | **Required** | Isolated role! |
| `DB_MIGRATOR_PASSWORD` | **FORBIDDEN** | **FORBIDDEN** | **FORBIDDEN** | One-shot migration only |
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD` | Required | — | — | Add `REDIS_ALLOW_CUSTOM_HOST=true` if non-Upstash |
| `STORAGE_*` (bucket/endpoint/region/keys) | **Required** | **Required** | — | Upload signing + proof GET (`api`) & validate/purge (`worker`) |
| `MAIL_ADAPTER`, `RESEND_API_KEY`, `MAIL_FROM` | — | **Required** | — | Real Gmail OTP |
| `FCM_ADAPTER=http_v1`, `FCM_SERVICE_ACCOUNT_JSON` | — | **Required** | — | Real push delivery |

Set your custom domain (or Railway/Render HTTPS hostname) on `api`, and set `RISECIRCLE_HTTP_HOST` to that exact hostname.

---

## Step 8 — Build Signed Release APK & Sideload

### 8.1 Create Upload/Sideload Keystore Once (Never Commit)

```powershell
keytool -genkeypair -v -keystore "$env:USERPROFILE\risecircle-stage.jks" `
  -alias risecircle -keyalg RSA -keysize 2048 -validity 10000
```

### 8.2 Build Signed Release APK

Confirm `android\app\google-services.json` is in place, then run from `C:\Users\Abhishek\Desktop\GrowCircle2.0\Risecircle-android`:

> [!NOTE]
> The 3 Firebase transitive POM checksums on `:app:releaseRuntimeClasspath` (`firebase-installations-interop-17.1.0.pom`, `transport-backend-cct-3.1.8.pom`, `transport-runtime-3.1.8.pom`) are already refreshed in `android/gradle/verification-metadata.xml` (commit `08dc75d`). **Do not redo.**

```powershell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
$env:RISE_RELEASE_ORIGIN = "https://<YOUR_API_HOST>"
$env:RISE_PROOF_UPLOAD_HOSTS = "*.r2.cloudflarestorage.com,*.amazonaws.com"
$env:RISE_KEYSTORE_PATH = "$env:USERPROFILE\risecircle-stage.jks"
$env:RISE_KEYSTORE_PASSWORD = "<YOUR_KEYSTORE_PASSWORD>"
$env:RISE_KEY_ALIAS = "risecircle"
$env:RISE_KEY_PASSWORD = "<YOUR_KEY_PASSWORD>"

.\android\gradlew.bat -p android --no-configuration-cache --console=plain :app:assembleRelease
```

APK output:
`C:\Users\Abhishek\Desktop\GrowCircle2.0\Risecircle-android\android\app\build\outputs\apk\release\app-release.apk`

*(Optional official Firebase Gradle plugin: if you prefer `com.google.gms.google-services:4.4.3` over the built-in zero-dependency `generateFirebaseValues` task, add it in `android/app/build.gradle.kts` and run `.\android\gradlew.bat -p android --write-locks` while online.)*

### 8.3 Sideload to a Real Android Device

Enable **Developer Options → USB Debugging** on the phone, connect via USB:

```powershell
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
& $adb devices
& $adb install -r "C:\Users\Abhishek\Desktop\GrowCircle2.0\Risecircle-android\android\app\build\outputs\apk\release\app-release.apk"
```

---

## Step 9 — Post-Deploy Smoke Test

Run every step in [SMOKE_TEST_CHECKLIST.md](SMOKE_TEST_CHECKLIST.md) using **2 real phones** and **2 real Gmail accounts**.
