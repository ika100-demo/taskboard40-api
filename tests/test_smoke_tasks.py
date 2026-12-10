"""Smoke tests for spec 001 (AC-001.1, AC-001.3, AC-001.4): base URL only."""

from __future__ import annotations

import uuid

import httpx
import pytest


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_list_tasks_is_json_array(smoke_base_url: str) -> None:  # AC-001.3
    # A shared instance may hold other tasks, so no empty-list assertion: the
    # list is a JSON array of task objects that contains a task created here.
    title = f"smoke-{uuid.uuid4()}"
    created = httpx.post(smoke_base_url + "/tasks", json={"title": title}, timeout=10)
    assert created.status_code == 201
    r = httpx.get(smoke_base_url + "/tasks", timeout=10)
    assert r.status_code == 200
    listed = r.json()
    assert isinstance(listed, list)
    for item in listed:
        assert {"id", "title", "due_date"} <= set(item)
    assert [t for t in listed if t["title"] == title] == [created.json()]


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_create_task(smoke_base_url: str) -> None:  # AC-001.1
    title = f"smoke-{uuid.uuid4()}"
    r = httpx.post(
        smoke_base_url + "/tasks",
        json={"title": title, "due_date": "2027-01-15"},
        timeout=10,
    )
    assert r.status_code == 201
    body = r.json()
    assert isinstance(body["id"], str) and body["id"]
    assert body["title"] == title
    assert body["due_date"] == "2027-01-15"


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_list_tasks_in_creation_order(smoke_base_url: str) -> None:  # AC-001.4
    created = []
    for _ in range(3):
        r = httpx.post(
            smoke_base_url + "/tasks",
            json={"title": f"smoke-{uuid.uuid4()}"},
            timeout=10,
        )
        assert r.status_code == 201
        created.append(r.json())
    r = httpx.get(smoke_base_url + "/tasks", timeout=10)
    assert r.status_code == 200
    listed = r.json()
    it = iter(listed)
    # each created task appears, in order, as a sub-sequence of the list
    for task in created:
        assert any(t == task for t in it)
