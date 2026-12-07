"""The UnderCover backend."""

import json
import logging
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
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

from backend import claims, documents, logs, runs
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


class ReleaseIn(BaseModel):
    """A failed run on a claim, which releases the claim."""

    thread_id: str = Field(min_length=1, description="The run that failed.")
    reason: str = Field(min_length=1, description="Why it failed.")


class RunIn(BaseModel):
    """A run of the queue agent, capped at a number of claims."""

    run_id: str = Field(min_length=1, description="The run's ID.")
    cap: int = Field(ge=1, description="The most claims the run may start.")


class TodoIn(BaseModel):
    """One item on a run's to-do list."""

    content: str = Field(min_length=1, description="What is to be done.")
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


class TodosIn(BaseModel):
    """A run's whole to-do list, in order."""

    todos: list[TodoIn]


class EndRunIn(BaseModel):
    """The end of a run, with its summary for the handlers."""

    summary: str = Field(min_length=1, description="The summary for the handlers.")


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
def release_claim(claim_id: str, body: ReleaseIn, db: Db) -> dict[str, Any]:
    """Record a failed run; the claim is queued again, or left for a handler."""
    claims.release_claim(db, claim_id, body.thread_id, body.reason)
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


@app.get("/api/documents/search", operation_id="search_documents")
def search_documents(
    query: Annotated[str, Query(min_length=2, description="A word or phrase.")],
) -> list[dict[str, Any]]:
    """Find the sections of the wording and the manual that mention a phrase."""
    return documents.search(query)


@app.get("/api/documents/{document}/sections", operation_id="list_sections")
def list_sections(document: str) -> list[dict[str, Any]]:
    """List the sections of the policy wording or the claims manual."""
    return [
        {"section": found.section, "heading": found.heading}
        for found in _sections(document)
    ]


@app.get("/api/documents/{document}/sections/{section}", operation_id="read_section")
def read_section(document: str, section: int) -> dict[str, Any]:
    """Read one section of the policy wording or the claims manual."""
    for found in _sections(document):
        if found.section == section:
            return asdict(found)
    raise _not_found("Section", f"{section} of {document}")


@app.post("/api/runs", operation_id="start_run")
def start_run(body: RunIn, db: Db) -> dict[str, Any]:
    """Start a run of the queue agent, capped at a number of claims."""
    runs.start_run(db, body.run_id, body.cap)
    return _run(db, body.run_id)


@app.put("/api/runs/{run_id}/todos", operation_id="write_todos")
def write_todos(run_id: str, body: TodosIn, db: Db) -> dict[str, Any]:
    """Replace a running run's to-do list."""
    runs.write_todos(db, run_id, [(todo.content, todo.status) for todo in body.todos])
    return _run(db, run_id)


@app.post("/api/runs/{run_id}/end", operation_id="end_run")
def end_run(run_id: str, body: EndRunIn, db: Db) -> dict[str, Any]:
    """End a run with its summary for the handlers."""
    runs.end_run(db, run_id, body.summary)
    return _run(db, run_id)


@app.get("/api/runs/current", operation_id="get_current_run")
def get_current_run(db: Db) -> dict[str, Any] | None:
    """Get the latest run started, with its to-do list, or null before any run."""
    return runs.current_run(db)


def _sections(document: str) -> list[documents.Section]:
    """Split a document into its sections, or raise a 404."""
    if document not in documents.DOCUMENTS:
        raise _not_found("Document", document)
    return documents.sections(document)


def _run(db: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    """Get a run with its to-do list, or raise a 404."""
    run = runs.get_run(db, run_id)
    if run is None:
        raise _not_found("Run", run_id)
    return run
