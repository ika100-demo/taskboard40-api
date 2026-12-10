"""Read-only smoke test for the task list (spec 001); runs in every environment."""

from __future__ import annotations

import json
import urllib.request

import pytest


@pytest.mark.smoke
def test_tasks_list_answers_at_the_base_url(smoke_base_url: str) -> None:
    with urllib.request.urlopen(smoke_base_url + "/tasks", timeout=10) as response:
        assert response.status == 200
        assert isinstance(json.load(response), list)
