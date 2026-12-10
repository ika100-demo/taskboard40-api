# Project notes

- Tests need Docker (testcontainers starts Postgres) or a reachable Postgres named by `TEST_DATABASE_URL`.
- The service creates its `tasks` table at startup (`CREATE TABLE IF NOT EXISTS`); when the database is down at startup it retries on the first request or readiness probe.
