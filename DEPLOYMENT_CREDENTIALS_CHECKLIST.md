# RiseCircle Deployment Credentials & Pre-Flight Checklist (Option B — Staging)

> **Purpose:** Single master checklist of every key, credential, account, link, and check required before marking staging deployment "working".
> **Rule:** Never commit real secrets or paste them into chat/GitHub. Store all values in your password manager / private local note only.
> **Approved envelope:** [D22 Amendment 1](docs/decisions/D22.md) (Railway/Render + managed PG17 + Upstash Redis + Cloudflare R2 + Resend + Firebase FCM; AWS remains prod target, Terraform offline until `P3`).

---

## A. Local Secrets to Generate (One-Time)

Generate locally and save to your password manager (**discard any values ever pasted into chat**):

- [ ] **4 distinct 64-hex secrets** (`1..4 | ForEach-Object { python -c "import secrets; print(secrets.token_hex(32))" }`):
  - `APP_SECRET` (`api`, `worker`, `scheduler`)
  - `LIMIT_HMAC_KEY` (`api` required; must differ from `APP_SECRET`)
  - `OTP_HMAC_KEY` (`api` & `worker` required; must differ from `APP_SECRET` & `LIMIT_HMAC_KEY`)
  - `REFRESH_HMAC_KEY` (`api` required; must differ from `APP_SECRET` & `LIMIT_HMAC_KEY`)
- [ ] **3 distinct DB role passwords** (`1..3 | ForEach-Object { python -c "import secrets; print(secrets.token_hex(24))" }`):
  - `DB_MIGRATOR_PASSWORD` (one-shot Alembic CLI only — **never** on `api`/`worker`/`scheduler`)
  - `DB_API_PASSWORD` (`api` **only** — forbidden on `worker`/`scheduler`)
  - `DB_WORKER_PASSWORD` (`worker` & `scheduler` **only**)
  - *(Roles `rise_owner` and `restricted_admin` are `NOLOGIN` — no password needed.)*
- [ ] **RS256 JWT keypair (2048-bit RSA)**:
  - `JWT_ACTIVE_KID` (e.g. `stage-2026-01`)
  - `JWT_PRIVATE_KEY` (`api` only; multiline PEM or literal `\n` both supported)
  - `JWT_PUBLIC_KEYS` (`api` only; JSON map `{"stage-2026-01":"<public_pem>"}`)
- [ ] *(Optional)* `PUSH_TOKEN_KEY` (if blank, `APP_SECRET` is used automatically)

---

## B. Managed PostgreSQL 17 (Railway / Neon / Supabase / Render)

- [ ] Provider account + project created
- [ ] PostgreSQL **17** confirmed (required by `backend/migrations/env.py` check `server_version_info[0] == 17`)
- [ ] Connection details saved: `DB_HOST`, `DB_PORT` (`5432`), `DB_NAME` (e.g. `railway` or `rise_stage`), `DB_SSLMODE` (`verify-full` default; `require` allowed in `stage` only), admin `PGUSER`/`PGPASSWORD`
- [ ] Provider browser **SQL Console** (or `psql`) access confirmed
- [ ] Custom roles created cleanly: `rise_owner`, `restricted_admin`, `migrator`, `api`, `worker` (+ `GRANT rise_owner TO migrator;` + `GRANT CONNECT ON DATABASE <DB_NAME> TO migrator, api, worker;`)
  - **If `CREATE ROLE` fails → STOP and switch provider** (Neon / Railway / Supabase allow custom roles)
- [ ] One-shot Alembic run succeeded with `MIGRATOR_ALLOW_REMOTE=true` and `DB_MIGRATOR_PASSWORD` → confirm head is **`s67_001`**

---

## C. Upstash Redis (or Custom TLS Redis)

- [ ] Redis database created in `ap-south-1` (Mumbai) or closest region, **TLS ON**
- [ ] Saved from **TCP / Connect** section (not REST): `REDIS_HOST` (`*.upstash.io`), `REDIS_PORT` (`6379`), `REDIS_PASSWORD`
- [ ] *(If using Upstash, leave `REDIS_ALLOW_CUSTOM_HOST` unset. Only set `REDIS_ALLOW_CUSTOM_HOST=true` for a non-Upstash verified-TLS FQDN.)*

---

## D. Cloudflare R2 (Private Proof Media Storage)

- [ ] Bucket created: `risecircle-stage-proofs`
- [ ] **Public access OFF** (no `r2.dev` subdomain / custom public domain)
- [ ] **Object versioning OFF** (hard deletes must be irreversible per `D21`/`S67`)
- [ ] R2 API Token created with **Object Read & Write** scoped to `risecircle-stage-proofs` only
- [ ] Saved: `STORAGE_ADAPTER=s3`, `STORAGE_BUCKET`, `STORAGE_ENDPOINT_URL` (`https://<ACCOUNT_ID>.r2.cloudflarestorage.com`), `STORAGE_REGION=auto`, `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY`
- [ ] **Wired on BOTH `api` AND `worker`** (upload URL signing + proof GET + sanitize + orphan/purge sweeps)

