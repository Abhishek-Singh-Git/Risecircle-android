# Account Deletion Runbook (S64 / S65)

## Two Entry Paths, One Accountable Workflow

Both entry paths call `erasure.begin_deletion(...)` and enqueue `erasure.cascade.requested` -> `erasure.cascade.run`:

1. **In-app (`Account -> Delete account`)**
   - Preflight: `GET /v1/me/deletion-impact` (lists active owned circle blockers).
   - Submit: `POST /v1/me/deletion` with fresh password confirmation.
   - Local wipe on `202`: revokes session state, clears refresh vault, cancels WorkManager jobs, clears `risecircle.db`, clears push prefs and notification tray, and pops the protected back stack.
   - Offline behavior: never reports deletion as complete on `Unavailable` or `Unknown`.

2. **Public web (`/delete-account`)**
   - `GET /delete-account`: information + CSRF-protected email form (`no-store`, `DENY` framing, `no-referrer`). Never deletes on `GET`.
   - `POST /delete-account/request`: rate-limited, generic `202` response (no account enumeration), sends 6-digit `account_deletion` OTP (10 min TTL).
   - `POST /delete-account/verify`: atomic OTP verification (max 5 attempts) -> issues single-use `erasure.web_deletion_grants` token (`<= 5 min` TTL) or reveals owned-circle blockers (`409`) only after inbox ownership is proven.
   - `POST /delete-account/confirm`: requires explicit `confirm_irreversible=yes`, consumes single-use grant under principal lock, re-checks owned circles, starts shared cascade, and displays the one-time receipt token.

## Checking Status

- **Preferred (header, never in URL/logs):** `GET /v1/erasure-status` with header `X-Erasure-Receipt: <receipt_token>` (`Cache-Control: no-store`; `404` for missing, duplicate, malformed, unknown, or expired receipts).
- **S64 compatibility route:** `GET /v1/erasure/receipts/{receipt_token}` (preserved unchanged).

## Lost Device Procedure

1. Direct the user to `/delete-account` from any browser.
2. Require inbox verification via the 6-digit `account_deletion` code.
3. If the user forgot their password, the web path does **not** require a password — only verified email ownership and explicit confirmation.
4. If the user leads active circles, instruct them to recover their password via app recovery, sign in to transfer ownership or disband each active circle, then restart deletion.

## Partial Purge / Stuck Cascade Recovery

1. Inspect `erasure.erasure_requests` and `erasure.erasure_tasks` under `rise_owner` (never expose raw tokens or PII in tickets).
2. Re-run `erasure.cascade.run` / `execute_erasure_cascade(session, request_id=...)` — every handler step in `CASCADE_HANDLERS` is idempotent.
3. Verify `identity.principals.state = 'tombstone'` and confirm `GET /v1/erasure-status` reports `status: "completed"`.
4. Confirm expired/consumed grants are purged by `erasure.purge_expired_web_deletion_grants(limit)` within 24 hours (D21).
