# P3 Prep Packet — Staging Cloud, Budget, Signing Keys & Access Authorization

- **Status:** `DRAFT — NOT APPROVED` (zero live AWS provisioning, zero `terraform apply`, zero cloud spend, zero signing-key generation until explicit owner authorization)
- **Decision basis:** `docs/decisions/D22.md` (`APPROVED` 2026-12-21: `ap-south-1`, `Abhishek Singh`, `\$100/month` ceiling, 50/80/100% alerts, best-effort staging rota)

## 1. Cloud & Provider Accounts Required (Separate Staging vs Production)
- [ ] AWS account (`ap-south-1` Mumbai) with root MFA, IAM Identity Center/OIDC for GitHub Actions, AWS Budgets (`\$100/mo`, alerts at 50/80/100%).
- [ ] Remote encrypted Terraform state S3 bucket + DynamoDB lock table (uncomment `backend "s3"` in `ops/terraform/versions.tf` only after bootstrap).
- [ ] Upstash Redis (TLS + verified CA + Lua/EVAL script support, isolated staging database).
- [ ] Firebase project (staging FCM credentials, separate from production).
- [ ] AWS SES verified domain + sandbox/test recipient inbox (no outside recipients during `S70`).
- [ ] Private admin OIDC IdP with MFA + allowlist.

## 2. Signing-Key Management Plan (Owner-Controlled Only)
- Never generate, commit, or cache production signing keys in Git or CI.
- Maintain **separate** keys for: (a) staging test-signed AAB, (b) production upload key, (c) Play App Signing key.
- Store encrypted keystores and recovery codes in owner-controlled vault with MFA + documented backup.

## 3. Exact Authorizations Required Before Live Apply
1. Confirm exact AWS account ID for staging (`ap-south-1`) and authorize `\$100/month` spend ceiling.
2. Confirm test recipient email list for `S70` SES/alert sends and physical test devices for staging FCM.
3. Authorize remote Terraform state bootstrap and first reviewed `terraform plan` (no blind `apply`).
4. Confirm signing-key custodian and backup location prior to `S69` signed AAB builds.
