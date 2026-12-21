# S69 Release Candidate & Compatibility Runbook

- **Status:** `DRAFT / OFFLINE PREP` (requires owner-controlled signing keys + `P3` before any signed staging/production AAB)
- **Single-revision rule:** Build backend immutable ECR digest and Android AAB from the exact same Git commit SHA.

## Pre-Release Gate Checklist
- [ ] Zero unapproved Android permissions; Data Safety declaration complete and current.
- [ ] Separate `debug` / `stage` / `release` application IDs and hosts (zero debug trust, cleartext, or test bindings in `release`).
- [ ] R8 shrink enabled with protected mapping archive; verify 16 KB page-size compatibility where applicable.
- [ ] Separate upload key and Play App Signing key (never stored in Git or CI cache).
- [ ] SBOM + vulnerability scan executed on container image and Gradle/uv dependency locks.
- [ ] OpenAPI diff confirms backward compatibility with the previous supported Android client.
- [ ] Expand-contract migration order verified (`N-1` API against expanded schema; zero destructive auto-downgrades).
- [ ] Test-signed staging AAB clearly labeled **NOT production-authorized**.
