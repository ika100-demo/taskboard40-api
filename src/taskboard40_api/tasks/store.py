"""In-memory task store."""

import threading
import uuid

from taskboard40_api.tasks.models import Task, TaskCreate


class TaskStore:
    def __init__(self) -> None:
        self._tasks: list[Task] = []
        self._lock = threading.Lock()

    def add(self, data: TaskCreate) -> Task:
        task = Task(id=str(uuid.uuid4()), title=data.title, due_date=data.due_date)
        with self._lock:
            self._tasks.append(task)
        return task

    def list(self) -> list[Task]:
        with self._lock:
            return list(self._tasks)
