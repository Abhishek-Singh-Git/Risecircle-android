# Security requirements

## Release risk raised at S01

**Owner review requested now.** Obtain written clearance for the actual adult peer monitoring and last-activity design on the intended distribution channel (P1). Demonstrate supported, reversible temporary app control on physical devices, including withdrawal and recovery (P2). Neither has evidence. Both block launch. Consent alone cannot close these gates. Preserve the mandatory scope pending an explicit owner decision.

P3 is separate. No real operator credentials, deployments, spending, infrastructure or live integrations are approved. Keep real peer telemetry and enforcement disconnected.

## Installed S01 controls

The parser rejects missing or invalid modes, absent production secrets, obvious placeholders and repeating filler. No secret is generated or read from a file. Formatting settings omits the secret. Format checks cannot establish randomness. Use operator-generated random bytes. Never serialize or log the settings object or exception locals.

The runner passes only selected system variables to child processes and prints fixed check labels, exit codes and counts. It strips application secrets and test overrides. Secret files, local state, signing material and generated artifacts are ignored. Ignore rules cannot protect a deliberately tracked secret. Review staged files before publication.

The workflow uses push and unprivileged pull_request events, read-only contents, no supplied secrets, no persisted checkout credentials and no shared dependency cache. Actions use full reviewed commit IDs. The uv bootstrap and dependency installs require hashes and wheels. Never provide deployment or repository secrets to fork code. The workflow has been checked locally. There is no hosted run evidence.

## Planned server policy

Deny by default. For every action and sensitive delivery recheck the live session, ownership or explicit delegated scope, membership, object relationship and current consent. Never authorize from Android, supplied user IDs, totals, stale tokens or queued messages. Prioritize revocation. Suppress locally at once, retry withdrawal first after reconnection and deny sensitive access while authority is uncertain.

Use Argon2id, short-lived JWT access tokens, rotated refresh credentials, HTTPS, private admin access through workforce OIDC and anti-abuse limits. Centralize soft-delete filtering. Hard-delete proof without retained copies. Appeals only use written statements, decision history and timestamps.

## Threat register

| Threat | Required control and evidence | State |
| --- | --- | --- |
| Wrong deployment mode or exposed secret | Strict parsing, redacted errors and negative tests | Local checks passed |
| Compromised dependency or fork | Hash locks, least privilege, no secrets, no writable checkout token | Local fault checks and workflow review passed. Hosted execution unverified. |
| Coercive observation or stuck restriction | Current narrow grants, revoke-first handling and physical recovery tests | P1 and P2 open |
| Forged actor, credit or stale recipient | Service checks, forced RLS, live delivery checks and adversarial tests | Planned |
| Proof surviving deletion | Purge private objects and derivatives, exclude backups, test restore | Planned |
| Operator abuse or unbounded spend | Private identity, scoped audit and operator sign-off | P3 open |
