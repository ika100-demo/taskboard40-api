---
spec_id: 002-keep-tasks-in-postgres-instead-of-memory
title: Keep tasks in Postgres instead of memory
status: done
priority: P1
shape: service-python
parent: ika100-demo/taskboard40-gitops:001-persistent-tasks-in-postgres-with-a-web
---

# 002 — Keep tasks in Postgres instead of memory

## Problem

The Task API keeps tasks in memory only, so every restart, redeploy or new image pin in dev wipes all tasks, and the API cannot run more than one instance without each holding different tasks. The website is still an empty template, so people who are not API clients have no way to see or record tasks at all. Keeping tasks in a Postgres database and giving the website a page to list and create them turns taskboard40 into a system people can actually use.

## System context

Slice of the system plan `001-persistent-tasks-in-postgres-with-a-web` in `ika100-demo/taskboard40-gitops` for `taskboard40-api` (service-python). The system criteria and the contract below are binding: every criterion of this spec implements one of them and names it: `(system AC-<NNN>.<n>)`.

### System criteria

- **AC-001.1** Given tasks "A" and "B" were created through `POST /tasks`, when the Task API is restarted or redeployed with a new image, then `GET /tasks` still returns both tasks with the same `id`, `title` and `due_date` in creation order.
- **AC-001.2** Given the Task API stores tasks in the database, when a client sends `POST /tasks` and `GET /tasks`, then requests and responses keep the existing contract: 201 with `id`, `title`, `due_date` on create, 200 with a bare JSON array in creation order on list, and 422 naming `title` or `due_date` for the existing validation rules (title 1 to 200 characters with a non-whitespace character; due date `YYYY-MM-DD` or null). (guard)
- **AC-001.3** Given the database is unreachable, when a client sends `POST /tasks` or `GET /tasks`, then the response is 503 with a JSON body `{"detail": "storage unavailable"}`, no task is created, and the Task API's readiness check fails until the database is reachable again.

### Contract

Base URL inside the environment: `http://taskboard40-api` (the website reads it from `TASK_API_URL`). No
authentication. All bodies are JSON (`Content-Type: application/json`).

**`POST /tasks`** (provider taskboard40-api, consumer taskboard40-web)

- Request: `{"title": string, "due_date": "YYYY-MM-DD" | null}`; `due_date` may be omitted (means null); unknown extra
  fields are ignored.
- `201`: `{"id": string (UUID, server-generated), "title": string (as sent), "due_date": "YYYY-MM-DD" | null}`.
- `422`: validation failure, FastAPI's standard body (see Errors); no task is stored.
- `503`: `{"detail": "storage unavailable"}` when the database is unreachable; no task is stored.

**`GET /tasks`**

- `200`: a bare JSON array of task objects (same fields as the 201 body) in creation order, no paging, `[]` when empty.
- `503`: `{"detail": "storage unavailable"}` when the database is unreachable.

**Probes of taskboard40-api:** `GET /health` 200 while the process runs, regardless of the database; `GET /ready` 200
when the database answers, else 503.

No events.

### Rules

```yaml
rules:
  - id: title-required
    endpoint: POST /tasks
    field: title
    kind: required
    value: true
    code: missing
    provider: taskboard40-api
    consumers: [taskboard40-web]
  - id: title-min
    endpoint: POST /tasks
    field: title
    kind: min_length
    value: 1
    code: string_too_short
    provider: taskboard40-api
    consumers: [taskboard40-web]
  - id: title-max
    endpoint: POST /tasks
    field: title
    kind: max_length
    value: 200
    code: string_too_long
    provider: taskboard40-api
    consumers: [taskboard40-web]
```

Rules no tool checks:

- `title` must contain at least one non-whitespace character; a whitespace-only title answers 422 with `loc` ending in
  `title` (`type: value_error`). The title is stored as sent, without trimming.
- `due_date` is a calendar date `YYYY-MM-DD` or null; any other value (such as "15.01.2027" or "2027-02-30") answers 422
  with `loc` ending in `due_date`. Past dates are accepted. The website sends the date input's value (`YYYY-MM-DD`) or
  null for an empty input.

### Errors

`service-python` provider:

```yaml
errors:
  status: 422
  body: {list: detail, field: loc, rule: type, message: msg}
  unlisted: {message: "The task could not be saved. Please try again."}
  shown: {taskboard40-web: provider}
```

- `422` from `POST /tasks`: the website shows the `msg` of each `detail` entry at the field its `loc` ends in (`title`
  or `due_date`) and keeps the typed values. A 422 naming no known field is treated as unlisted.
- `503 {"detail": "storage unavailable"}` is listed for both endpoints; the website treats it like an unlisted
  response.
