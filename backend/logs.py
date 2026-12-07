"""The request ID that ties together every log line written for one request.

The logging middleware sets the ID when a request arrives. Every log record
written while the request is handled carries it as ``record.request_id``, and
the log format prints it, so no log call passes it by hand. A line written
outside any request carries ``-``.
"""

import logging
from contextvars import ContextVar
from typing import Any

FORMAT = "%(asctime)s %(levelname)s %(name)s request_id=%(request_id)s %(message)s"
NO_REQUEST = "-"

request_id: ContextVar[str] = ContextVar("request_id", default=NO_REQUEST)


class RequestRecord(logging.LogRecord):
    """A log record that carries the ID of the request it was written for.

    Parameters
    ----------
    *args : Any
        The arguments of ``logging.LogRecord``.
    **kwargs : Any
        Its keyword arguments.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.request_id = request_id.get()


def setup() -> None:
    """Log at INFO level, with the request ID on every line.

    The backend's entry point calls this once. Calling it again changes nothing.
    """
    logging.setLogRecordFactory(RequestRecord)
    logging.basicConfig(level=logging.INFO, format=FORMAT)
