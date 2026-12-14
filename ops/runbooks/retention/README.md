# Retention & Erasure Runbook (D21 / S63)

## Retention Horizons (Non-Production Design Pending Privacy Review)
- **Pending registrations & expired email OTPs**: purged within 24 hours.
- **Raw device usage events (Android Room)**: purged on device after <=48 hours.
- **Daily usage & notification inbox**: 30 days.
- **Soft-deleted content (goals/logs)**: hidden immediately, purged in 30 days.
- **Group chat & ritual history**: 90 days.
- **Private goal history**: retained until account deletion.
- **Challenge, ranking, consent, safety & minimized audit history**: 180 days (gated on open disputes).
- **Accrued progression (`competition.xp_balances`, `competition.badge_grants`)**: retained as account state across normal history expiry.
- **Proof media**: immediate hard purge on confirm/expiry; zero proof backups.
- **Application logs**: 14 days.
- **Database backups**: 35 days; erasures must be replayed before any restore.

## Optional Features Audit (`O1`–`O5`)
All optional features (`O1`–`O5` / `C1`–`C5`) are omitted/unselected. No routes, workers, or tables exist for them; `assert_inventory_covers_metadata` enforces this in CI.
