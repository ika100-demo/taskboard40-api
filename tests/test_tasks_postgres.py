"""Acceptance tests for spec 002: tasks kept in Postgres instead of memory."""

from __future__ import annotations

import time
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from taskboard40_api.main import app
from tests.db_proxy import DbProxy

STORAGE_DOWN = {"detail": "storage unavailable"}


def _loc_last(response: Any) -> list[str]:
    return [e["loc"][-1] for e in response.json()["detail"]]


def test_tasks_survive_a_restart_in_creation_order():  # AC-002.1
    with TestClient(app) as first:
        a = first.post("/tasks", json={"title": "A", "due_date": "2027-01-15"})
        b = first.post("/tasks", json={"title": "B"})
        assert a.status_code == 201 and b.status_code == 201
        created = [a.json(), b.json()]
    with TestClient(app) as second:
        r = second.get("/tasks")
        assert r.status_code == 200
        assert r.json() == created
        assert [t["title"] for t in r.json()] == ["A", "B"]


def test_many_tasks_keep_creation_order_after_restart():  # AC-002.1
    titles = [f"task-{i}" for i in range(12)]
    with TestClient(app) as first:
        ids = [first.post("/tasks", json={"title": t}).json()["id"] for t in titles]
    with TestClient(app) as second:
        listed = second.get("/tasks").json()
        assert [t["id"] for t in listed] == ids
        assert [t["title"] for t in listed] == titles


def test_create_and_list_contract_holds_on_the_database():  # AC-002.2
    with TestClient(app) as c:
        r = c.post("/tasks", json={"title": "Buy milk", "due_date": "2027-01-15"})
        assert r.status_code == 201
        body = r.json()
        assert set(body) == {"id", "title", "due_date"}
        assert body["title"] == "Buy milk" and body["due_date"] == "2027-01-15"
        r2 = c.post("/tasks", json={"title": "  padded ", "extra": 1})
        assert r2.status_code == 201
        assert r2.json()["title"] == "  padded "
        assert r2.json()["due_date"] is None
        listed = c.get("/tasks")
        assert listed.status_code == 200
        assert listed.json() == [body, r2.json()]
    with TestClient(app) as restarted:  # stored in the database, not in the process
        assert restarted.get("/tasks").json() == [body, r2.json()]


@pytest.mark.parametrize(
    "payload",
    [{}, {"title": 123}, {"title": None}, {"title": ""}, {"title": "   "}, {"title": "x" * 201}],
    ids=["missing", "int", "null", "empty", "whitespace", "too-long"],
)
def test_invalid_title_is_422_and_stores_nothing(payload):  # AC-002.2
    with TestClient(app) as c:
        assert c.post("/tasks", json={"title": "kept"}).status_code == 201
        r = c.post("/tasks", json=payload)
        assert r.status_code == 422
        assert "title" in _loc_last(r)
    with TestClient(app) as restarted:
        assert [t["title"] for t in restarted.get("/tasks").json()] == ["kept"]


@pytest.mark.parametrize("due", ["15.01.2027", "2027-02-30", "2027-13-01", 20270115])
def test_invalid_due_date_is_422_and_stores_nothing(due):  # AC-002.2
    with TestClient(app) as c:
        assert c.post("/tasks", json={"title": "kept"}).status_code == 201
        r = c.post("/tasks", json={"title": "Bad date", "due_date": due})
        assert r.status_code == 422
        assert "due_date" in _loc_last(r)
    with TestClient(app) as restarted:
        assert [t["title"] for t in restarted.get("/tasks").json()] == ["kept"]


def test_title_of_200_chars_is_stored():  # AC-002.2
    with TestClient(app) as c:
        assert c.post("/tasks", json={"title": "x" * 200}).status_code == 201
    with TestClient(app) as restarted:
        assert [len(t["title"]) for t in restarted.get("/tasks").json()] == [200]


def test_post_during_outage_is_503_and_stores_nothing(
    db_proxy: DbProxy, monkeypatch: pytest.MonkeyPatch
):  # AC-002.3
    monkeypatch.setenv("DATABASE_URL", db_proxy.url)
    with TestClient(app) as c:
        assert c.post("/tasks", json={"title": "before"}).status_code == 201
        db_proxy.cut()
        start = time.monotonic()
        r = c.post("/tasks", json={"title": "during-outage"})
        elapsed = time.monotonic() - start
        assert r.status_code == 503
        assert r.json() == STORAGE_DOWN
        assert elapsed < 5
        db_proxy.restore()
        listed = c.get("/tasks")
        assert listed.status_code == 200
        assert [t["title"] for t in listed.json()] == ["before"]


