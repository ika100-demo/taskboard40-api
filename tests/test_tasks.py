"""Acceptance tests for spec 001: create and list tasks kept in memory."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from taskboard40_api.main import app


@contextmanager
def fresh_client() -> Iterator[TestClient]:
    """A client whose lifespan runs, so the task store starts empty."""
    with TestClient(app) as c:
        yield c


def _loc_last(response) -> list[str]:  # type: ignore[no-untyped-def]
    return [e["loc"][-1] for e in response.json()["detail"]]


def test_create_task_with_due_date():  # AC-001.1
    with fresh_client() as c:
        r = c.post("/tasks", json={"title": "Buy milk", "due_date": "2027-01-15"})
        assert r.status_code == 201
        body = r.json()
        assert isinstance(body["id"], str) and body["id"]
        assert body["title"] == "Buy milk"
        assert body["due_date"] == "2027-01-15"


def test_create_task_without_due_date():  # AC-001.2
    with fresh_client() as c:
        r = c.post("/tasks", json={"title": "Call Anna"})
        assert r.status_code == 201
        body = r.json()
        assert body["title"] == "Call Anna"
        assert body["due_date"] is None
        assert isinstance(body["id"], str) and body["id"]


def test_list_is_empty_initially():  # AC-001.3
    with fresh_client() as c:
        r = c.get("/tasks")
        assert r.status_code == 200
        assert r.json() == []


def test_list_returns_tasks_in_creation_order():  # AC-001.4
    with fresh_client() as c:
        created = []
        for title in ("A", "B", "C"):
            r = c.post("/tasks", json={"title": title})
            assert r.status_code == 201
            created.append(r.json())
        r = c.get("/tasks")
        assert r.status_code == 200
        assert r.json() == created
        assert [t["title"] for t in r.json()] == ["A", "B", "C"]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"due_date": "2027-01-15"},
        {"title": 123},
        {"title": None},
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 201},
    ],
    ids=["missing", "missing-with-date", "int", "null", "empty", "whitespace", "too-long"],
)
def test_invalid_title_rejected(payload):  # AC-001.5
    with fresh_client() as c:
        r = c.post("/tasks", json=payload)
        assert r.status_code == 422
        assert "title" in _loc_last(r)
        assert c.get("/tasks").json() == []


def test_title_of_200_chars_accepted():  # AC-001.5
    with fresh_client() as c:
        r = c.post("/tasks", json={"title": "x" * 200})
        assert r.status_code == 201


@pytest.mark.parametrize("due", ["15.01.2027", "2027-02-30", "2027-13-01", "tomorrow", 20270115])
def test_invalid_due_date_rejected(due):  # AC-001.6
    with fresh_client() as c:
        r = c.post("/tasks", json={"title": "Bad date", "due_date": due})
        assert r.status_code == 422
        assert "due_date" in _loc_last(r)
        assert c.get("/tasks").json() == []


def test_tasks_are_gone_after_restart():  # AC-001.7
    with fresh_client() as c:
        assert c.post("/tasks", json={"title": "Temp"}).status_code == 201
        assert len(c.get("/tasks").json()) == 1
    with fresh_client() as c:
        assert c.get("/tasks").json() == []
