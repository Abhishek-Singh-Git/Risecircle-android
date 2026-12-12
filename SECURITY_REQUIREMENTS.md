# Security requirements

## Release risk raised at S01

**Owner review requested now.** Obtain written clearance for the actual adult peer monitoring and last-activity design on the intended distribution channel (P1). Demonstrate supported, reversible temporary app control on physical devices, including withdrawal and recovery (P2). Neither has evidence. Both block launch. Consent alone cannot close these gates. Preserve the mandatory scope pending an explicit owner decision.

P3 is separate. No real operator credentials, deployments, spending, infrastructure or live integrations are approved. Keep real peer telemetry and enforcement disconnected.

## S01 controls to verify

Fail closed on missing or invalid environment and production defaults. Avoid logging settings, secret contents or raw environment input. Ignore signing material, secrets and generated state. Pin supply-chain inputs, minimize permissions, use no fork secrets or persistent checkout credentials and never run untrusted changes through a privileged workflow.

## Planned server policy

Deny by default. For every action and sensitive delivery recheck the live session, ownership or explicit delegated scope, membership, object relationship and current consent. Never authorize from Android, supplied user IDs, totals, stale tokens or queued messages. Prioritize revocation. Suppress locally at once, retry withdrawal first after reconnection and deny sensitive access while authority is uncertain.

Use Argon2id, short-lived JWT access tokens, rotated refresh credentials, HTTPS, private admin access through workforce OIDC and anti-abuse limits. Centralize soft-delete filtering. Hard-delete proof without retained copies. Appeals only use written statements, decision history and timestamps.

## Threat register

| Threat | Required control and evidence | State |
| --- | --- | --- |
| Wrong deployment mode or exposed secret | Strict parsing, redacted errors and negative tests | S01 verification pending |
| Compromised dependency or fork | Hash locks, least privilege, no secrets, no writable checkout token | S01 review pending |
| Coercive observation or stuck restriction | Current narrow grants, revoke-first handling and physical recovery tests | P1 and P2 open |
| Forged actor, credit or stale recipient | Service checks, forced RLS, live delivery checks and adversarial tests | Planned |
| Proof surviving deletion | Purge private objects and derivatives, exclude backups, test restore | Planned |
| Operator abuse or unbounded spend | Private identity, scoped audit and operator sign-off | P3 open |
