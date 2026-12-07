"""The API's routes, one module per area, and what they share."""

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException

from backend.db import connect


def get_db() -> Iterator[sqlite3.Connection]:
    """Open a database connection for one request.

    Yields
    ------
    sqlite3.Connection
        A connection, closed when the request ends.
    """
    db = connect()
    try:
        yield db
    finally:
        db.close()


Db = Annotated[sqlite3.Connection, Depends(get_db)]


def not_found(kind: str, key: str) -> HTTPException:
    """Build the 404 error for a missing record.

    Parameters
    ----------
    kind : str
        What sort of record it is, such as ``Policy``.
    key : str
        The ID it was asked for by.

    Returns
    -------
    HTTPException
        A 404 whose detail names the record, such as ``Policy POL-1 not found``.
    """
    return HTTPException(status_code=404, detail=f"{kind} {key} not found")
