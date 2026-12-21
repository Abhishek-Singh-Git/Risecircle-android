# S68 Incident & Alert Runbook (Staging)

- **Decision basis:** `docs/decisions/D22.md` (`APPROVED`, 2026-12-21)
- **Owner / rota:** `Abhishek Singh` (best-effort single-owner business-hours for staging; formal 2-person / 24×7 rota deferred to production / `P3`).
- **Region:** `ap-south-1` (Mumbai)
- **Sinks:** Offline/local sink only until `P3` authorizes CloudWatch/Sentry provisioning.

## Alert Rules & First Response

| Alert | Threshold | Severity | Immediate Action |
| --- | --- | --- | --- |
| `http_5xx_high` | 5xx > 1% for 5 min | warning | Check recent image digest, halt rollout, inspect sanitized `request_id` logs. |
| `db_pool_high` | pool ≥ 80% for 5 min | warning | Check active queries/locks, verify task count × 5 ≤ 75% `max_connections`. |
| `ws_drops_high` | socket drops > 10% in 5 min | warning | Verify ALB idle timeout, graceful drain, and Redis/network stability. |
| `critical_job_failed` | > 0 | critical | Inspect dead-letter/lease state for erasure, purge, email, or reconciliation jobs. |
| `purge_breach` | > 0 | critical | Pause new media uploads if unpurged proof exceeds SLA; drain purge queue. |
| `ledger_mismatch` | > 0 | critical | Freeze weekly close if active; run idempotent day reconciliation and audit. |

## Privacy Rules

- Never log raw emails, JWTs, bearer tokens, Argon2id hashes, SQL arguments, media object keys, or usage app lists.
- Preserve `request_id` across API and jobs; drop high-cardinality user labels (`user_id`, `email`, `attempt_id`) from metrics.
- Collector outages must **fail open** without impacting user requests.
