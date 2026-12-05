"""The request ID that ties together every log line written for one request."""

from contextvars import ContextVar

request_id: ContextVar[str] = ContextVar("request_id", default="-")
