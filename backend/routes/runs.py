"""The routes for runs of the queue agent and their to-do lists."""

import sqlite3
from typing import Any

from fastapi import APIRouter

from backend import runs
from backend.routes import Db, not_found
from backend.schemas import EndRunIn, RunIn, TodosIn

router = APIRouter()


@router.post("/api/runs", operation_id="start_run")
def start_run(body: RunIn, db: Db) -> dict[str, Any]:
    """Start a run of the queue agent, capped at a number of claims."""
    runs.start_run(db, body.run_id, body.cap)
    return _run(db, body.run_id)


@router.put("/api/runs/{run_id}/todos", operation_id="write_todos")
def write_todos(run_id: str, body: TodosIn, db: Db) -> dict[str, Any]:
    """Replace a running run's to-do list."""
    runs.write_todos(db, run_id, [(todo.content, todo.status) for todo in body.todos])
    return _run(db, run_id)


@router.post("/api/runs/{run_id}/end", operation_id="end_run")
def end_run(run_id: str, body: EndRunIn, db: Db) -> dict[str, Any]:
    """End a run with its summary for the handlers."""
    runs.end_run(db, run_id, body.summary)
    return _run(db, run_id)


@router.get("/api/runs/current", operation_id="get_current_run")
def get_current_run(db: Db) -> dict[str, Any] | None:
    """Get the latest run started, with its to-do list, or null before any run."""
    return runs.current_run(db)


def _run(db: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    """Get a run with its to-do list, or raise a 404."""
    run = runs.get_run(db, run_id)
    if run is None:
        raise not_found("Run", run_id)
    return run
