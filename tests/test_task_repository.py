"""TaskRepository against a real Postgres (see conftest.postgres_url)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from taskboard40_api.tasks.db import database_url_from_env, make_engine, make_probe_engine
from taskboard40_api.tasks.models import TaskCreate
from taskboard40_api.tasks.repository import StorageUnavailable, TaskRepository
from tests.db_proxy import DbProxy


def _repo(url: str) -> TaskRepository:
    return TaskRepository(make_engine(url), make_probe_engine(url))


@pytest.fixture()
def repo() -> Iterator[TaskRepository]:
    r = _repo(database_url_from_env())
    try:
        yield r
    finally:
        r.dispose()


def test_add_and_list_in_creation_order_across_instances(repo: TaskRepository) -> None:
    first = repo.add(TaskCreate(title="A"))
    second = repo.add(TaskCreate(title="B", due_date="2030-01-02"))  # type: ignore[arg-type]
    assert first.id != second.id
    other = _repo(database_url_from_env())
    try:
        tasks = other.list()
    finally:
        other.dispose()
    assert [t.title for t in tasks] == ["A", "B"]
    assert tasks[0].due_date is None
    assert str(tasks[1].due_date) == "2030-01-02"


def test_ensure_schema_is_idempotent(repo: TaskRepository) -> None:
    repo.ensure_schema()
    repo.ensure_schema()
    assert repo.list() == []


def test_try_ensure_schema_never_raises(unreachable_database_url: str) -> None:
    r = _repo(unreachable_database_url.replace("postgresql://", "postgresql+psycopg://"))
    try:
        assert r.try_ensure_schema() is False
        assert r.ping() is False
    finally:
        r.dispose()


def test_storage_unavailable_through_cut_proxy_and_recovery(
    db_proxy: DbProxy,
) -> None:
    r = _repo(_normalise(db_proxy.url))
    try:
        r.ensure_schema()
        db_proxy.cut()
        with pytest.raises(StorageUnavailable):
            r.add(TaskCreate(title="lost"))
        with pytest.raises(StorageUnavailable):
            r.list()
        assert r.ping() is False
        db_proxy.restore()
        assert r.ping() is True
        assert r.list() == []
    finally:
        r.dispose()


def test_schema_created_after_start_during_outage(db_proxy: DbProxy) -> None:
    db_proxy.cut()
    r = _repo(_normalise(db_proxy.url))
    try:
        assert r.try_ensure_schema() is False
        db_proxy.restore()
        assert r.add(TaskCreate(title="late")).title == "late"
    finally:
        r.dispose()


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_url_scheme_is_normalised(monkeypatch: pytest.MonkeyPatch, scheme: str) -> None:
    monkeypatch.setenv("DATABASE_URL", f"{scheme}://u:pw@h:5432/d")
    assert database_url_from_env() == "postgresql+psycopg://u:pw@h:5432/d"


def test_missing_url_raises_without_leaking(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        database_url_from_env()


def test_unsupported_scheme_raises_without_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "mysql://u:secret@h/d")
    with pytest.raises(RuntimeError) as info:
        database_url_from_env()
    assert "secret" not in str(info.value)


def _normalise(url: str) -> str:
    return url.replace("postgresql://", "postgresql+psycopg://", 1)
