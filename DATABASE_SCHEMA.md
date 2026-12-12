# Database ownership and invariants

## Installed

At S01 the only backend module is `app/core/config.py`. No database dependency, connection, schema, table, role, migration or seed exists. The reader has no persistence or transaction. Migration IDs, drift checks, data upgrade and rollback SQL are inapplicable.

## Planned model

PostgreSQL 17 is the exclusive relational store. Only Alembic may evolve its schema. SQLAlchemy 2 async and psycopg 3 are planned.

| Relationship | Constraint to preserve |
| --- | --- |
| Principal → sessions | Derive the actor from live server identity. |
| Memberships → grants and scopes → actions | Check the current object, membership and consent within the action boundary. |
| Goals → dated instances → logs | Persist UTC instants and attribute local dates with the applicable IANA timezone. |
| Attempts → media or log evidence → result revisions | Delete proof irreversibly. Preserve the distinction between verified and unreviewed outcomes. |
| Result revisions → scored days → weekly rosters | Prevent duplicate credit. Unknown measurements remain unknown. |

Use UUID primary keys, real foreign keys, check constraints and indexed scoped uniqueness. Services own transactions and set the server-verified actor transaction-locally. Isolate runtime roles, enforce forced row-level security and deny absent or stale context. Reset actor state on connection return. No external calls inside transactions.

Require a single root and one parent per later revision, one head and explicit rollback. Verify fresh and populated upgrades, drift, role isolation and safe downgrade/re-upgrade or rehearsed restore on real PostgreSQL. Record revision IDs and evidence here when installed.

## S02 storage boundary

No schema or persistence change. No Room database, backend model, migration ID or SQL rollback applies. The API 37 process-kill check restored a synthetic draft under a new PID. Saved instance state carries no authority over identity, consent or server records.
