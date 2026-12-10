"""Unit tests for task models and the in-memory store."""

from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from taskboard40_api.tasks import TaskCreate, TaskStore


def _errors(**data: Any) -> list[tuple[str, str]]:
    with pytest.raises(ValidationError) as exc:
        TaskCreate(**data)
    return [(str(e["loc"][0]), e["type"]) for e in exc.value.errors()]


def test_title_length_boundaries() -> None:
    assert TaskCreate(title="a" * 200).title == "a" * 200
    assert _errors(title="a" * 201) == [("title", "string_too_long")]


def test_title_invalid() -> None:
    assert _errors() == [("title", "missing")]
    assert _errors(title=123) == [("title", "string_type")]
    assert _errors(title="") == [("title", "string_too_short")]
    assert _errors(title="   ") == [("title", "value_error")]


def test_title_not_trimmed() -> None:
    assert TaskCreate(title="  x ").title == "  x "


@pytest.mark.parametrize("bad", ["15.01.2027", "2027-02-30", 20270115, "2027-01-15T00:00:00"])
def test_due_date_invalid(bad: Any) -> None:
    assert _errors(title="t", due_date=bad) == [("due_date", "value_error")]


def test_due_date_valid_none_and_past() -> None:
    assert TaskCreate(title="t").due_date is None
    assert TaskCreate(title="t", due_date=None).due_date is None
    assert TaskCreate(title="t", due_date="1999-12-31").due_date == date(1999, 12, 31)


def test_extra_field_ignored() -> None:
    task = TaskCreate(title="t", other="x")  # type: ignore[call-arg]
    assert not hasattr(task, "other")


def test_store_order_and_unique_ids() -> None:
    store = TaskStore()
    assert store.list() == []
    a = store.add(TaskCreate(title="a"))
    b = store.add(TaskCreate(title="b", due_date="2027-01-15"))  # type: ignore[arg-type]
    assert [t.title for t in store.list()] == ["a", "b"]
    assert a.id != b.id
    assert b.due_date == date(2027, 1, 15)
    store.list().clear()
    assert len(store.list()) == 2
