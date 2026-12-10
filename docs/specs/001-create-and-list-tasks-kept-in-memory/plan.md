---
spec_id: 001-create-and-list-tasks-kept-in-memory
shape: service-python
spec_hash: f51cc757ad96
summary: In-memory TaskStore with POST /tasks and GET /tasks, validated by Pydantic, reset on every start
tasks:
  - id: t1
    title: Add task models and in-memory TaskStore
    files: [src/taskboard40_api/tasks/__init__.py, src/taskboard40_api/tasks/models.py, src/taskboard40_api/tasks/store.py, tests/test_task_store.py]
    covers: [AC-001.1, AC-001.2, AC-001.4, AC-001.5, AC-001.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Expose POST/GET /tasks and create the store in the app lifespan
    files: [src/taskboard40_api/tasks/api.py, src/taskboard40_api/tasks/__init__.py, src/taskboard40_api/main.py, tests/conftest.py, tests/test_smoke_tasks_read.py]
    covers: [AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7]
    parallel_safe: false
    depends_on: [t1]
    done: true
human_steps:
  - In ika100-demo/taskboard40-gitops, confirm the taskboard40-api entry in system.yaml runs exactly one replica with no autoscaler while tasks are kept in memory (spec 001 note; each replica would hold its own tasks).
---

# Plan — 001 Create and list tasks kept in memory

The contract, the module layout and the signatures are in [design.md](design.md).

## t1 — Add task models and in-memory TaskStore

**Files:** src/taskboard40_api/tasks/__init__.py, src/taskboard40_api/tasks/models.py, src/taskboard40_api/tasks/store.py, tests/test_task_store.py
**Covers:** AC-001.1, AC-001.2, AC-001.4, AC-001.5, AC-001.6
**Goal:** Add the `tasks` package. It holds the request model `TaskCreate` with every validation rule of the contract, the response model `Task`, and a thread-safe `TaskStore` that assigns UUID ids and keeps tasks in creation order.

**Implementation notes:**
- `TaskCreate.title`: `StrictStr` with `Field(min_length=1, max_length=200)`, plus a `field_validator` that rejects whitespace-only titles with `ValueError`. No trimming.
- `TaskCreate.due_date`: `date | None = None`, with a `field_validator(mode="before")`. It passes `None` through, rejects non-strings, requires `re.fullmatch(r"\d{4}-\d{2}-\d{2}", v)`, then `date.fromisoformat(v)` (which raises on dates such as 2027-02-30).
- Keep Pydantic's default `extra="ignore"`.
- `Task`: `id: str`, `title: str`, `due_date: date | None`.
- `TaskStore.add` builds `Task(id=str(uuid.uuid4()), ...)` and appends it under a `threading.Lock`. `TaskStore.list` returns a copy, taken under the lock.
- `tasks/__init__.py` re-exports `Task`, `TaskCreate`, `TaskStore`. t2 adds `router`.
- Strict mypy types throughout.
- Unit tests in `tests/test_task_store.py`: the boundary values of `TaskCreate` (200 vs 201 characters, `""`, `"   "`, `123`, `"15.01.2027"`, `"2027-02-30"`, `20270115`, `"2027-01-15T00:00:00"`, past date accepted, extra field ignored), and the store's ordering and unique ids.

**Done when:** `tests/test_task_store.py` passes and `devbox run quality` is green. The HTTP acceptance tests need t2.

## t2 — Expose POST/GET /tasks and create the store in the app lifespan

**Files:** src/taskboard40_api/tasks/api.py, src/taskboard40_api/tasks/__init__.py, src/taskboard40_api/main.py, tests/conftest.py, tests/test_smoke_tasks_read.py
**Covers:** AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7
**Goal:** Wire the store into the app. Each start creates an empty store in the lifespan, so a restart empties the list. Add the router with both endpoints exactly as in the design contract.

**Implementation notes:**
- `tasks/api.py`: `router = APIRouter(tags=["tasks"])`. `get_task_store(request: Request) -> TaskStore` returns `request.app.state.task_store`. `POST /tasks` (`status_code=201`, `response_model=Task`) and `GET /tasks` (`response_model=list[Task]`) are sync `def` endpoints that take the store via `Depends(get_task_store)`.
- Add `router` to the re-exports in `tasks/__init__.py`.
- `main.py`: an `asynccontextmanager` `lifespan` that sets `app.state.task_store = TaskStore()`. Pass it as `FastAPI(..., lifespan=lifespan)` and call `app.include_router(tasks.router)`. Leave the health, ready, ping and metrics endpoints unchanged.
- Log task creation with structlog, one event `task_created` with `task_id`, not the title.
- `tests/conftest.py`: the `client` fixture becomes a generator, `with TestClient(app) as c: yield c`, so that the lifespan runs. The existing health and metrics tests keep working.
- `tests/test_smoke_tasks_read.py`: a read-only `@pytest.mark.smoke` test (no `writes` mark). `GET <smoke_base_url>/tasks` answers 200 with a JSON array. It follows `tests/test_smoke_health.py` (urllib, timeout 10).
- No custom 422 handler: FastAPI's default body is the contract.

**Done when:** the acceptance tests for AC-001.1 to AC-001.7 pass, the existing tests still pass, and `devbox run ci` is green.
