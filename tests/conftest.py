"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from taskboard40_api.main import app


@pytest.fixture()
def client() -> Iterator[TestClient]:
    """A TestClient for the FastAPI application, with lifespan run."""
    with TestClient(app) as c:
        yield c
