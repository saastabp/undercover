"""The agent's copies of the backend's names, checked against the backend's own.

The agent's code reaches the backend only through its API, so it can't import
``backend/schemas.py``. These tests can, and fail if the copies drift.
"""

from typing import get_args

import pytest

from agent import api, queue
from backend import schemas

NAMES = ["ClaimStatus", "DecisionKind", "PaymentState", "StepKind", "TodoStatus"]
RECORDS = ["Claim", "ClaimSummary", "Decision", "FailedRun"]


@pytest.mark.parametrize("name", [*NAMES, "DocumentName"])
def test_the_agents_names_are_the_backends(name):
    assert set(get_args(getattr(api, name))) == set(get_args(getattr(schemas, name)))


@pytest.mark.parametrize("record", RECORDS)
def test_every_field_the_agent_reads_is_in_the_backends_response(record):
    read = set(getattr(api, record).__annotations__)
    answered = set(getattr(schemas, record).model_fields)
    assert read <= answered, f"Not in the backend's {record}: {read - answered}"


def test_the_agents_to_do_item_is_the_one_the_backend_takes():
    assert queue.Todo.model_fields.keys() == schemas.TodoIn.model_fields.keys()
