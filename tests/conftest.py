"""Shared pytest fixtures: a real Postgres (testcontainers or TEST_DATABASE_URL)."""

from __future__ import annotations

import os
import socket
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from fastapi.testclient import TestClient

from taskboard40_api.main import app
from tests.db_proxy import DbProxy


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    """URL of a real Postgres: TEST_DATABASE_URL, else one container for the session."""
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        yield url
        return
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgres:16-alpine") as pg:
        host = pg.get_container_host_ip()
        port = pg.get_exposed_port(5432)
        yield f"postgresql://{pg.username}:{pg.password}@{host}:{port}/{pg.dbname}"


@pytest.fixture(autouse=True)
def _database(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point DATABASE_URL at the test database and empty the tasks table."""
    if request.node.get_closest_marker("smoke"):
        return  # smoke tests reach a deployed service, not the app or a database
    url = request.getfixturevalue("postgres_url")
    monkeypatch.setenv("DATABASE_URL", url)
    with psycopg.connect(url, autocommit=True, connect_timeout=10) as conn:
        row = conn.execute("SELECT to_regclass('public.tasks')").fetchone()
        if row and row[0] is not None:
            conn.execute("TRUNCATE tasks")


@pytest.fixture()
def client() -> Iterator[TestClient]:
    """A TestClient for the FastAPI application, with lifespan run."""
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db_proxy(postgres_url: str) -> Iterator[DbProxy]:
    """A proxy in front of the test database; `.cut()` simulates an outage."""
    proxy = DbProxy(postgres_url)
    try:
        yield proxy
    finally:
        proxy.close()


@pytest.fixture()
def unreachable_database_url(postgres_url: str) -> str:
    """A database URL to a local port with no listener."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = urlsplit(postgres_url)
    auth = ""
    if p.username is not None:
        auth = p.username + (f":{p.password}" if p.password is not None else "") + "@"
    return urlunsplit((p.scheme, f"{auth}127.0.0.1:{port}", p.path, p.query, ""))


@pytest.fixture()
def contract_send(client: TestClient) -> Any:
    """(endpoint, body) -> (status, json or text), against the DB-backed app in-process."""

    def send(endpoint: str, body: dict[str, Any]) -> tuple[int, Any]:
        method, path = endpoint.split(" ", 1)
        response = client.request(method, path, json=body)
        try:
            return response.status_code, response.json()
        except ValueError:
            return response.status_code, response.text

    return send
