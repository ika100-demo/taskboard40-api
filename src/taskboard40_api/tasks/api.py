"""HTTP routes for tasks."""

import structlog
from fastapi import APIRouter, Depends, Request

from taskboard40_api.tasks.models import Task, TaskCreate
from taskboard40_api.tasks.store import TaskStore

router = APIRouter(tags=["tasks"])
logger = structlog.get_logger(__name__)


def get_task_store(request: Request) -> TaskStore:
    store: TaskStore = request.app.state.task_store
    return store


@router.post("/tasks", status_code=201, response_model=Task)
def create_task(data: TaskCreate, store: TaskStore = Depends(get_task_store)) -> Task:  # noqa: B008
    task = store.add(data)
    logger.info("task_created", task_id=task.id)
    return task


@router.get("/tasks", response_model=list[Task])
def list_tasks(store: TaskStore = Depends(get_task_store)) -> list[Task]:  # noqa: B008
    return store.list()
