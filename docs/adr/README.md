# Architecture decision records

| ADR | Decision |
|---|---|
| [001](001-postgres-task-storage.md) | Tasks are stored in Postgres through SQLAlchemy 2 Core on psycopg 3, one pooled engine with pre-ping, schema created idempotently at startup |
