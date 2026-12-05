"""The UnderCover backend."""

import json
import logging
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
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

from backend import claims
from backend.db import DATA_DIR, connect, init_db, setting

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
)
logger = logging.getLogger("undercover.backend")

INSTRUCTIONS = Path(__file__).parent / "instructions.md"
POLICY_WORDING = DATA_DIR / "policy_wording.md"
INTERNAL_ERROR = {"detail": "Internal server error"}
HANDLERS_SQL = """
SELECT handler_id, name, role, can_approve_over_limit
FROM handlers
ORDER BY handler_id
"""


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
    for route in request.app.routes:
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
    returned in the same header. An unhandled error is logged with its stack trace
    and answered with a 500.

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
    request.state.request_id = request_id
    operation, params = route_of(request)
    logger.info(
        "request.start request_id=%s operation=%s method=%s params=%s",
        request_id,
        operation,
        request.method,
        params,
    )
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "request.error request_id=%s operation=%s status=500 body=%s",
            request_id,
            operation,
            json.dumps(INTERNAL_ERROR),
        )
        response = JSONResponse(INTERNAL_ERROR, status_code=500)
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "request.end request_id=%s operation=%s status=%s duration_ms=%.1f",
        request_id,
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
        The error, such as a 404 or a 409.

    Returns
    -------
    Response
        FastAPI's usual error response.
    """
    response = await http_exception_handler(request, exc)
    _log_error(request, response, exc)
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
    _log_error(request, response, exc)
    return response


def _log_error(request: Request, response: Response, exc: Exception) -> None:
    """Log an error response's body with the request ID and the stack trace."""
    logger.error(
        "request.error request_id=%s status=%s body=%s",
        request.state.request_id,
        response.status_code,
        bytes(response.body).decode(),
        exc_info=exc,
    )


def _not_found(kind: str, key: str) -> HTTPException:
    """Build the 404 error for a missing record."""
    return HTTPException(status_code=404, detail=f"{kind} {key} not found")


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/claims", operation_id="list_claims")
def list_claims(db: Db) -> list[dict[str, Any]]:
    """List the claims queue, oldest first."""
    return claims.list_claims(db)


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, db: Db) -> dict[str, Any]:
    """Get a claim in full, with its decision, sign-off and payment."""
    claim = claims.get_claim(db, claim_id)
    if claim is None:
        raise _not_found("Claim", claim_id)
    return claim


@app.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, db: Db) -> dict[str, Any]:
    """Get a policy with its plan's limits and its add-ons."""
    row = db.execute(
        "SELECT data FROM policies WHERE policy_id = ?", (policy_id,)
    ).fetchone()
    if row is None:
        raise _not_found("Policy", policy_id)
    policy = json.loads(row["data"])
    plan = db.execute(
        "SELECT data FROM plans WHERE plan = ?", (policy["plan"],)
    ).fetchone()
    add_ons = [json.loads(r["data"]) for r in db.execute("SELECT data FROM add_ons")]
    return {
        **policy,
        "plan_limits": json.loads(plan["data"]),
        "add_on_details": [a for a in add_ons if a["add_on"] in policy["add_ons"]],
        "deductible_applies_to": setting(db, "deductible_applies_to"),
    }


@app.get("/api/customers/{customer_id}/history", operation_id="get_claim_history")
def get_claim_history(customer_id: str, db: Db) -> dict[str, Any]:
    """Get a customer's previous claims, without their personal details."""
    row = db.execute(
        "SELECT data FROM customers WHERE customer_id = ?", (customer_id,)
    ).fetchone()
    if row is None:
        raise _not_found("Customer", customer_id)
    previous_claims = json.loads(row["data"])["previous_claims"]
    return {"customer_id": customer_id, "previous_claims": previous_claims}


@app.get("/api/policy-wording", operation_id="get_policy_wording")
def get_policy_wording() -> dict[str, str]:
    """Get the policy wording, the contract with the customer."""
    return {"text": POLICY_WORDING.read_text()}


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> dict[str, str]:
    """Get the UnderCover Agent's instructions."""
    return {"text": INSTRUCTIONS.read_text()}


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(db: Db) -> list[dict[str, Any]]:
    """List the claims handlers."""
    return [
        {**dict(row), "can_approve_over_limit": bool(row["can_approve_over_limit"])}
        for row in db.execute(HANDLERS_SQL)
    ]