- Unlisted responses (any other status, a body that is not the documented JSON, a connection error, a timeout): on
  `POST /tasks` the form shows "The task could not be saved. Please try again." and keeps the typed values; on
  `GET /tasks` the start page shows "Tasks could not be loaded. Please try again later." in place of the list. The
  website logs status and duration, never the request body.

### Timeouts

- website -> `GET /tasks`: 5 s per request, no retry; on timeout or connection error the page shows the load-failure
  text.
- website -> `POST /tasks`: 5 s per request, never retried (a retry could create the task twice); on timeout or
  connection error the form shows the save-failure text and keeps the values.
- Task API -> Postgres: connect timeout 2 s, statement timeout 3 s, so that the API answers 503 `storage unavailable`
  within 5 s and before the website gives up. A pool connection that fails is discarded; the next request reconnects,
  so no restart is needed after an outage.
- Task API `/ready`: checks the database with a 1 s timeout; 503 when the check fails. `/health` never touches the
  database (spec A5: no restart loop during an outage).

### Contract rules

Copy: `contract/001-persistent-tasks-in-postgres-with-a-web.json`, from plan `001-persistent-tasks-in-postgres-with-a-web` at `ika100-demo/taskboard40-gitops@cebd433`. The repo's contract check reads it.

| Rule | Endpoint | Field | Kind | Value | Status | Code | Role |
|---|---|---|---|---|---|---|---|
| title-max | POST /tasks | title | max_length | 200 | 422 | string_too_long | provider |
| title-min | POST /tasks | title | min_length | 1 | 422 | string_too_short | provider |
| title-required | POST /tasks | title | required | True | 422 | missing | provider |

Errors: status 422; body `detail[]` of objects with `loc`, `type`, `msg`; the message shown: the provider's message at the field; responses the contract does not list: show "The task could not be saved. Please try again.".

### Provided by the system

The gitops part of this plan wires these for this repo; rely on them, do not ask for them again:

- resource `postgres`: env `DATABASE_URL`, `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`

### Notes for this repo

Connection from `DATABASE_URL` (set by `uses: postgres` in the gitops repo). The table is created by the service at
startup (idempotent migration); creation order needs a stored sequence or timestamp, since ids are UUIDs. Tests run
against a real Postgres (testcontainers or the devbox service), not a mock. With storage in the database the
in-memory notes on a single replica no longer apply. Keep a read-only smoke check of `GET /tasks`.

## Stories

<!-- As a <persona>, I want <goal>, so that <benefit>. -->

## Acceptance criteria

- **AC-002.1** Given tasks "A" and "B" were created through `POST /tasks` against the database named by `DATABASE_URL`, when the service process is restarted against the same database, then `GET /tasks` returns 200 with both tasks with the same `id`, `title` and `due_date` their create responses returned, in creation order (system AC-001.1) (replaces AC-001.7)
- **AC-002.2** Given the service stores tasks in the database, when a client sends `POST /tasks` and `GET /tasks`, then the existing contract holds unchanged: 201 with `id`, `title`, `due_date` on create, 200 with a bare JSON array in creation order on list, and 422 in FastAPI's standard body (`detail[].loc` ending in `title` or `due_date`) for a title that is missing, not a string, empty, whitespace-only or longer than 200 characters, or a due date that is not `YYYY-MM-DD` or null, and no task is stored for a 422 (system AC-001.2)
- **AC-002.3** Given the database is unreachable, when a client sends `POST /tasks` with a valid body, then the response is 503 with the JSON body `{"detail": "storage unavailable"}` within 5 seconds, and once the database is reachable again `GET /tasks` contains no task from that request (system AC-001.3)
- **AC-002.4** Given the database is unreachable, when a client sends `GET /tasks`, then the response is 503 with the JSON body `{"detail": "storage unavailable"}` within 5 seconds (system AC-001.3)
- **AC-002.5** Given the database is unreachable, including when the service started while it was unreachable, when `GET /ready` and `GET /health` are called, then `/ready` answers 503 and `/health` answers 200; when the database becomes reachable again, `/ready` answers 200 and `POST /tasks` and `GET /tasks` work again without a restart of the service (system AC-001.3)

## Non-goals

## Assumptions

<!-- Spec 149: decisions taken by default, approved with the spec. One bullet each: - **A1** <the decision> (other option: <…>; affects AC-…). A revised one is struck through (~~…~~), never deleted. -->

## Open questions

<!-- Only what may not be decided by default (spec 149): security or access, money, destroying or migrating data, or a request too ambiguous to build. Approval is refused while any is open. Strike answered ones (~~…~~) and fold the answer into the criteria. -->

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-10 created from the system plan, with its criteria (spec 147)
- 2026-12-10 approved
- 2026-12-10 building
- 2026-12-10 done
