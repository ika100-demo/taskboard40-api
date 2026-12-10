"""HTTP routes for tasks."""

import structlog
from fastapi import APIRouter, Depends, Request

from taskboard40_api.tasks.models import Task, TaskCreate
from taskboard40_api.tasks.repository import TaskRepository

router = APIRouter(tags=["tasks"])
logger = structlog.get_logger(__name__)


def get_task_repository(request: Request) -> TaskRepository:
    repository: TaskRepository = request.app.state.task_repository
    return repository


@router.post("/tasks", status_code=201, response_model=Task)
def create_task(
    data: TaskCreate,
    repository: TaskRepository = Depends(get_task_repository),  # noqa: B008
) -> Task:
    task = repository.add(data)
    logger.info("task_created", task_id=task.id)
    return task


@router.get("/tasks", response_model=list[Task])
def list_tasks(
    repository: TaskRepository = Depends(get_task_repository),  # noqa: B008
) -> list[Task]:
    return repository.list()