---

## E. Resend (Real Gmail OTP Delivery)

- [ ] Account created at <https://resend.com>
- [ ] API key created (`RESEND_API_KEY=re_...`, Sending access)
- [ ] `MAIL_ADAPTER=resend`, `MAIL_FROM=no-reply@<your-verified-domain>`
- [ ] **Domain DNS verified** (SPF, DKIM, DMARC `TXT` records verified inside Resend)
  - *Dev-mode caveat:* Without a verified domain, Resend only sends to your own signup email — friends' Gmail addresses will be rejected.

---

## F. Firebase (Android Push Notifications)

- [ ] Firebase project created (`risecircle-stage`)
- [ ] Android app registered with exact package name **`dev.risecircle.shell`** *(NOT `.local`)*
- [ ] `google-services.json` downloaded → placed at `android/app/google-services.json` (gitignored, never commit)
- [ ] Service account private key JSON generated → minified single-line JSON set as `FCM_SERVICE_ACCOUNT_JSON` on `worker` with `FCM_ADAPTER=http_v1`

---

## G. Hosting (Railway or Render — 3 Services from `backend/Dockerfile`)

- [ ] Repo connected: `Abhishek-Singh-Git/Risecircle-android` (branch `main`, root directory `backend`)
- [ ] **`api`** service:
  - Start command: `python -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers --timeout-graceful-shutdown 30` (matches Dockerfile default `CMD`)
  - Public HTTPS domain assigned (supports WSS)
  - **TCP healthcheck on port `8000`** (do NOT use HTTP `/health/live`)
  - `1` replica (stage)
- [ ] **`worker`** service:
  - Start command: `python -m app.jobs worker`
  - No public ingress, **healthcheck OFF**, `1` replica
- [ ] **`scheduler`** service (or Cron Job):
  - Always-on: `python -m app.jobs scheduler` — **OR** free Cron Job (`* * * * *`): `python -m app.jobs scheduler --once` *(fits Northflank $0 Developer Sandbox: 2 services + 1 cron job!)*
  - No public ingress, **healthcheck OFF**, **exact `1` replica only**
- [ ] All env vars set per [DEPLOYMENT_RUNBOOK.md](DEPLOYMENT_RUNBOOK.md) Step 7 table (including `REFRESH_HMAC_KEY`, `OTP_HMAC_KEY`, `TRUSTED_PROXY_CIDRS` if proxy CIDR known, `STORAGE_*` on both `api` and `worker`)
- [ ] Real public HTTPS hostname saved to:
  - `RISECIRCLE_HTTP_HOST` (hostname only, **no** `https://`)
  - Android `RISE_RELEASE_ORIGIN` (**with** `https://`)

---

## H. Android Signed Release APK (After `api` Is Live)

- [ ] Local keystore generated once (`$env:USERPROFILE\risecircle-stage.jks`, never commit)
- [ ] Env vars set for build: `RISE_KEYSTORE_PATH`, `RISE_KEYSTORE_PASSWORD`, `RISE_KEY_ALIAS=risecircle`, `RISE_KEY_PASSWORD`, `RISE_RELEASE_ORIGIN=https://<real-api-host>`, `RISE_PROOF_UPLOAD_HOSTS=*.r2.cloudflarestorage.com`
- [ ] `android/gradle/verification-metadata.xml` already contains the 3 Firebase transitive POM checksums (`08dc75d`) — **do not redo**
- [ ] `.\android\gradlew.bat -p android --no-configuration-cache --console=plain :app:assembleRelease` succeeds
- [ ] `adb install -r android\app\build\outputs\apk\release\app-release.apk` installed on real phone

---

## I. External Verification Checks Before Calling Deploy "Working"

- [ ] SQL console role creation succeeds for all 5 roles
- [ ] Alembic head confirmed = **`s67_001`**
- [ ] `api` TCP port `8000` reachable over HTTPS domain
- [ ] **One real photo upload to Cloudflare R2 succeeds** (verifies presigned conditional PUT headers `ChecksumSHA256` + `IfNoneMatch: *` + `ChecksumMode=ENABLED` — if R2 rejects a header, stop and adjust `backend/app/adapters/storage/s3.py`)
- [ ] Real video proof upload (`MP4`, ≤10s) sanitizes cleanly with container `ffmpeg`/`ffprobe`
- [ ] Real Gmail receives OTP email via Resend
- [ ] Real Android device receives FCM push notification while backgrounded
- [ ] [SMOKE_TEST_CHECKLIST.md](SMOKE_TEST_CHECKLIST.md) passed end-to-end on 2 real phones / 2 real Gmail accounts

---

## Repo Housekeeping Note (Non-Blocking)

- `reel-output/` (~27 MB video & PNGs) was committed in `08dc75d`. It does **not** affect deployment or builds — leave for now and clean up in a separate commit later.
