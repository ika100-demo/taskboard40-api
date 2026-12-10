---
spec_id: 002-keep-tasks-in-postgres-instead-of-memory
shape: service-python
spec_hash: f8fee5f6ad5e
summary: Store tasks in Postgres (SQLAlchemy Core on psycopg 3) with a startup schema, 503 storage unavailable and a DB-backed readiness probe
tasks:
  - id: t1
    title: Add SQLAlchemy, psycopg and testcontainers dependencies
    files: [pyproject.toml, uv.lock]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Add the Postgres TaskRepository, engine factory and test database fixtures
    files: [src/taskboard40_api/tasks/db.py, src/taskboard40_api/tasks/repository.py, tests/conftest.py, tests/db_proxy.py, tests/test_task_repository.py]
    covers: [AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: Wire the repository into the app, add the 503 handler and the DB-backed readiness probe
    files: [src/taskboard40_api/tasks/api.py, src/taskboard40_api/tasks/__init__.py, src/taskboard40_api/tasks/store.py, src/taskboard40_api/tasks/repository.py, src/taskboard40_api/main.py, tests/test_task_store.py, docs/env-vars.md, docs/project-notes.md]
    covers: [AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5]
    parallel_safe: true
    depends_on: [t2]
    done: true
---

# Plan — 002 Keep tasks in Postgres instead of memory

The contract, the schema, the module layout and the signatures are in [design.md](design.md).

## t1 — Add SQLAlchemy, psycopg and testcontainers dependencies

**Files:** pyproject.toml, uv.lock
**Covers:** none (packages only)
**Goal:** Make the database driver, the pool and the test container available before the acceptance tests and the code that import them.

**Implementation notes:**
- Runtime dependencies: `sqlalchemy>=2.0` and `psycopg[binary]>=3.2`.
- Dev extra: `testcontainers[postgres]>=4.8`.
- Lock through devbox/uv (never call `uv add` or `pip` directly). `uv.lock` must match `pyproject.toml` so that `devbox run audit` passes.

**Done when:** `devbox run audit` and `devbox run quality` are green and `uv.lock` resolves the three packages.

## t2 — Add the Postgres TaskRepository, engine factory and test database fixtures

**Files:** src/taskboard40_api/tasks/db.py, src/taskboard40_api/tasks/repository.py, tests/conftest.py, tests/db_proxy.py, tests/test_task_repository.py
**Covers:** AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5
**Goal:** Add the storage layer: building the engine from `DATABASE_URL` with the spec's timeouts, the idempotent and outage-tolerant schema, `add`/`list` in creation order, `ping`, and the `StorageUnavailable` mapping. Also add the test fixtures that every DB-backed test uses.

**Implementation notes:**
- `db.py`: `database_url_from_env()` rewrites `postgres://` and `postgresql://` to `postgresql+psycopg://`, keeps `postgresql+psycopg://`, and raises `RuntimeError` for a missing value or another scheme. The message never contains the URL. `make_engine` and `make_probe_engine` use exactly the pool and connect arguments of the design.
- `repository.py`: `StorageUnavailable`; `TaskRepository` with `ensure_schema` (advisory lock + `CREATE TABLE IF NOT EXISTS` from the design's Data section, `_schema_ready` guarded by a `threading.Lock`), `try_ensure_schema` (never raises, logs `schema_ready`/`schema_deferred`), `add`, `list`, `ping`, `dispose`.
- `add` and `list` call `ensure_schema()` first while the schema is not ready. Each runs in `engine.begin()`, so a failed insert stores nothing.
- Wrap `OperationalError`, `InterfaceError` and `sqlalchemy.exc.TimeoutError` as `StorageUnavailable` (`raise ... from exc`) and log `storage_unavailable` with `operation` and the error class name. Other errors propagate.
- `add` generates `str(uuid.uuid4())` and returns `Task` from `RETURNING id::text, title, due_date`. `list` returns `ORDER BY seq`.
- `tests/db_proxy.py`: a threaded TCP proxy `DbProxy(target_host, target_port)` with `.url_for(database_url)` (or `.url`), `.cut()`, `.restore()` and `.close()`. While cut it closes existing pairs and accepts-then-closes new connections.
- `tests/conftest.py`: the fixtures listed under "Testing notes" in the design (`postgres_url`, autouse `_database`, `client`, `db_proxy`, `unreachable_database_url`, `contract_send` via the DB-backed client). Keep `contract_base` at the default `{}`.
- `tests/test_task_repository.py`: unit tests against the real database: order across two repository instances on one database, `ensure_schema` called twice, `StorageUnavailable` through a cut proxy, `ping` False then True after restore, URL normalisation and the missing-`DATABASE_URL` error.
- Strict mypy types and bound parameters only (bandit).

**Done when:** `tests/test_task_repository.py` passes, the existing tests still pass with the new fixtures, and `devbox run quality` is green. The HTTP acceptance tests need t3.

## t3 — Wire the repository into the app, add the 503 handler and the DB-backed readiness probe

**Files:** src/taskboard40_api/tasks/api.py, src/taskboard40_api/tasks/__init__.py, src/taskboard40_api/tasks/store.py, src/taskboard40_api/main.py, tests/test_task_store.py, docs/env-vars.md, docs/project-notes.md
**Covers:** AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5
**Goal:** Replace the in-memory store with the repository in the app. Answer `503 {"detail": "storage unavailable"}` for storage outages, and make `/ready` follow the database while `/health` stays independent of it.

**Implementation notes:**
- `main.py` lifespan: build the URL with `database_url_from_env()`. On `RuntimeError`, log `config_error` and re-raise. Then build `TaskRepository(make_engine(url), make_probe_engine(url))`, call `try_ensure_schema()`, set `app.state.task_repository`, and call `dispose()` after `yield`.
- Register an exception handler for `StorageUnavailable` that returns `JSONResponse(status_code=503, content={"detail": "storage unavailable"})`.
- `/ready` becomes `async`: `with anyio.move_on_after(1.0): ok = await anyio.to_thread.run_sync(repo.ping, abandon_on_cancel=True)`. Return `200 {"status": "ready"}` or `503 {"status": "unavailable"}`. Leave `/health`, `/ping` and `/metrics` unchanged.
- `api.py`: `get_task_repository(request)` replaces `get_task_store`. Endpoints, status codes and response models stay as they are, and `task_created` is still logged.
- `tasks/__init__.py`: re-export `Task`, `TaskCreate`, `TaskRepository`, `StorageUnavailable`, `router`. Delete `tasks/store.py`.
- `tests/test_task_store.py`: drop `test_store_order_and_unique_ids` and the `TaskStore` import (repository tests replace it). Keep the model tests.
- `docs/env-vars.md`: a "Database" section with `DATABASE_URL` (required, set by `uses: postgres`, schemes accepted, never logged) and `TEST_DATABASE_URL` (tests only).
- `docs/project-notes.md`: tests need Docker (testcontainers) or `TEST_DATABASE_URL`, and the service creates its table at startup.

**Done when:** the acceptance tests for AC-002.1 to AC-002.5, the spec 001 tests (without the superseded AC-001.7 test) and the contract check pass, and `devbox run ci` is green.
