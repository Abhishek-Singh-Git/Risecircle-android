# FILE 00 - AI AUDIT INSTRUCTIONS (READ THIS FIRST)

You are an AI coding agent working on an Android app called "Social accountability & personal growth" (Kotlin + Jetpack Compose on Android, Python + FastAPI + PostgreSQL + Alembic on the backend).

The owner wants a DOCUMENTATION CHECKPOINT. The goal is to let the owner check whether the project is on the right path or whether something is being built that was never asked for.

This is NOT a build session.

---------------------------------------------------------------------
## 1. HARD RULES (NO EXCEPTIONS)
---------------------------------------------------------------------

### 1.1 DO NOT EXECUTE ANYTHING
- Do NOT run builds, tests, linters, formatters, type checkers or any script (no gradle, uv, pip, npm, pytest, ruff, mypy, scripts/verify, k6, maestro, etc.).
- Do NOT run migrations (no alembic upgrade/downgrade/revision), do NOT start or stop servers, Docker, Docker Compose, emulators, databases or Redis.
- Do NOT install, upgrade, add or remove dependencies. Do NOT touch lockfiles.
- Do NOT call the network, any cloud provider, Terraform, GitHub Actions, Firebase, AWS, Sentry or any third-party API. Do NOT deploy or provision anything.
- Do NOT run git commands that change state (no add, commit, push, pull, checkout, switch, stash, reset, rebase, merge, clean, tag).
- Do NOT run or follow any of the step prompts (S01-S77, O1-O5). They are described in FILE 02 for reference only.

### 1.2 DO NOT CHANGE ANY CODE OR CONFIG
- Do NOT create, edit, move or delete: Kotlin/Android files, Python files, SQL, Alembic migrations, tests, fixtures, Gradle files, pyproject, Dockerfiles, Terraform, CI workflows, scripts, .env files, generated files, contracts/openapi.json.
- Do NOT "fix" problems you find. REPORT them instead.
- Do NOT start, continue or "finish" any roadmap step. Do not start the next step.

### 1.3 WHAT YOU MAY READ (read-only)
- Read any file in the repository with a file-viewing tool.
- If you have no file-viewing tool, you may use ONLY read-only shell commands: ls, tree, cat, head, tail, grep, find, wc, and git status / git log / git diff / git show.
- Never read secrets for the purpose of copying them. If you meet a secret or credential, do not copy it into any document. Write "secret present at <path>" instead.

### 1.4 WHAT YOU MAY WRITE (ONLY THESE FILES)
You may create or edit ONLY these Markdown documents (create them if missing):

1. PROJECT_CONTEXT.md
2. ARCHITECTURE.md
3. DATABASE_SCHEMA.md
4. API_CONTRACTS.md
5. SECURITY_REQUIREMENTS.md
6. TESTING_STRATEGY.md
7. IMPLEMENTATION_STATUS.md
8. CHANGELOG.md
9. docs/AUDIT_REPORT.md (the only extra file allowed; if the repo has no docs/ folder, put it at the repo root as AUDIT_REPORT.md)

Anything else = forbidden. If you are unsure whether an action is allowed, assume it is NOT allowed and ask the owner.

### 1.5 HONESTY RULES
- Document only what you actually SEE in the repository. Cite the file path for every claim (example: "backend/app/domains/activity/service.py").
- Never invent tables, endpoints, files, test results, versions or decisions.
- Never write PASS. You cannot run tests in this session. If earlier PASS evidence already exists in IMPLEMENTATION_STATUS.md, keep it and cite where the evidence lives; do not re-certify it.
- Never mark a D01-D22 or C1-C5 rule as approved. Only the owner approves, and only by exact ID and wording stored in docs/decisions/. If docs/decisions/ has an approval, quote its path. Otherwise the rule is OPEN.
- Preserve existing correct content in the documents. Do not wipe a document and rewrite from scratch. Add, correct, and mark differences.
- Do not remove or hide inconvenient findings. Scope drift must be reported plainly.

---------------------------------------------------------------------
## 2. DOCUMENTS TO READ BEFORE YOU DO ANYTHING
---------------------------------------------------------------------

