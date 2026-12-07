"""The UnderCover backend: the app, its request logging and its error responses.

The routes for each area of the API are in ``backend/routes/``.
"""

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.routing import Match

from backend import logs
from backend.db import init_db
from backend.errors import RuleError
from backend.routes import claims, documents, records, runs
from backend.schemas import Health

logs.setup()
logger = logging.getLogger("undercover.backend")

INTERNAL_ERROR = {"detail": "Internal server error"}
ROUTERS = (claims.router, records.router, documents.router, runs.router)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Create and seed the database when the backend starts.

    Parameters
    ----------
    _ : FastAPI
        The app.

    Yields
    ------
    None
        Control, while the backend runs.
    """
    init_db()
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)


def route_of(request: Request) -> tuple[str, dict[str, Any]]:
    """Find the operation a request is for, before it is routed.

    Parameters
    ----------
    request : Request
        The incoming request.

    Returns
    -------
    tuple[str, dict[str, Any]]
        The operation ID, or the path if no operation matches, and the path
        parameters, such as the claim ID.
    """
    # FastAPI keeps an included router's routes out of app.routes, so search
    # each router's own routes too.
    routes = [*request.app.routes, *(r for router in ROUTERS for r in router.routes)]
    for route in routes:
        if isinstance(route, APIRoute):
            match, child_scope = route.matches(request.scope)
            if match == Match.FULL:
                return route.operation_id or route.name, child_scope["path_params"]
    return request.url.path, {}


@app.middleware("http")
async def log_requests(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    """Log each request on entry and on exit, paired by a request ID.

    The request ID comes from the ``X-Request-ID`` header, or is generated, and is
    returned in the same header. Every log line written for the request carries it.
    An unhandled error is logged with its stack trace and answered with a 500.

    Parameters
    ----------
    request : Request
        The incoming request.
    call_next : RequestResponseEndpoint
        The rest of the app.

    Returns
    -------
    Response
        The app's response.
    """
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    logs.request_id.set(request_id)
    operation, params = route_of(request)
    logger.info(
        "request.start operation=%s method=%s params=%s",
        operation,
        request.method,
        params,
    )
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "request.error operation=%s status=500 body=%s",
            operation,
            json.dumps(INTERNAL_ERROR),
        )
        response = JSONResponse(INTERNAL_ERROR, status_code=500)
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "request.end operation=%s status=%s duration_ms=%.1f",
        operation,
        response.status_code,
        (time.perf_counter() - start) * 1000,
    )
    return response


@app.exception_handler(StarletteHTTPException)
async def log_http_error(request: Request, exc: StarletteHTTPException) -> Response:
    """Log an HTTP error response at ERROR level, then return it.

    Parameters
    ----------
    request : Request
        The request that failed.
    exc : StarletteHTTPException
        The error, such as a 404.

    Returns
    -------
    Response
        FastAPI's usual error response.
    """
    response = await http_exception_handler(request, exc)
    _log_error(response, exc)
    return response


@app.exception_handler(RequestValidationError)
async def log_validation_error(
    request: Request, exc: RequestValidationError
) -> Response:
    """Log a 422 response at ERROR level, then return it.

    Parameters
    ----------
    request : Request
        The request that failed validation.
    exc : RequestValidationError
        The validation errors.

    Returns
    -------
    Response
        FastAPI's usual 422 response.
    """
    response = await request_validation_exception_handler(request, exc)
    _log_error(response, exc)
    return response


@app.exception_handler(RuleError)
async def log_rule_error(request: Request, exc: RuleError) -> Response:
    """Answer a request the rules refuse, and log it at ERROR level.

    Parameters
    ----------
    request : Request
        The refused request.
    exc : RuleError
        The refusal, with its status code and reason.

    Returns
    -------
    Response
        A JSON response with the reason as its ``detail``.
    """
    response = JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    _log_error(response, exc)
    return response


def _log_error(response: Response, exc: Exception) -> None:
    """Log an error response's body with the stack trace."""
    logger.error(
        "request.error status=%s body=%s",
        response.status_code,
        bytes(response.body).decode(),
        exc_info=exc,
    )


@app.get("/api/health", operation_id="health")
def health() -> Health:
    """Check that the backend is running."""
    return Health(status="ok")


for router in ROUTERS:
    app.include_router(router)
