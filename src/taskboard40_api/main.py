"""FastAPI entry point for taskboard40-api."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio
import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel

from . import __version__, tasks
from .logging_config import configure_logging
from .metrics import MetricsMiddleware
from .tasks import StorageUnavailable, TaskRepository
from .tasks.db import database_url_from_env, make_engine, make_probe_engine
from .tracing import configure_tracing, tracing_enabled

configure_logging(level=os.environ.get("LOG_LEVEL", "INFO"))
if tracing_enabled():
    configure_tracing()


logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Build the Postgres task repository on startup and dispose it on shutdown."""
    try:
        url = database_url_from_env()
    except RuntimeError as exc:
        logger.error("config_error", error=str(exc))
        raise
    repository = TaskRepository(make_engine(url), make_probe_engine(url))
    await anyio.to_thread.run_sync(repository.try_ensure_schema)
    app.state.task_repository = repository
    try:
        yield
    finally:
        repository.dispose()


app = FastAPI(title="taskboard40-api", version=__version__, lifespan=lifespan)
app.include_router(tasks.router)


@app.exception_handler(StorageUnavailable)
async def storage_unavailable_handler(request: Request, exc: StorageUnavailable) -> JSONResponse:
    """Answer storage outages with 503."""
    return JSONResponse(status_code=503, content={"detail": "storage unavailable"})


app.add_middleware(MetricsMiddleware)
if tracing_enabled():
    FastAPIInstrumentor.instrument_app(app)


class HealthResponse(BaseModel):
    status: str


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness probe — returns 200 as long as the process is responding."""
    return HealthResponse(status="ok")


@app.get("/ready", response_model=HealthResponse)
async def ready(request: Request) -> Response:
    """Readiness probe — 200 while the database answers, else 503."""
    repository: TaskRepository = request.app.state.task_repository
    ok = False
    with anyio.move_on_after(1.0):
        ok = await anyio.to_thread.run_sync(repository.ping, abandon_on_cancel=True)
    if ok:
        return JSONResponse(status_code=200, content={"status": "ready"})
    return JSONResponse(status_code=503, content={"status": "unavailable"})


@app.get("/ping")
def ping() -> dict[str, str]:
    """Simple ping endpoint."""
    return {"pong": "taskboard40-api"}


@app.get("/metrics")
def metrics() -> Response:
    """Prometheus scrape endpoint."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
