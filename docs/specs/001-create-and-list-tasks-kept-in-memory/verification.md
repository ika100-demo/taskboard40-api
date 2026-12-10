# Verification — 001 Create and list tasks kept in memory

**Result:** pass
**Commit:** 5d3bf8c · **Base:** 03dc655 · **Trace:** 7/7 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-001.1 | met | `tests/test_tasks.py::test_create_task_with_due_date`, smoke `tests/test_smoke_tasks.py::test_smoke_create_task` | `src/taskboard40_api/tasks/api.py:18`, `src/taskboard40_api/tasks/store.py:14`, `src/taskboard40_api/tasks/models.py:23` | asserts 201, non-empty string `id`, `title` "Buy milk", `due_date` "2027-01-15" |
| AC-001.2 | met | `tests/test_tasks.py::test_create_task_without_due_date` | `src/taskboard40_api/tasks/models.py:14`, `src/taskboard40_api/tasks/models.py:26` | asserts 201 and `due_date is None` |
| AC-001.3 | met | `tests/test_tasks.py::test_list_is_empty_initially` | `src/taskboard40_api/main.py:26-30` (lifespan creates empty store), `src/taskboard40_api/tasks/api.py:25` | asserts 200 and `== []` |
| AC-001.4 | met | `tests/test_tasks.py::test_list_returns_tasks_in_creation_order`, smoke `tests/test_smoke_tasks.py::test_smoke_list_tasks_in_creation_order` | `src/taskboard40_api/tasks/store.py:14-22` | in-process asserts list `== created` (exactly three, same id/title/due_date, order); smoke checks an ordered sub-sequence as design allows |
| AC-001.5 | met | `tests/test_tasks.py::test_invalid_title_rejected` (missing, int, null, empty, whitespace, 201 chars), `test_title_of_200_chars_accepted` | `src/taskboard40_api/tasks/models.py:13`, `src/taskboard40_api/tasks/models.py:16-21` | asserts 422, `title` in `loc[-1]`, following `GET /tasks` is `[]` |
| AC-001.6 | met | `tests/test_tasks.py::test_invalid_due_date_rejected` ("15.01.2027", "2027-02-30", "2027-13-01", "tomorrow", 20270115) | `src/taskboard40_api/tasks/models.py:23-33` | asserts 422, `due_date` in `loc[-1]`, no task created; unit test also covers "2027-01-15T00:00:00" |
| AC-001.7 | met | `tests/test_tasks.py::test_tasks_are_gone_after_restart` | `src/taskboard40_api/main.py:26-34` | creates in one lifespan, lists `[]` in a fresh one |

## Non-goals

No persistence, no single-task read/update/delete, no filtering/sorting/paging, no extra fields, no auth. Extra request fields are ignored (pydantic default, A7). No template-owned layout change; health, ready, ping and metrics endpoints unchanged. ✔

## Deviations from the plan

- `tests/test_tasks.py` and `tests/test_smoke_tasks.py` are in no task's `files`; acceptable: they are the acceptance tests written from the criteria before the build (commits fb2fb3a, 283d47d), unchanged since (`cplat spec test-diff`).
- `docs/specs/001-.../{spec,plan,design}.md` changed; acceptable: status to `building`, plan and design documents.
- `src/taskboard40_api/tasks/api.py` carries `# noqa: B008` on `Depends(...)` defaults; acceptable, the standard FastAPI dependency idiom (production code, not an acceptance test).
- All tasks t1, t2 are `done: true`. Human step (one replica in gitops) remains for the user.

## Contract

Matches `design.md`: `POST /tasks` 201 with `{id, title, due_date}`, FastAPI default 422 body with `loc[-1]` naming the field, `GET /tasks` bare array in creation order; `due_date` validated by a `mode="before"` validator with regex and `date.fromisoformat`; `title` `StrictStr`, 1..200, non-blank, not trimmed. ✔

## Smoke notes

- `tests/test_smoke_tasks.py::test_smoke_list_tasks_is_json_array` is commented AC-001.3 but only checks a JSON array (deployed data may exist); AC-001.3 itself is proven by the in-process test. Read-only check also in `tests/test_smoke_tasks_read.py`.

RESULT: pass

## Mutation check (report only)

14 of 14 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
