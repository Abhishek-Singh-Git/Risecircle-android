# S76 / S77 Integrated RC & GO / NO-GO Checklist

- **Current recommendation:** **`NO-GO`** (read-only assessment; `P1`, `P2`, `P3`, signing keys, physical device matrix, and live staging/load/DR drills are still outstanding).
- **Important:** Even a future `GO` requires separate explicit human deployment authorization. Never auto-publish.

## Local build boundary, 2026-12-25

The disposable emulator package ends in `.local`. Its generated loopback certificates, Mailpit, synthetic accounts and fake FCM adapter are test-only. The [local journey](../../../quality/evidence/LocalSession.md) does not satisfy staging or signed release evidence. Check the production ASGI image includes the locked WebSocket implementation and exercise authenticated WSS reconnect and session revocation on staging before accepting the release candidate. Verify neither session certificate nor a loopback endpoint is configured for distribution. No rollout has been authorized by this test run.

## Release Readiness Matrix

| Gate | Requirement | Current State |
| --- | --- | --- |
| Product & engineering decisions | `D01`–`D22` approved | **`PASS`** (all 22 `APPROVED`, 2026-12-21) |
| Backend core through `S66` + `S67`/`S68` offline | Tests, migrations, privacy checkpoint, Dockerfile, Terraform validate, observability | **`PASS`** (offline/Docker verified) |
| Manual emulator drills (`S20`–`S61`) | Owner runs `ops/runbooks/manual-drills/README.md` | **`PENDING`** (owner-run) |
| UI/UX & accessibility review | Screens, TalkBack, 200% font scale, screenshots | **`DEFERRED`** (future GUI phase) |
| `S69` signed AAB & SBOM | Owner upload/app signing keys, bundletool, 16 KB check | **`BLOCKED`** (`P3` / signing keys) |
| `S70` live staging integrations | Real AWS/SES/FCM/Upstash/S3/IdP on physical devices | **`BLOCKED`** (`P3` staging) |
| `S71` k6 load & PITR DR drill | Measure `D22` envelope, RTO ≤ 60m, RPO ≤ 15m, erasure replay | **`BLOCKED`** (`P3` / disposable staging) |
| `S72` / `P1` peer monitoring clearance | Written Play policy + qualified legal/privacy sign-off | **`BLOCKED`** (`P1`) |
| `S74` / `P2` Android enforcement authority | Physical multi-OEM matrix + policy clearance | **`BLOCKED`** (`P2`) |
| `S73` / `S75` / `S76` full integrated RC | Exact signed SHA, min/mid/current API, ≥2 OEMs | **`BLOCKED`** (`P1` + `P2` + `P3`) |
