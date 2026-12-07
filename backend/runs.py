"""Runs of the queue agent, each with the to-do list it keeps and its summary."""

import logging
import sqlite3

from backend.db import now
from backend.errors import RuleError
from backend.schemas import Run, Todo, TodoStatus

logger = logging.getLogger("undercover.runs")

RUN_SQL = """
SELECT run_id, cap, started_at, ended_at, summary
FROM runs
WHERE run_id = ?
"""
CURRENT_RUN_SQL = """
SELECT run_id
FROM runs
ORDER BY started_at DESC, rowid DESC
LIMIT 1
"""
TODOS_SQL = """
SELECT position, content, status
FROM todos
WHERE run_id = ?
ORDER BY position
"""


def start_run(db: sqlite3.Connection, run_id: str, cap: int) -> None:
    """Start a run of the queue agent.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    run_id : str
        The run's ID.
    cap : int
        The most claims the run may start.

    Raises
    ------
    RuleError
        409 if a run with this ID already exists.
    """
    # One statement, so two requests can't both start the same run.
    with db:
        started = db.execute(
            "INSERT INTO runs (run_id, cap, started_at) VALUES (?, ?, ?) "
            "ON CONFLICT (run_id) DO NOTHING",
            (run_id, cap, now()),
        ).rowcount
    if not started:
        raise RuleError(409, f"Run {run_id} already exists")
    logger.info("run.started run_id=%s cap=%s", run_id, cap)


def write_todos(
    db: sqlite3.Connection, run_id: str, todos: list[tuple[str, TodoStatus]]
) -> None:
    """Replace a running run's to-do list.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    run_id : str
        The run's ID.
    todos : list[tuple[str, TodoStatus]]
        Each item's content and status, in order.

    Raises
    ------
    RuleError
        404 if there is no such run, or 409 if it has ended.
    """
    with db:
        _running(db, run_id)
        db.execute("DELETE FROM todos WHERE run_id = ?", (run_id,))
        db.executemany(
            "INSERT INTO todos VALUES (?, ?, ?, ?)",
            [
                (run_id, position, content, status)
                for position, (content, status) in enumerate(todos, start=1)
            ],
        )
    logger.info("todos.written run_id=%s items=%s", run_id, len(todos))


def end_run(db: sqlite3.Connection, run_id: str, summary: str) -> None:
    """End a run with its summary for the handlers.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    run_id : str
        The run's ID.
    summary : str
        The summary for the handlers.

    Raises
    ------
    RuleError
        404 if there is no such run, or 409 if it has already ended.
    """
    with db:
        _running(db, run_id)
        db.execute(
            "UPDATE runs SET ended_at = ?, summary = ? WHERE run_id = ?",
            (now(), summary, run_id),
        )
    logger.info("run.ended run_id=%s", run_id)


def get_run(db: sqlite3.Connection, run_id: str) -> Run | None:
    """Get a run with its to-do list.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    run_id : str
        The run's ID.

    Returns
    -------
    Run or None
        The run, or None if there is no such run. Its end time and summary are
        None until it ends.
    """
    row = db.execute(RUN_SQL, (run_id,)).fetchone()
    if row is None:
        return None
    todos = [Todo.model_validate(dict(r)) for r in db.execute(TODOS_SQL, (run_id,))]
    return Run.model_validate({**dict(row), "todos": todos})


def current_run(db: sqlite3.Connection) -> Run | None:
    """Get the latest run started, with its to-do list.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.

    Returns
    -------
    Run or None
        The run, or None before the first run.
    """
    row = db.execute(CURRENT_RUN_SQL).fetchone()
    if row is None:
        return None
    return get_run(db, row["run_id"])


def _running(db: sqlite3.Connection, run_id: str) -> None:
    """Check that a run exists and hasn't ended, or raise a 404 or a 409."""
    row = db.execute(RUN_SQL, (run_id,)).fetchone()
    if row is None:
        raise RuleError(404, f"Run {run_id} not found")
    if row["ended_at"] is not None:
        raise RuleError(409, f"Run {run_id} has ended")
