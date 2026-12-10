# Design — 001 Create and list tasks kept in memory

## Decisions

- Tasks live in a `TaskStore` (a lock-guarded list) created in the FastAPI **lifespan** startup and kept on `app.state.task_store`. Every process start, and every `with TestClient(app)` block, begins with an empty store, which is exactly the restart behaviour of AC-001.3 and AC-001.7, and tests get isolation without monkeypatching a module global. No ADR: the store is a stand-in until storage gets its own spec.
- Routes go in their own `APIRouter` (`tasks/api.py`) included by `main.py`, so `main.py` keeps only app wiring.
- Validation stays in the Pydantic request model and uses FastAPI's default 422 body (A6), with no custom error handler.
- `due_date` is validated by a `mode="before"` validator, not by Pydantic's lax `date` parsing. Lax parsing would also accept integers (Unix timestamps) and datetime strings such as `2027-01-15T00:00:00`, which AC-001.6 has to reject.
- `title` uses `StrictStr`, so a number or boolean gets a 422 and is not converted to a string (AC-001.5). The title is stored as sent, with no trimming (A3).
- Endpoints are sync `def` and run in FastAPI's threadpool, so the store guards appends and snapshots with a `threading.Lock`.
- Follows note "one instance until storage is chosen": the service code cannot enforce it. The plan lists it as a human step: confirm the gitops entry runs one replica with no autoscaler.
- Follows note on smoke tests: AC-001.1 and AC-001.4 smoke tests carry `@pytest.mark.writes`, and plan task t2 adds a read-only `GET /tasks` smoke check for staging and prod.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard40_api/tasks/__init__.py` | package marker, re-exports `TaskStore`, `router` | new |
| `src/taskboard40_api/tasks/models.py` | `TaskCreate` (request, validation), `Task` (response) | new |
| `src/taskboard40_api/tasks/store.py` | `TaskStore`: `add(TaskCreate) -> Task`, `list() -> list[Task]` | new |
| `src/taskboard40_api/tasks/api.py` | `router` with `POST /tasks`, `GET /tasks`; `get_task_store(request)` dependency | new |
| `src/taskboard40_api/main.py` | `lifespan` creates the store; `app.include_router(tasks.router)` | changed |
| `tests/conftest.py` | `client` fixture enters the lifespan (`with TestClient(app) as c: yield c`) | changed |

Signatures:

```python
# models.py
class TaskCreate(BaseModel):          # extra fields ignored (pydantic default, A7)
    title: StrictStr = Field(min_length=1, max_length=200)
    due_date: date | None = None
    # field_validator("title"): raise ValueError("title must contain a non-whitespace character") if not v.strip()
    # field_validator("due_date", mode="before"):
    #   None -> None; not str -> ValueError; not re.fullmatch(r"\d{4}-\d{2}-\d{2}") -> ValueError;
    #   date.fromisoformat(v) (ValueError on 2027-02-30) -> date

class Task(BaseModel):
    id: str            # str(uuid.uuid4())
    title: str
    due_date: date | None   # serialised as "YYYY-MM-DD" or null

# store.py
class TaskStore:
    def __init__(self) -> None: ...          # self._tasks: list[Task] = []; self._lock = threading.Lock()
    def add(self, data: TaskCreate) -> Task: ...
    def list(self) -> list[Task]: ...        # copy, creation order

# api.py
def get_task_store(request: Request) -> TaskStore: return request.app.state.task_store
@router.post("/tasks", status_code=201, response_model=Task)
@router.get("/tasks", response_model=list[Task])

# main.py
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.task_store = TaskStore(); yield
```

## Contract

No authentication. JSON bodies, `Content-Type: application/json`.

**`POST /tasks`**: create a task.

Request body:

| Field | Type | Rule |
|---|---|---|
| `title` | string, required | 1 to 200 characters, at least one non-whitespace character, stored as sent (AC-001.5, A3) |
| `due_date` | string `YYYY-MM-DD` or null, optional | must match `^\d{4}-\d{2}-\d{2}$` and be a real calendar date; past dates accepted; missing means null (AC-001.2, AC-001.6, A2) |
| anything else | any | ignored, including a client-supplied `id` (A4, A7) |

- `201` with the created task: `{"id": "<uuid4 string>", "title": "<as sent>", "due_date": "YYYY-MM-DD" | null}` (AC-001.1, AC-001.2).
- `422` on invalid input, in FastAPI's default validation format. Nothing is stored (AC-001.5, AC-001.6):

```json
{"detail": [{"type": "<pydantic error type>", "loc": ["body", "title"], "msg": "<text>", "input": <value>}]}
```

  `loc[-1]` names the offending field (`"title"` or `"due_date"`). Every invalid field has its own entry. Error types testers can rely on: missing title → `missing`; title not a string → `string_type`; empty → `string_too_short`; longer than 200 → `string_too_long`; whitespace only → `value_error`; bad `due_date` → `value_error`. A body that is not a JSON object also answers 422, with `loc` `["body"]`.

**`GET /tasks`**: list all tasks.

- `200` with a bare JSON array of task objects (same shape as the `201` body) in creation order, with no paging (AC-001.3, AC-001.4, A5). The array is `[]` after start (AC-001.3, AC-001.7).

Each process holds its own tasks and loses them on restart. Several replicas do not share tasks (a non-goal).

## Testing notes

- In-process tests use `with TestClient(app) as c:` (or the `client` fixture, which does this after t2). Each block is a fresh start with an empty store. AC-001.7 is shown by creating tasks in one block and listing in a new block.
- A `TestClient(app)` that is not entered as a context manager does not run the lifespan, so `/tasks` would fail with 500 because `app.state.task_store` is missing.
- Smoke tests reach the service only through `SMOKE_BASE_URL`, use `smoke-<uuid>` titles, and for AC-001.4 check that their own three tasks appear in order as a sub-sequence of the list, because other data may exist.