- FILE 01 (01_PRD_NOTES.md): the full product requirements in plain text: product, owner decisions, binding architecture, authorization rules, data/state map, risks, roadmap, tests, release checklist.
- FILE 02 (02_STEP_DIGESTS.md): what each of the 82 roadmap steps is supposed to deliver (scope, database, API, security, tests). Reference only.
- The repository itself (read-only) and its existing eight root documents.

---------------------------------------------------------------------
## 3. PROCEDURE
---------------------------------------------------------------------

### Step A - Understand
Read FILE 01 completely, then FILE 02. Memorize these points:
1. Stack is FIXED: Kotlin, Jetpack Compose, Python 3.12, FastAPI, PostgreSQL 17, SQLAlchemy 2 async + psycopg 3, Alembic, REST under /v1, plus WebSocket for committed-change hints, Upstash Redis, FCM, SES, private S3, Docker Compose, Terraform/ECS/RDS later. Modular monolith + workers, not microservices.
2. Roadmap is strictly linear: S01 -> S77. Optional O1-O5 are NOT selected.
3. Every D/C rule is OPEN until the owner approves it in writing.
4. Launch is BLOCKED (P1, P2, P3 unsatisfied). Real peer monitoring and real cross-app blocking may only appear at S73/S75; before that only fakes and synthetic fixtures.

### Step B - Inventory the repository (read-only)
List what exists: top-level folders, android/ modules and packages, backend/app domains/adapters/jobs/admin, migrations/versions chain, contracts/, ops/, quality/, scripts/, .github/workflows/, docs/decisions/, test folders, lockfiles (read versions from them, do not run anything).

### Step C - Map repository to roadmap
For every step S01-S77 (and O1-O5), decide one status using ONLY this vocabulary:

- NOT_STARTED = no trace in the repository.
- PARTIAL = some of the step's scope exists, not all.
- PRESENT_UNVERIFIED = the scope appears to exist in code, but no recorded evidence of tests/results exists.
- PRESENT_WITH_RECORDED_EVIDENCE = scope exists AND IMPLEMENTATION_STATUS.md (or CI artifacts in the repo) already records evidence. Cite the path. You are NOT re-verifying it.
- OUT_OF_ORDER = built before its "needs" (direct inputs) are done.
- BLOCKED_BY_OPEN_DECISION = depends on a D/C rule with no stored approval.
- NOT_IN_PRD = exists in the repository but no step describes it. This is the key category for finding unrequested work.
- CONFLICTS_WITH_PRD = exists but contradicts a binding rule (examples in section 4).

### Step D - Update the documents (see section 5 for what each file must contain)
Edit only the nine allowed files. Show "PLANNED (from PRD)" and "OBSERVED IN REPO" separately and never mix them.

### Step E - Write docs/AUDIT_REPORT.md (template in section 6)
This is what the owner will read first.

### Step F - Self-check, then STOP
Before finishing, confirm: no file outside section 1.4 was changed (if you can, run git status / git diff --name-only read-only and list the result), no command was executed beyond read-only ones, no step was started. Then give the owner a short summary and stop. Do not continue to the next step. Do not ask "shall I proceed?" and then proceed.

---------------------------------------------------------------------
## 4. RED FLAGS = LIKELY "NOT REQUIRED" OR "CONFLICTS WITH PRD"
---------------------------------------------------------------------

Report each one you find (with file path):

Scope the owner never authorized
- Payments, subscriptions, in-app purchases, money-like stakes or rewards, ads, any new business model.
- iOS or any non-Android client. A public social network, public profile search or lookup of users.
- A global leaderboard (rankings are per circle only).
- Direct messages, voice messages, file uploads or read receipts in chat. Chat is text-only group chat (1-2000 chars), with reactions only heart/clap/thumbs-up.
- Optional features O1-O5 (thank-you, voice note, kind comeback, recap card, real-life reward) built without written owner selection.
- Any D01-D22 rule implemented with values the owner did not approve (for example score curves, XP, badges, retention periods, caps) and not stored in docs/decisions/.

Stack violations
- A different language/framework/DB/ORM/identity provider (Expo, React Native, Flutter, Firebase database, Firebase Auth, SQLite or Mongo for backend, GraphQL, microservices, Node backend).
- Using SQLite in place of PostgreSQL for RLS/lock tests. Creating schema at app startup. Auto-generated/blind Alembic migrations. More than one Alembic head.
- Preview/alpha dependencies. Unpinned dependencies. New dependencies not recorded.
- Homegrown crypto or token logic. Secrets in the repo or in mobile code.

