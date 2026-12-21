# S67 Deployment & Rollback Runbook (Staging)

- **Decision basis:** `docs/decisions/D22.md` (`APPROVED`, 2026-12-21)
- **Region:** `ap-south-1` (Mumbai)
- **Service owner:** `Abhishek Singh`
- **Budget ceiling:** `\$100/month` (AWS Budgets alerts at `50%` / `80%` / `100%`)
- **Staging rota:** Best-effort single-owner business-hours (formal 2-person / 24×7 rota deferred to production / `P3`)
- **Provisioning status:** **OFFLINE ONLY** — zero `terraform apply`, zero live AWS resources, and zero cloud spend until `P3` authorization.

## Separate Workloads

Deploy one immutable backend image digest across separately scoped ECS Fargate task roles:
- `api` (2 tasks, TLS only, graceful WebSocket drain, `--timeout-graceful-shutdown 30`)
- `worker` (2 tasks, outbox/jobs/erasure/purge)
- `scheduler` (1 task, fenced scheduling)
- `admin` (1 private task, OIDC/MFA allowlist only, no public ingress)
- `media-validator` (1 isolated task, no egress network, read-only rootfs, 512 MiB / 1.0 vCPU)
- `migrator` (ephemeral single migration task before rolling workloads)

## Environment Separation

Maintain strictly separate accounts/namespaces, KMS keys, Secrets Manager entries, Firebase projects, and Upstash Redis databases across `local`, `ci`, `staging`, and `production`. No production debug hosts or shared credentials.

## Connection & Safety Budgets

- PostgreSQL 17.6 (`5 + 0` overflow/process, `3 s` acquisition timeout, ≥ 25% headroom):
  - Peak staging app connections: `2×5 (api) + 2×5 (worker) + 1×5 (scheduler) + 1×5 (admin) + 2 (migrator) = 32` (`max_connections >= 43`).
- Redis / Upstash TLS: verified CA, `≤ 16` conns/process, `400 ms` connect / `500 ms` socket / `1 s` outer timeout.
- `SAFETY_LIMIT_PER_MINUTE = 120` (provisional; re-validate under `S71` k6 load test).

## Offline Verification Commands

```powershell
# Hardened backend image build (does not push or deploy)
docker build -t risecircle-backend:s67-local backend

# Terraform format & offline validate (no credentials or apply)
docker run --rm -v "${PWD}\ops\terraform:/tf" -w /tf hashicorp/terraform:1.9.8 fmt -check -recursive
docker run --rm -v "${PWD}\ops\terraform:/tf" -w /tf hashicorp/terraform:1.9.8 init -backend=false
docker run --rm -v "${PWD}\ops\terraform:/tf" -w /tf hashicorp/terraform:1.9.8 validate

# Offline policy assertions
cd backend
.\.venv\Scripts\pytest.exe -p no:cacheprovider tests/unit/test_s67_infra_policy.py -v
```

## Rollback & Recovery (Once P3 Authorizes Staging)

1. Halt rollout immediately on 5xx > 1% for 5 min, pool ≥ 80% for 5 min, unexpected socket drops > 10% in 5 min, failed migration, or purge breach.
2. Redeploy previous immutable ECR image digest (expand-contract schema compatibility guarantees rollback safety across `N-1`).
3. Never downgrade populated databases outside disposable test environments; repair forward.
4. For partial `terraform apply`, inspect state, revert the offending change via reviewed PR, and never delete encrypted RDS or KMS resources.
5. Re-run `S71` PITR restore drill before trusting backups (replay independent erasure journal before allowing reads).
