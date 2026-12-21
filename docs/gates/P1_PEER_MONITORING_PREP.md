# P1 Prep Packet — Permissible Peer Monitoring & Privacy Clearance

- **Status:** `DRAFT — NOT APPROVED` (launch and `S72`/`S73`/`S75`–`S77` remain **BLOCKED** until written external review + owner sign-off)
- **Decision context:** `D08`, `D09`, `D10`, `D11`, `D12`, `D18` (all `APPROVED` 2026-12-21 — internal rules only; owner approval **cannot** waive store/legal rules)
- **Target region:** `ap-south-1` (Mumbai) per `D22`
- **Primary policy URLs to verify against current text:**
  - Google Play Permissions / Usage Access & Monitoring: `https://support.google.com/googleplay/android-developer/answer/9888380`
  - Google Play User Data & Prominent Disclosure: `https://support.google.com/googleplay/android-developer/answer/10144311`

## 1. Compliance Checklist (Must All Be Verified Written-Clear)
- [ ] Play Store policy confirms adult opt-in peer accountability monitoring is permitted (no deceptive parental/enterprise claim).
- [ ] Prominent in-app disclosure + explicit consent (`D08` off-by-default scopes, `D10` total-includes-hidden disclosure).
- [ ] Zero stealth collection, zero background egress without active grant, immediate revocation purge.
- [ ] Data Safety form accurately declares every transmitted field, purpose, recipient, and retention window (`D21`).
- [ ] Privacy policy published at public HTTPS URL matching `S65` web deletion URL.
- [ ] Qualified legal/privacy counsel review covering applicable data-protection law (e.g., DPDP Act 2023 if operating in India / GDPR if EU).

## 2. Per-Signal Purpose & Retention Inventory

| Signal | Granularity | Recipient | Purpose | Retention (`D21`) |
| --- | --- | --- | --- | --- |
| `app_usage` / `usage_days` | Per-day seconds (hidden apps masked) | Authorized circle helper (`D08` grant only) | Daily distraction pacing & bonus (`D11`/`D18`) | 30 d (raw device ≤ 48 h) |
| `last_used` / `unlocked` / `active` | Timestamp + freshness + source | Authorized circle helper (`D08` grant only) | Separate activity indicators (`D10`) | 30 d |
| `activity_logs` (private goals) | Integer count/minutes | **Owner only** (never friends) | Private streaks (`D04`) | Until deletion |
| Proof media | Single stream (`D15`) | Assigned reviewer only | One-time verification | Immediate purge (zero backups) |

## 3. Exact Questions Owner / Reviewer Must Answer
1. Does current Google Play policy allow adult opt-in peer sharing of `UsageStatsManager` summaries outside parental-control / enterprise categories?
2. Which jurisdictions/regions are authorized at launch (India-only vs global), and what statutory retention/consent rules apply?
3. If Play Store restricts *any* signal (`last_used`, `unlocked`, `active`, or named-app usage), record **NO-GO** for that signal rather than attempting a sideload workaround.
4. Who signs off (name, credentials/role, date, expiry/re-review trigger)?