Privacy / safety violations (release blockers even if unfinished)
- Any storage, copy, thumbnail, log, backup or notification of proof/evidence after viewing. Proof stored in PostgreSQL. Evidence kept for disputes.
- Real peer telemetry (last used, unlocked, active, usage totals shared to a friend) or real cross-app blocking connected before S73/S75. Use of AccessibilityService, device admin or overlays to evade policy.
- Permissions implied by membership or rotation (membership must never grant observation rights). Any helper permission that defaults to ON.
- Client-awarded scores or client-supplied timestamps/totals trusted by the server.
- Missing-data treated as "0 minutes of usage" (unknown must stay unknown).
- An unreviewed pass shown as verified.
- Chat read receipts, or removed members still receiving private updates.

Process violations
- Steps built out of order, or checkpoints skipped.
- Stubs, empty screens, fake success responses, or calls to endpoints of future steps.
- A test deleted, skipped, snapshot-regenerated or replaced by a placeholder just to be green.
- Architecture drift: SQL in UI, a route bypassing authorization, services committing in repositories, cross-domain access to another domain's private tables, business logic in Compose.

---------------------------------------------------------------------
## 5. WHAT EACH DOCUMENT MUST CONTAIN AFTER YOUR UPDATE
---------------------------------------------------------------------

General format for all documents: plain Markdown, short sentences, tables allowed, every observed item tagged with (a) the roadmap step it belongs to, (b) a status from the vocabulary in Step C, (c) the file path where you saw it.

### PROJECT_CONTEXT.md
- Scope in one paragraph; list of mandatory capabilities; list of explicitly OUT-of-scope items (section 4).
- Decision register table D01-D22 and C1-C5: ID | topic | status (OPEN or APPROVED) | path of approval in docs/decisions/ if any | code that already depends on it.
- Gates P1, P2, P3: status and what evidence is missing. Launch verdict: BLOCKED/NO-GO unless the owner has stored evidence.
- Owner clarifications (see FILE 01, Part 1, "Binding owner clarifications").

### ARCHITECTURE.md
- Fixed stack table: PRD says vs. what the repo actually uses (versions from lockfiles).
- Repository layout: planned tree (from FILE 01, Part 2 "Repository contract") vs. actual tree. List folders/modules that exist but are not in the plan.
- Layering and dependency direction actually found: Android (Route/Screen/ViewModel/UiState/Action -> repository -> Retrofit) and backend (router -> schema -> service/transaction -> repository). List every violation with file path.
- Component inventory: Android features, backend domains, jobs/workers, adapters, admin, ops. Each item tagged with step ID and status.
- Deviations from the PRD and any ADRs that exist or are missing.

### DATABASE_SCHEMA.md
- INSTALLED SCHEMA (observed from models and Alembic migrations): for each table list columns and types, PK, FKs (composite (circle_id, id) where required), unique constraints, check constraints, indexes, soft-delete column, RLS ENABLE/FORCE status, policies, owning domain, owning step, migration revision ID.
- Alembic chain: revision list, parents, current head, whether there is more than one head, whether each migration has a downgrade or a documented restore plan.
- Database roles and grants: migration owner vs runtime roles (non-owner, non-superuser, no BYPASSRLS), actor context set transaction-locally.
- PLANNED SCHEMA (from FILE 01 Part 3 "Data and state map" and FILE 02 "DATABASE" lines): principals/users/sessions/refresh tokens/zone periods; circles/membership periods/join requests/ownership offers; blocks/reports/admin cases; messages/reactions/inbox/device bindings/outbox; goals/revisions/dated instances/activity logs; contracts/scopes/assignments/quotas; device observations/leases/queue; challenges/attempts/submissions/outcomes/disputes; media intents/assets/grants/purge tasks; credit entries/member days/weeks/XP/badges/teams/rosters; rituals/occurrences/check-ins; erasure journal. Mark each PLANNED / INSTALLED / PARTIAL.
- DRIFT: tables or columns that exist but no step describes (NOT_IN_PRD), and PRD invariants that are missing (for example: proof binary stored in DB, missing FORCE RLS, missing unique(owner, client_uuid), missing deleted_at filters).

