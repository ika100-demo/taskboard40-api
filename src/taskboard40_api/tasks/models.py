"""Task models."""

import re
from datetime import date
from typing import Any

from pydantic import BaseModel, Field, StrictStr, field_validator

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class TaskCreate(BaseModel):
    title: StrictStr = Field(min_length=1, max_length=200)
    due_date: date | None = None

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("title must contain a non-whitespace character")
        return v

    @field_validator("due_date", mode="before")
    @classmethod
    def _due_date_iso(cls, v: Any) -> Any:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("due_date must be a string in YYYY-MM-DD format")
        if not _DATE_RE.fullmatch(v):
            raise ValueError("due_date must be a date in YYYY-MM-DD format")
        return date.fromisoformat(v)


class Task(BaseModel):
    id: str
    title: str
    due_date: date | None
