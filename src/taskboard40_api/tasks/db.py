"""Database configuration and SQLAlchemy engine factories."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import Engine, create_engine
from sqlalchemy.pool import NullPool

_DRIVER_SCHEME = "postgresql+psycopg"
_REWRITTEN_SCHEMES = ("postgres://", "postgresql://")


def database_url_from_env() -> str:
    """Return DATABASE_URL with the scheme normalised to the psycopg 3 driver.

    Raises RuntimeError when it is missing or has another scheme. The message
    never contains the URL, because it holds the password.
    """
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        raise RuntimeError("DATABASE_URL is not set")
    for scheme in _REWRITTEN_SCHEMES:
        if raw.startswith(scheme):
            return f"{_DRIVER_SCHEME}://{raw[len(scheme) :]}"
    if raw.startswith(f"{_DRIVER_SCHEME}://"):
        return raw
    raise RuntimeError("DATABASE_URL has an unsupported scheme (use postgresql://)")


def _connect_args(statement_timeout_ms: int) -> dict[str, Any]:
    return {
        "connect_timeout": 2,
        "options": f"-c statement_timeout={statement_timeout_ms}",
        "keepalives": 1,
        "keepalives_idle": 5,
        "keepalives_interval": 2,
        "keepalives_count": 2,
        "application_name": "taskboard40-api",
    }


def make_engine(url: str) -> Engine:
    """The request engine: a QueuePool that replaces dead connections on checkout."""
    return create_engine(
        url,
        pool_size=5,
        max_overflow=5,
        pool_timeout=2,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args=_connect_args(3000),
    )


def make_probe_engine(url: str) -> Engine:
    """The readiness engine: no pool, so hung probes never take request slots."""
    return create_engine(
        url,
        poolclass=NullPool,
        connect_args=_connect_args(1000),
    )
