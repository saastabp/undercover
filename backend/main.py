"""The UnderCover backend."""

import json
import logging
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, model_validator
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.routing import Match

from backend import claims, logs
from backend.db import DATA_DIR, cents, connect, init_db, setting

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

Money = Annotated[Decimal, Field(ge=0, decimal_places=2)]


class StepIn(BaseModel):
    """One step the agent took on a claim."""

    thread_id: str = Field(min_length=1, description="The run the step belongs to.")
    kind: Literal["tool_call", "tool_result", "reply", "note"] = Field(
        description="What sort of step it is."
    )
    detail: str = Field(min_length=1, description="What happened.")


class DecisionIn(BaseModel):
    """A decision on a claim: approve with a payout, or decline or refer with none."""

    decision: Literal["approve", "decline", "refer"]
    payout: Money = Field(description="US dollars; above 0 to approve, else 0.")
    reason: str = Field(min_length=1, description="Two or three sentences.")
    policy_section: str = Field(
        min_length=1, description="The relevant section of the policy wording."
    )

    @model_validator(mode="after")
    def payout_fits_decision(self) -> Self:
        """Check that an approval pays something and nothing else does.

        Returns
        -------
        Self
            The decision, unchanged.

        Raises
        ------
        ValueError
            If the payout doesn't fit the decision.
        """
        if self.decision == "approve" and self.payout == 0:
            raise ValueError("An approval needs a payout above 0")
        if self.decision != "approve" and self.payout != 0:
            raise ValueError("A decline or a referral has a payout of 0")
        return self


class PaymentIn(BaseModel):
    """A payment of an approved claim."""

    amount: Money = Field(gt=0, description="US dollars: the approved payout.")


class SignOffIn(BaseModel):
    """A handler's sign-off of an approval over the payout approval limit."""

    handler_id: str = Field(description="The handler signing off, such as HND-01.")


class ConfirmPaymentIn(BaseModel):
    """A handler's confirmation of the payment of a signed-off claim."""

    handler_id: str = Field(description="The handler confirming, such as HND-02.")
    amount: Money = Field(gt=0, description="US dollars: the approved payout.")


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


@app.exception_handler(claims.ClaimError)
async def log_claim_error(request: Request, exc: claims.ClaimError) -> Response:
    """Answer a request the claim rules refuse, and log it at ERROR level.

    Parameters
    ----------
    request : Request
        The refused request.
    exc : claims.ClaimError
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
    """Log an error response's body with the request ID and the stack trace."""
    logger.error(
        "request.error request_id=%s status=%s body=%s",
        logs.request_id.get(),
        response.status_code,
        bytes(response.body).decode(),
        exc_info=exc,
    )


def _claim(db: sqlite3.Connection, claim_id: str) -> dict[str, Any]:
    """Get a claim in full, or raise a 404."""
    claim = claims.get_claim(db, claim_id)
    if claim is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found")
    return claim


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
    return _claim(db, claim_id)


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, db: Db) -> dict[str, Any]:
    """Start work on a waiting claim."""
    claims.start_claim(db, claim_id)
    return _claim(db, claim_id)


@app.post("/api/claims/{claim_id}/release", operation_id="release_claim")
def release_claim(claim_id: str, db: Db) -> dict[str, Any]:
    """Return a claim in progress to the queue, without a decision."""
    claims.release_claim(db, claim_id)
    return _claim(db, claim_id)


@app.post("/api/claims/{claim_id}/steps", operation_id="record_step")
def record_step(claim_id: str, step: StepIn, db: Db) -> dict[str, Any]:
    """Record one step the agent took on a claim."""
    return claims.record_step(db, claim_id, step.thread_id, step.kind, step.detail)


@app.get("/api/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, db: Db) -> list[dict[str, Any]]:
    """List the steps the agent took on a claim, oldest first."""
    return claims.list_steps(db, claim_id)


@app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, body: DecisionIn, db: Db) -> dict[str, Any]:
    """Record a decision on a claim in progress; large approvals wait for sign-off."""
    decision = claims.Decision(
        body.decision, cents(body.payout), body.reason, body.policy_section
    )
    claims.record_decision(db, claim_id, decision)
    return _claim(db, claim_id)


@app.post("/api/claims/{claim_id}/payments", operation_id="pay_claim")
def pay_claim(claim_id: str, body: PaymentIn, db: Db) -> dict[str, Any]:
    """Pay an approved claim within the payout approval limit."""
    claims.pay_claim(db, claim_id, cents(body.amount))
    return _claim(db, claim_id)


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off")
def sign_off(claim_id: str, body: SignOffIn, db: Db) -> dict[str, Any]:
    """Sign off an approval over the payout approval limit, without paying it."""
    claims.sign_off(db, claim_id, body.handler_id)
    return _claim(db, claim_id)


@app.post("/api/claims/{claim_id}/confirm-payment", operation_id="confirm_payment")
def confirm_payment(claim_id: str, body: ConfirmPaymentIn, db: Db) -> dict[str, Any]:
    """Pay a signed-off claim, as the handler who confirms the payment."""
    claims.confirm_payment(db, claim_id, body.handler_id, cents(body.amount))
    return _claim(db, claim_id)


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