def test_post_to_a_hanging_database_is_503_within_5s(
    db_proxy: DbProxy, monkeypatch: pytest.MonkeyPatch
):  # AC-002.3
    monkeypatch.setenv("DATABASE_URL", db_proxy.url)
    with TestClient(app) as c:
        assert c.post("/tasks", json={"title": "before"}).status_code == 201
        db_proxy.hang()
        start = time.monotonic()
        r = c.post("/tasks", json={"title": "during-hang"})
        elapsed = time.monotonic() - start
        assert r.status_code == 503
        assert r.json() == STORAGE_DOWN
        assert elapsed < 5
        db_proxy.restore()
        listed = c.get("/tasks")
        assert listed.status_code == 200
        assert [t["title"] for t in listed.json()] == ["before"]


def test_post_to_a_service_started_without_database_is_503(
    unreachable_database_url: str, monkeypatch: pytest.MonkeyPatch
):  # AC-002.3
    monkeypatch.setenv("DATABASE_URL", unreachable_database_url)
    with TestClient(app) as c:
        start = time.monotonic()
        r = c.post("/tasks", json={"title": "nowhere"})
        assert time.monotonic() - start < 5
        assert r.status_code == 503
        assert r.json() == STORAGE_DOWN


def test_get_during_outage_is_503(db_proxy: DbProxy, monkeypatch: pytest.MonkeyPatch):  # AC-002.4
    monkeypatch.setenv("DATABASE_URL", db_proxy.url)
    with TestClient(app) as c:
        assert c.post("/tasks", json={"title": "before"}).status_code == 201
        db_proxy.cut()
        start = time.monotonic()
        r = c.get("/tasks")
        elapsed = time.monotonic() - start
        assert r.status_code == 503
        assert r.json() == STORAGE_DOWN
        assert elapsed < 5


def test_get_to_a_hanging_database_is_503_within_5s(
    db_proxy: DbProxy, monkeypatch: pytest.MonkeyPatch
):  # AC-002.4
    monkeypatch.setenv("DATABASE_URL", db_proxy.url)
    with TestClient(app) as c:
        assert c.post("/tasks", json={"title": "before"}).status_code == 201
        db_proxy.hang()
        start = time.monotonic()
        r = c.get("/tasks")
        elapsed = time.monotonic() - start
        assert r.status_code == 503
        assert r.json() == STORAGE_DOWN
        assert elapsed < 5


def test_get_to_a_service_started_without_database_is_503(
    unreachable_database_url: str, monkeypatch: pytest.MonkeyPatch
):  # AC-002.4
    monkeypatch.setenv("DATABASE_URL", unreachable_database_url)
    with TestClient(app) as c:
        start = time.monotonic()
        r = c.get("/tasks")
        assert time.monotonic() - start < 5
        assert r.status_code == 503
        assert r.json() == STORAGE_DOWN


def test_started_during_outage_recovers_without_restart(
    db_proxy: DbProxy, postgres_url: str, monkeypatch: pytest.MonkeyPatch
):  # AC-002.5
    with psycopg.connect(postgres_url, autocommit=True, connect_timeout=10) as conn:
        conn.execute("DROP TABLE IF EXISTS tasks")  # the service must create it after recovery
    monkeypatch.setenv("DATABASE_URL", db_proxy.url)
    db_proxy.cut()
    with TestClient(app) as c:
        assert c.get("/ready").status_code == 503
        assert c.get("/health").status_code == 200
        db_proxy.restore()
        assert c.get("/ready").status_code == 200
        r = c.post("/tasks", json={"title": "after-outage"})
        assert r.status_code == 201
        listed = c.get("/tasks")
        assert listed.status_code == 200
        assert listed.json() == [r.json()]


def test_outage_of_a_running_service_recovers_without_restart(
    db_proxy: DbProxy, monkeypatch: pytest.MonkeyPatch
):  # AC-002.5
    monkeypatch.setenv("DATABASE_URL", db_proxy.url)
    with TestClient(app) as c:
        assert c.get("/ready").status_code == 200
        first = c.post("/tasks", json={"title": "first"})
        assert first.status_code == 201
        db_proxy.cut()
        assert c.get("/ready").status_code == 503
        assert c.get("/health").status_code == 200
        db_proxy.restore()
        assert c.get("/ready").status_code == 200
        second = c.post("/tasks", json={"title": "second"})
        assert second.status_code == 201
        assert c.get("/tasks").json() == [first.json(), second.json()]


def test_service_without_reachable_database_is_not_ready_but_healthy(
    unreachable_database_url: str, monkeypatch: pytest.MonkeyPatch
):  # AC-002.5
    monkeypatch.setenv("DATABASE_URL", unreachable_database_url)
    with TestClient(app) as c:
        assert c.get("/ready").status_code == 503
        assert c.get("/health").status_code == 200
