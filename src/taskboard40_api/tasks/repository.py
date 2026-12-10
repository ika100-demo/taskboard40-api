"""Postgres-backed task repository."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

import structlog
from sqlalchemy import Engine, text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from taskboard40_api.tasks.models import Task, TaskCreate

logger = structlog.get_logger(__name__)

_STORAGE_ERRORS = (OperationalError, InterfaceError, PoolTimeoutError)

_LOCK_SQL = text("SELECT pg_advisory_xact_lock(400402)")
_CREATE_SQL = text(
    """
    CREATE TABLE IF NOT EXISTS tasks (
      seq        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      id         UUID NOT NULL UNIQUE,
      title      TEXT NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
      due_date   DATE NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """
)
_INSERT_SQL = text(
    "INSERT INTO tasks (id, title, due_date) VALUES (:id, :title, :due_date) "
    "RETURNING id::text, title, due_date"
)
_LIST_SQL = text("SELECT id::text, title, due_date FROM tasks ORDER BY seq")


class StorageUnavailable(Exception):  # noqa: N818 - name fixed by the design
    """The database cannot be reached or did not answer in time."""


class TaskRepository:
    """Tasks in Postgres, in creation order."""

    def __init__(self, engine: Engine, probe_engine: Engine) -> None:
        self._engine = engine
        self._probe_engine = probe_engine
        self._schema_ready = False
        self._schema_lock = threading.Lock()

    @contextmanager
    def _storage(self, operation: str) -> Iterator[None]:
        try:
            yield
        except _STORAGE_ERRORS as exc:
            logger.warning("storage_unavailable", operation=operation, error=type(exc).__name__)
            raise StorageUnavailable("storage unavailable") from exc

    def _create_schema(self, engine: Engine) -> None:
        with engine.begin() as conn:
            conn.execute(_LOCK_SQL)
            conn.execute(_CREATE_SQL)

    def ensure_schema(self) -> None:
        """Create the table once; raises StorageUnavailable while the database is down."""
        if self._schema_ready:
            return
        with self._schema_lock:
            if self._schema_ready:
                return
            with self._storage("schema"):
                self._create_schema(self._engine)
            self._schema_ready = True
            logger.info("schema_ready")

    def try_ensure_schema(self) -> bool:
        """Like ensure_schema, but never raises; logs schema_deferred on failure."""
        try:
            self.ensure_schema()
        except StorageUnavailable:
            logger.warning("schema_deferred")
            return False
        return True

    def add(self, data: TaskCreate) -> Task:
        self.ensure_schema()
        params = {"id": str(uuid.uuid4()), "title": data.title, "due_date": data.due_date}
        with self._storage("add"), self._engine.begin() as conn:
            row = conn.execute(_INSERT_SQL, params).one()
        return _to_task(row.id, row.title, row.due_date)

    def list(self) -> list[Task]:
        self.ensure_schema()
        with self._storage("list"), self._engine.begin() as conn:
            rows = conn.execute(_LIST_SQL).all()
        return [_to_task(r.id, r.title, r.due_date) for r in rows]

    def ping(self) -> bool:
        """True when the database answers SELECT 1 and the table exists."""
        try:
            if not self._schema_ready:
                with self._schema_lock:
                    if not self._schema_ready:
                        with self._storage("schema"):
                            self._create_schema(self._probe_engine)
                        self._schema_ready = True
                        logger.info("schema_ready")
            with self._storage("ping"), self._probe_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except StorageUnavailable:
            return False
        return True

    def dispose(self) -> None:
        self._engine.dispose()
        self._probe_engine.dispose()


def _to_task(task_id: str, title: str, due_date: date | None) -> Task:
    return Task(id=task_id, title=title, due_date=due_date)
