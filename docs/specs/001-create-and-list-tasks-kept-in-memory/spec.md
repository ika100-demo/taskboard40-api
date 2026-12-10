---
spec_id: 001-create-and-list-tasks-kept-in-memory
title: Create and list tasks kept in memory
status: done
priority: P1
shape: service-python
---

# 001 — Create and list tasks kept in memory

## Problem

The Task API so far only reports its own health and metrics; a client has no way to record a task or see the tasks recorded. This first feature lets a client create tasks, each with a title and an optional due date, and list them. Tasks are kept in memory only, so the API can be used and demonstrated now, before any storage is chosen.

## Stories

As an API client, I want to create a task with a title and, if I have one, a due date, so that the task is recorded.

As an API client, I want to list all recorded tasks, so that I can see what is to be done and by when.

## Acceptance criteria

- **AC-001.1** Given a running service, when a client sends `POST /tasks` with `{"title": "Buy milk", "due_date": "2027-01-15"}`, then the response is 201 with a JSON object holding a server-generated non-empty string `id`, `title` "Buy milk" and `due_date` "2027-01-15". (smoke)
- **AC-001.2** Given a running service, when a client sends `POST /tasks` with only `{"title": "Call Anna"}`, then the response is 201 and the returned task has `due_date` null.
- **AC-001.3** Given no task has been created since the service started, when a client sends `GET /tasks`, then the response is 200 with an empty JSON array `[]`.
- **AC-001.4** Given tasks "A", "B" and "C" were created in this order, when a client sends `GET /tasks`, then the response is 200 with a JSON array of exactly those three tasks in creation order, each with the same `id`, `title` and `due_date` that its create response returned. (smoke)
- **AC-001.5** Given a running service, when a client sends `POST /tasks` with the `title` missing, not a string, empty, only whitespace, or longer than 200 characters, then the response is 422 naming the `title` field, and a following `GET /tasks` does not contain a new task.
- **AC-001.6** Given a running service, when a client sends `POST /tasks` with a `due_date` that is not a calendar date in the form `YYYY-MM-DD` (such as "15.01.2027" or "2027-02-30"), then the response is 422 naming the `due_date` field, and no task is created.
- ~~**AC-001.7**~~ superseded by AC-002.1 on 2026-12-10: Given tasks were created, when the service restarts, then `GET /tasks` returns `[]`, because tasks are kept in memory only.

## Non-goals

- Persistent storage; tasks are lost on restart.
- Reading, updating, completing or deleting a single task.
- Filtering, sorting options and pagination of the list.
- Fields other than `title` and `due_date` (description, status, assignee).
- Sharing tasks between several running instances of the service.
- Authentication and access control: anyone who can reach the service may create and list tasks; access control gets its own spec.

## Assumptions

- **A1** The endpoints are `POST /tasks` and `GET /tasks`, with fields `id`, `title`, `due_date` (other option: other names such as `/api/v1/tasks`, `dueDate`; affects AC-001.1 to AC-001.7).
- **A2** The due date is a calendar date without time, `YYYY-MM-DD`; dates in the past are accepted (other option: date-time with time zone, or reject past dates; affects AC-001.1, AC-001.6).
- **A3** A title is 1 to 200 characters and must contain at least one non-whitespace character; it is stored as sent (other option: trim surrounding whitespace, another length limit; affects AC-001.5).
- **A4** The `id` is a server-generated unique string (a UUID), never supplied by the client (other option: sequential integers; affects AC-001.1, AC-001.4).
- **A5** `GET /tasks` returns a bare JSON array in creation order, without pagination or a cap on the number of tasks (other option: an envelope object with paging, or sorting by due date; affects AC-001.3, AC-001.4).
- **A6** Invalid input answers 422 in the service's standard validation error format naming the offending field (other option: 400 with a custom error body; affects AC-001.5, AC-001.6).
- **A7** Unknown extra fields in the create request are ignored (other option: reject with 422; affects AC-001.1).

## Notes for the architect

- Several replicas would each hold their own tasks; with in-memory storage the service should run as one instance until storage is chosen.
- The smoke tests for AC-001.1 and AC-001.4 create data (`smoke-<uuid>` titles) and therefore run in dev only; a read-only smoke check that `GET /tasks` answers 200 with a JSON array keeps the list checked in staging and prod.

## Open questions

- ~~May anyone who can reach the service create and list tasks without authentication? (suggested: yes, no authentication in this spec; access control becomes its own spec; affects AC-001.1 to AC-001.6)~~ Answered 2026-12-10: yes, no authentication in this spec; access control gets its own spec (see Non-goals).

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-10 created
- 2026-12-10 priority P1 proposed: P1: normal bug or feature
- 2026-12-10 amended: open question on authentication answered (no authentication in this spec), access control added to Non-goals
- 2026-12-10 approved
- 2026-12-10 building
- 2026-12-10 done
- 2026-12-10 AC-001.7 superseded by AC-002.1