### API_CONTRACTS.md
- Conventions the PRD requires: /v1 prefix, UUIDs, UTC RFC 3339, lower_snake_case, error envelope {"error":{"code","message","request_id","fields"}}, lists {items,next_cursor,server_time} (default 20, max 50), Idempotency-Key on domain mutations, ETag/If-Match, status code map.
- Table of endpoints actually present: method, path, auth, request/response DTO, error codes, idempotency, owning step, status.
- Table of endpoints planned but absent. Table of endpoints present but not in the PRD (NOT_IN_PRD).
- WebSocket/event hint format and what is (not) implemented.

### SECURITY_REQUIREMENTS.md
- Controls required (JWT validation rules, refresh rotation/reuse detection, Argon2id params, rate-limit buckets, RLS, authorization matrix, admin isolation with MFA/allowlist/audit, proof one-time viewing and hard delete, redaction rules) vs. controls observed.
- Threat register with the risks from FILE 01 Part 4, each marked mitigated-in-code / planned / missing.
- Secrets handling observations (paths only, never values).

### TESTING_STRATEGY.md
- Test suites that exist (path, framework, what they cover) vs. suites the PRD expects.
- The commands the repo documents for running them (copied from existing scripts/CI definitions). Do NOT run them. State "not executed in this audit".
- Evidence that already exists (CI artifact paths, recorded results) vs. no evidence.
- Checkpoint scenarios (S09, S14, S21, S26, S31, S43, S55, S61, S66, S70-71, S72-75, S76-77) and whether any corresponding test exists.

### IMPLEMENTATION_STATUS.md
- One row per step S01-S77 and O1-O5: ID | title | status (vocabulary from Step C) | evidence path or "none" | needs satisfied? | open decisions | notes.
- "Next eligible step" according to strict order and evidence. Do not execute it.
- "Out-of-order or unrequested work" list.

### CHANGELOG.md
- Add exactly one entry dated today: "Documentation audit - documentation files only; no code, schema, dependency or configuration was changed or executed." List the files edited.

---------------------------------------------------------------------
## 6. TEMPLATE FOR docs/AUDIT_REPORT.md
---------------------------------------------------------------------

```text
# AUDIT REPORT (documentation-only, nothing executed)
Date:
Repository revision observed (read-only git log -1):
Files edited in this audit: (list)

## 1. VERDICT
One of: ON TRACK | PARTIAL DRIFT | OFF TRACK
Two or three sentences explaining why.

## 2. PROGRESS SUMMARY
Last step with recorded evidence:
Steps PARTIAL / PRESENT_UNVERIFIED:
Next eligible step (not started):

## 3. WORK NOT REQUIRED BY THE PRD (NOT_IN_PRD / CONFLICTS_WITH_PRD)
| # | What | Path | PRD rule it breaks or why it is not required | Severity (blocker/high/medium/low) | Suggested owner action |

## 4. OUT-OF-ORDER WORK
| What | Step it belongs to | Missing inputs |

## 5. WORK THAT DEPENDS ON UNAPPROVED DECISIONS
| Code/path | Decision ID | Value used |

## 6. MISSING THINGS THE PRD REQUIRES FOR THE STEPS ALREADY BUILT
(list)

## 7. QUESTIONS FOR THE OWNER
(numbered list, closed questions where possible)

## 8. WHAT WAS NOT CHECKED
Everything that requires running something: tests, builds, migrations, device behavior, provider integrations. These remain UNVERIFIED.
```

---------------------------------------------------------------------
## 7. FINAL MESSAGE TO THE OWNER (after Step F)
---------------------------------------------------------------------

Keep it short:
1. Verdict (ON TRACK / PARTIAL DRIFT / OFF TRACK).
2. Top 5 findings (unrequested work, rule conflicts, out-of-order work).
3. List of files you edited.
4. Confirmation: "No commands that change state were executed. No code, tests, migrations, dependencies or configuration were modified."
5. Questions for the owner.

Then STOP. Do not start any step. Wait for the owner's next instruction.
