# Verification — 002 Keep tasks in Postgres instead of memory

**Result:** pass
**Commit:** d307ebf · **Base:** 54fd906 · **Trace:** 5/5 criteria named by tests (`tests/test_tasks_postgres.py`)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-002.1 | met | `tests/test_tasks_postgres.py::test_tasks_survive_a_restart_in_creation_order`, `::test_many_tasks_keep_creation_order_after_restart` | `src/taskboard40_api/tasks/repository.py:46` (`ORDER BY seq`), `:137` (`add`, `RETURNING`), `src/taskboard40_api/main.py:33` (lifespan per process) | Restart is a second `TestClient(app)` lifespan on the same `DATABASE_URL`; asserts 200 and `listed == [create responses]` (id, title, due_date, order); 12-task order check by id. |
| AC-002.2 | met | `::test_create_and_list_contract_holds_on_the_database`, `::test_invalid_title_is_422_and_stores_nothing[missing,int,null,empty,whitespace,too-long]`, `::test_invalid_due_date_is_422_and_stores_nothing[...]`, `::test_title_of_200_chars_is_stored` | `src/taskboard40_api/tasks/api.py` (`create_task`/`list_tasks`, unchanged models and status codes), `src/taskboard40_api/tasks/repository.py:137`, `:149` | Asserts 201 with exactly `{id,title,due_date}`, title stored untrimmed, extra field ignored, bare array in order, 422 with `detail[].loc` ending in the field, and nothing stored (checked after a restart, against the database). Validation runs before the repository, so it stays unchanged. |
| AC-002.3 | met | `::test_post_during_outage_is_503_and_stores_nothing`, `::test_post_to_a_hanging_database_is_503_within_5s`, `::test_post_to_a_service_started_without_database_is_503` | `src/taskboard40_api/main.py:53` (503 handler), `src/taskboard40_api/tasks/repository.py:104` (error mapping), `:87` (4 s client deadline), `src/taskboard40_api/tasks/db.py:32` (connect 2 s, statement 3 s) | Asserts the exact body `{"detail": "storage unavailable"}`, elapsed < 5 s for a refused and for a hanging database, and that after `restore()` `GET /tasks` lists only "before". |
| AC-002.4 | met | `::test_get_during_outage_is_503`, `::test_get_to_a_hanging_database_is_503_within_5s`, `::test_get_to_a_service_started_without_database_is_503` | `src/taskboard40_api/main.py:53`, `src/taskboard40_api/tasks/repository.py:149`, `:87` | Same exact body and < 5 s for cut, hanging and never-reachable database. |
| AC-002.5 | met | `::test_started_during_outage_recovers_without_restart`, `::test_outage_of_a_running_service_recovers_without_restart`, `::test_service_without_reachable_database_is_not_ready_but_healthy` | `src/taskboard40_api/main.py:74` (`/ready` under `move_on_after(1.0)`), `:68` (`/health` unchanged, no DB), `:41` (`try_ensure_schema` never fails startup), `src/taskboard40_api/tasks/repository.py:160` (`ping` creates the table once reachable), `src/taskboard40_api/tasks/db.py:44` (`pool_pre_ping`) | The start-during-outage test drops the table first and cuts the proxy before startup, so it proves startup survives, `/ready` 503 / `/health` 200, then `/ready` 200 and working POST/GET in the same client. |

## Non-goals

The spec lists none. No template-owned files (`devbox.json`, `ci.yml`, Dockerfile) and no unrelated endpoints changed; `/health`, `/ping`, `/metrics` are unchanged. ✔

## Deviations from the plan

- `tests/test_tasks_postgres.py`: in no task's `files`. It holds the acceptance tests from the test phase; acceptable.
- `tests/test_tasks.py`: the AC-001.7 test was removed. The design's testing notes call for this, and spec 001 marks AC-001.7 as superseded by AC-002.1; acceptable.
- `docs/specs/001-.../spec.md`, `docs/backlog.md`, `docs/adr/001-postgres-task-storage.md`, `docs/adr/README.md`, `contract/001-...json`, spec/plan/design files: spec, ADR (the design asks for one) and contract-copy bookkeeping; acceptable.
- `.secrets.baseline.json`: lists two fake test URLs (`u:pw`, `u:secret`) in `tests/test_task_repository.py:89,100` and changes the exclude pattern; these are test fixtures, not real secrets; acceptable.
- `repository.py` adds something the design does not have: a `ThreadPoolExecutor` per repository with a client-side deadline (4 s for requests, 1.5 s for ping) that shuts the sockets of all tracked connections when the deadline passes (`repository.py:76`, `:87`). It is needed because a database that swallows traffic never triggers the server-side `statement_timeout`, and it is what makes the hanging-database tests pass. Acceptable, with two risks that no test covers: (a) when the database hangs, concurrent requests that queue on `_schema_lock` before the schema exists can each wait the 4 s lock holder plus their own 4 s, which goes past the 5 s limit; (b) one deadline aborts *every* tracked connection, including healthy in-flight ones of other requests. Neither affects the single-client criteria as written.
- `lifespan` runs `try_ensure_schema` in a worker thread (`main.py:41`), where the design calls it directly; acceptable (it keeps the event loop free).
- All tasks t1 to t3 are `done: true`.

## Contract

Matches `design.md`: 503 body `{"detail": "storage unavailable"}`, `/ready` 200 `{"status": "ready"}` / 503 `{"status": "unavailable"}`, `/health` independent of the database, table schema and SQL as specified, `DATABASE_URL` scheme rewrite with no URL in the error messages (`db.py:15`). The contract check (`tests/test_contract.py`) runs through the DB-backed `contract_send` fixture (`tests/conftest.py`). ✔

## Mutation check (report only)

8 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

4 of 8 mutants of the changed code were caught by the acceptance tests (50 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard40_api/main.py:78 False → True`
- `src/taskboard40_api/main.py:80 True → False`
- `src/taskboard40_api/tasks/db.py:33 return value → None`
- `src/taskboard40_api/tasks/db.py:36 1 → 2`
