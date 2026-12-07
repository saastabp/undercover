"""The agent's view of the backend: its client, its names and the records it reads.

The agent reaches the backend only through its API, so it can't import the
backend's code. It keeps its own copies of the backend's names here, and
``agent/tests/test_contract.py`` checks each copy against ``backend/schemas.py``.
"""

import itertools
import logging
import os
import time
import uuid
from typing import Any, Literal, TypedDict
from urllib.parse import quote

import httpx
from langchain.agents.middleware import ToolRetryMiddleware

logger = logging.getLogger("undercover.agent.api")

# The dashboard's proxy reads the same variable, with the same default.
API_URL_VARIABLE = "UNDERCOVER_API_URL"
DEFAULT_API_URL = "http://127.0.0.1:8000"
# Seconds to wait for the backend to answer one call.
BACKEND_TIMEOUT = 30
TOOL_RETRIES = 2
TOOL_RETRY_DELAY = 1.0
# The random part of a run ID or a thread ID, in hex digits.
ID_LENGTH = 8
# How a tool's result starts when the backend refuses the call.
REFUSAL = "Refused with HTTP"

ClaimStatus = Literal[
    "waiting", "in_progress", "waiting_for_signoff", "decided", "left_for_handler"
]
DecisionKind = Literal["approve", "decline", "refer"]
PaymentState = Literal["paid", "to_confirm"]
StepKind = Literal["tool_call", "tool_result", "read", "reply", "note"]
TodoStatus = Literal["to_do", "in_progress", "done", "left_for_handler"]
DocumentName = Literal["policy_wording", "claims_manual"]

WAITING: ClaimStatus = "waiting"
IN_PROGRESS: ClaimStatus = "in_progress"
LEFT_FOR_HANDLER: ClaimStatus = "left_for_handler"
# A claim that ends a run in one of these states has a decision.
DECIDED_STATES: tuple[ClaimStatus, ...] = ("decided", "waiting_for_signoff")
APPROVE: DecisionKind = "approve"
TOOL_CALL: StepKind = "tool_call"
TOOL_RESULT: StepKind = "tool_result"
READ: StepKind = "read"
REPLY: StepKind = "reply"
NOTE: StepKind = "note"


class Decision(TypedDict):
    """The fields of a claim's decision that the agent reads."""

    decision: DecisionKind
    payout: float


class FailedRun(TypedDict):
    """The fields of a failed run that the agent reads."""

    reason: str


class Claim(TypedDict):
    """The fields of a claim in full that the agent reads, from ``get_claim``."""

    claim_id: str
    status: ClaimStatus
    decision: Decision | None
    payment_state: PaymentState | None
    failed_runs: list[FailedRun]


class ClaimSummary(TypedDict):
    """The fields of a claim in the queue that the agent reads, from ``list_claims``."""

    claim_id: str
    submitted_on: str
    claim_type: str
    amount_claimed: float
    status: ClaimStatus


def api_url() -> str:
    """Return the backend's URL: ``UNDERCOVER_API_URL``, or the local backend.

    Returns
    -------
    str
        The URL, such as ``http://127.0.0.1:8000``.
    """
    return os.getenv(API_URL_VARIABLE, DEFAULT_API_URL)


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend.

    Returns
    -------
    httpx.Client
        A client for the backend at ``api_url()``, which waits up to
        ``BACKEND_TIMEOUT`` seconds for each answer.
    """
    return httpx.Client(base_url=api_url(), timeout=BACKEND_TIMEOUT)


def segment(value: str) -> str:
    """Encode a value for one segment of a URL path.

    A slash or a question mark in an ID can't reach another operation.

    Parameters
    ----------
    value : str
        An ID, such as a claim ID.

    Returns
    -------
    str
        The value, percent-encoded.

    Examples
    --------
    >>> segment("CLM-1001/sign-off?x=1")
    'CLM-1001%2Fsign-off%3Fx%3D1'
    """
    return quote(value, safe="")


def new_id(prefix: str) -> str:
    """Make a new run ID or thread ID: the prefix, then eight random hex digits.

    Parameters
    ----------
    prefix : str
        What the ID is for, such as ``run`` or a claim ID.

    Returns
    -------
    str
        The ID, such as ``run-3f9a0c1e`` or ``CLM-1001-3f9a0c1e``.
    """
    return f"{prefix}-{uuid.uuid4().hex[:ID_LENGTH]}"


class Api:
    """The backend's API, as one run of an agent calls it.

    Each call is logged, and carries a request ID made from the run's trace ID,
    so the backend's log lines for a run can be found by it.

    Parameters
    ----------
    trace_id : str
        The run's ID: a claim run's thread ID, or a queue run's run ID.
    """

    def __init__(self, trace_id: str) -> None:
        self.trace_id = trace_id
        self.calls = itertools.count(1)

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> httpx.Response:
        """Call the backend and log the call.

        Parameters
        ----------
        method : str
            The HTTP method.
        path : str
            The path, such as ``/api/claims/CLM-1001``.
        body : dict[str, Any] or None
            The JSON body, if the operation takes one.

        Returns
        -------
        httpx.Response
            The response, which may be a refusal (4xx).

        Raises
        ------
        httpx.HTTPStatusError
            If the backend fails (5xx).
        """
        request_id = f"{self.trace_id}-{next(self.calls)}"
        start = time.perf_counter()
        with backend() as client:
            response = client.request(
                method, path, json=body, headers={"X-Request-ID": request_id}
            )
        logger.info(
            "backend.call request_id=%s method=%s path=%s status=%s latency_ms=%.1f",
            request_id,
            method,
            path,
            response.status_code,
            (time.perf_counter() - start) * 1000,
        )
        if response.is_server_error:
            response.raise_for_status()
        return response


def answer(response: httpx.Response) -> str:
    """Turn the backend's response into a tool result the model can read.

    A refusal is returned, not raised, so the model can see why and correct itself.

    Parameters
    ----------
    response : httpx.Response
        The backend's response.

    Returns
    -------
    str
        The response body, marked as a refusal if the backend refused the call.
    """
    if response.is_client_error:
        return f"{REFUSAL} {response.status_code}: {response.text}"
    return response.text


def list_claims(api: Api) -> list[ClaimSummary]:
    """List the claims queue, oldest first.

    Parameters
    ----------
    api : Api
        The backend's API for the run.

    Returns
    -------
    list[ClaimSummary]
        Every claim, whatever its status.
    """
    return api.call("GET", "/api/claims").json()


def waiting_claims(api: Api) -> list[ClaimSummary]:
    """List the waiting claims, oldest first, in the order of the backend's queue.

    Parameters
    ----------
    api : Api
        The backend's API for the run.

    Returns
    -------
    list[ClaimSummary]
        The claims waiting to be worked.
    """
    return [claim for claim in list_claims(api) if claim["status"] == WAITING]


def tool_retry(tools: list[str] | None = None) -> ToolRetryMiddleware:
    """Build the middleware that retries a tool whose call to the backend fails.

    Parameters
    ----------
    tools : list[str] or None
        The names of the tools to retry, or None for every tool.

    Returns
    -------
    ToolRetryMiddleware
        A retry of a call that fails with a network error or a 5xx, twice with
        backoff. If it still fails, the error is raised and the run fails.
    """
    return ToolRetryMiddleware(
        max_retries=TOOL_RETRIES,
        tools=list(tools) if tools else None,
        retry_on=(httpx.TransportError, httpx.HTTPStatusError),
        on_failure="error",
        initial_delay=TOOL_RETRY_DELAY,
    )
