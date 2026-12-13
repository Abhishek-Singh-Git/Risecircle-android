# S14 Auth Checkpoint & Maestro E2E Flows

This directory provides the S14 end-to-end authentication & revocation checkpoint:

- `test_auth_checkpoint.py`: Real PostgreSQL 17 (`s12_001`) + Redis 7.4.12 + Mailpit `v1.24.1` + production-style 2048-bit RS256 keys + dual TLS ASGI instances + spawned/restarted workers + proxy-dropped rotation response + reset-vs-refresh race + DB grant/revocation inspection.
- `maestro_auth_flow.yaml`: Pinned Maestro (`1.39.10`) UI journey exercising `Lab` -> `SignInScreen` -> `SignUpScreen` -> `RecoverRequestScreen` on emulator.

## Local Maestro Execution (Owner Windows Run)

With Maestro `1.39.10` installed and emulator booted with `dev.risecircle.shell` debug APK:

```powershell
maestro test quality/e2e/auth/maestro_auth_flow.yaml
```
