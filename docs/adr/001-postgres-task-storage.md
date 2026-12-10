# ADR-001: Postgres task storage

**Status:** Proposed (2026-12-10)

## Context

Spec 002 moves tasks from process memory to Postgres, so they survive restarts and are shared by replicas. The service must reconnect after a database outage without a restart, answer within 5 s while the database is down, and still start when the database is unreachable. The system plan provides `DATABASE_URL` through `uses: postgres`.

## Decision

Tasks are stored in Postgres through SQLAlchemy 2 Core on psycopg 3, one pooled engine with pre-ping, schema created idempotently at startup

- One `Engine` per process with a `QueuePool` and `pool_pre_ping=True`: a dead pooled connection is discarded and replaced, so the next request reconnects.
- `psycopg_pool` was rejected: its reconnect backoff grows and can delay recovery after a long outage.
- The schema is one table, created with `CREATE TABLE IF NOT EXISTS` under an advisory lock; startup never fails because the database is down, and the table is created once the database answers.
- Storage errors become one `StorageUnavailable`, answered as `503 {"detail": "storage unavailable"}`.
- No migration tool for now; Alembic comes with the first non-additive schema change.

See `docs/specs/002-keep-tasks-in-postgres-instead-of-memory/design.md`.

## Consequences

- Tests need a real Postgres (testcontainers or `TEST_DATABASE_URL`).
- The service depends on `DATABASE_URL`; a missing one stops startup as a deployment error.
- A later non-additive schema change must introduce migrations.
- Any later storage code must keep the outage behaviour: a bounded wait, a 503, and recovery without a restart.
