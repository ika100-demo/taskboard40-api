"""Postgres-backed task repository."""

from __future__ import annotations

import os
import socket
import threading
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import contextmanager, suppress
from datetime import date
from typing import Any, TypeVar

import structlog
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from taskboard40_api.tasks.models import Task, TaskCreate

logger = structlog.get_logger(__name__)

_STORAGE_ERRORS = (OperationalError, InterfaceError, PoolTimeoutError)
_DEADLINE_S = 4.0
_PING_DEADLINE_S = 1.5
_T = TypeVar("_T")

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
        self._executor = ThreadPoolExecutor(max_workers=16, thread_name_prefix="task-repo")
        self._raw_lock = threading.Lock()
        self._raw: set[Any] = set()
        for eng in (engine, probe_engine):
            event.listen(eng, "connect", self._track_connect)
            event.listen(eng, "close", self._track_close)

    def _track_connect(self, dbapi_connection: Any, _record: Any) -> None:
        with self._raw_lock:
            self._raw.add(dbapi_connection)

    def _track_close(self, dbapi_connection: Any, _record: Any) -> None:
        with self._raw_lock:
            self._raw.discard(dbapi_connection)

    def _abort_connections(self) -> None:
        """Shut the sockets of all known connections so threads stuck on them fail at once."""
        with self._raw_lock:
            conns = list(self._raw)
        for raw in conns:
            # best effort: the connection may be gone already
            with suppress(Exception):
                fd = raw.pgconn.socket
                with socket.socket(fileno=os.dup(fd)) as sock:
                    sock.shutdown(socket.SHUT_RDWR)

    def _run(self, operation: str, func: Callable[[], _T], timeout: float = _DEADLINE_S) -> _T:
        """Run func in a worker thread with a client-side deadline.

        A server that swallows traffic never answers, so server-side timeouts
        do not fire. On expiry the connections are aborted, which makes the
        stuck worker fail and the pool discard its connection.
        """
        future = self._executor.submit(func)
        try:
            return future.result(timeout=timeout)
        except FutureTimeout:
            future.cancel()
            self._abort_connections()
            logger.warning("storage_unavailable", operation=operation, error="DeadlineExceeded")
            raise StorageUnavailable("storage unavailable") from None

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
                self._run("schema", lambda: self._create_schema(self._engine))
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

        def insert() -> Task:
            with self._engine.begin() as conn:
                row = conn.execute(_INSERT_SQL, params).one()
            return _to_task(row.id, row.title, row.due_date)

        with self._storage("add"):
            return self._run("add", insert)

    def list(self) -> list[Task]:
        self.ensure_schema()

        def select() -> list[Task]:
            with self._engine.begin() as conn:
                rows = conn.execute(_LIST_SQL).all()
            return [_to_task(r.id, r.title, r.due_date) for r in rows]

        with self._storage("list"):
            return self._run("list", select)

    def ping(self) -> bool:
        """True when the database answers SELECT 1 and the table exists."""

        def probe() -> None:
            if not self._schema_ready:
                with self._schema_lock:
                    if not self._schema_ready:
                        self._create_schema(self._probe_engine)
                        self._schema_ready = True
                        logger.info("schema_ready")
            with self._probe_engine.connect() as conn:
                conn.execute(text("SELECT 1"))

        try:
            with self._storage("ping"):
                self._run("ping", probe, _PING_DEADLINE_S)
        except StorageUnavailable:
            return False
        return True

    def dispose(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._engine.dispose()
        self._probe_engine.dispose()


def _to_task(task_id: str, title: str, due_date: date | None) -> Task:
    return Task(id=task_id, title=title, due_date=due_date)
