"""The UnderCover Agent: it works one claim through the backend's API."""

import itertools
import json
import logging
import os
import time
from collections.abc import Iterator
from typing import Any, Literal
from urllib.parse import quote, urlencode

import httpx
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ToolRetryMiddleware,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool, tool
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

load_dotenv(override=True)

logger = logging.getLogger("undercover.agent")

BACKEND_URL = "http://localhost:8000"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
# Enough backoff (0.5s doubling to 8s, about 42 to 55s in all) to ride out
# OpenRouter's per-minute rate limits.
MODEL_RETRIES = 10
MODEL_TIMEOUT = 60
# A claim takes about 10 model calls; one that takes 30 is going round in circles.
MODEL_CALL_LIMIT = 30
TOOL_RETRIES = 2
TOOL_RETRY_DELAY = 1.0
RESULT_LIMIT = 500

Document = Literal["policy_wording", "claims_manual"]


class ClaimUnavailableError(Exception):
    """The claim can't be worked, because it isn't waiting or doesn't exist."""


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend.

    Returns
    -------
    httpx.Client
        A client for the backend at ``BACKEND_URL``.
    """
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


def model() -> ChatOpenAI:
    """Return the model named in ``MODEL_NAME``, or DeepSeek V4.1 Flash by default.

    Returns
    -------
    ChatOpenAI
        The model on OpenRouter. The default model has low reasoning effort, and
        OpenRouter sends it only to providers that support every parameter sent.
        A call times out after ``MODEL_TIMEOUT`` seconds, and a refused, failed or
        timed-out call is retried up to ``MODEL_RETRIES`` times.
    """
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
        extra_body=None if name else {"provider": {"require_parameters": True}},
        timeout=MODEL_TIMEOUT,
        max_retries=MODEL_RETRIES,
    )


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


class Api:
    """The backend's API, as one run of the agent calls it.

    Each call is logged, and carries a request ID made from the run's thread ID,
    so the backend's log lines for a run can be found by its thread ID.

    Parameters
    ----------
    thread_id : str
        The run's ID.
    """

    def __init__(self, thread_id: str) -> None:
        self.thread_id = thread_id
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
        request_id = f"{self.thread_id}-{next(self.calls)}"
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
        return f"Refused with HTTP {response.status_code}: {response.text}"
    return response.text


def claim_tools(api: Api, claim_id: str) -> list[BaseTool]:
    """Build the claim agent's tools, each a thin wrapper around one API operation.

    The tools that act on a claim act on this one, so the agent can't act on
    another. There is no tool for signing off or confirming a payment: those are
    the handlers' actions. The policy wording and the claims manual are read a
    section at a time, never whole.

    Parameters
    ----------
    api : Api
        The backend's API for this run.
    claim_id : str
        The claim the agent works.

    Returns
    -------
    list[BaseTool]
        The eight tools.
    """
    path = f"/api/claims/{segment(claim_id)}"

    @tool
    def get_claim() -> str:
        """Get your claim in full: the customer's story, the items and the documents."""
        return answer(api.call("GET", path))

    @tool
    def get_policy(policy_id: str) -> str:
        """Get a policy: its plan's limits and deductible, add-ons, dates, travelers."""
        return answer(api.call("GET", f"/api/policies/{segment(policy_id)}"))

    @tool
    def get_claim_history(customer_id: str) -> str:
        """Get a customer's previous claims."""
        history = f"/api/customers/{segment(customer_id)}/history"
        return answer(api.call("GET", history))

    @tool
    def list_sections(document: Document) -> str:
        """List the numbered sections of the policy wording or the claims manual."""
        return answer(api.call("GET", f"/api/documents/{document}/sections"))

    @tool
    def read_section(document: Document, section: int) -> str:
        """Read one numbered section of the policy wording or the claims manual."""
        found = f"/api/documents/{document}/sections/{section}"
        return answer(api.call("GET", found))

    @tool
    def search_documents(query: str) -> str:
        """Find the sections of the policy wording and the claims manual that
        mention a word or phrase, with the lines that do. Use a short word or
        phrase, such as "monkey" or "police report"."""
        found = f"/api/documents/search?{urlencode({'query': query})}"
        return answer(api.call("GET", found))

    @tool
    def record_decision(
        decision: Literal["approve", "decline", "refer"],
        payout: float,
        reason: str,
        policy_section: str,
    ) -> str:
        """Record your decision on your claim.

        payout is in US dollars: the amount to pay if you approve, 0 if you decline
        or refer. reason is two or three sentences. policy_section is the one
        section the decision rests on, written as its heading: a section of the
        policy wording, such as "3. Trip Delay", or of the claims manual, such as
        "Claims manual 9. Repeat claims".
        """
        body = {
            "decision": decision,
            "payout": payout,
            "reason": reason,
            "policy_section": policy_section,
        }
        return answer(api.call("POST", f"{path}/decision", body))

    @tool
    def pay_claim(amount: float) -> str:
        """Pay your approved claim. amount is the approved payout in US dollars."""
        return answer(api.call("POST", f"{path}/payments", {"amount": amount}))

    return [
        get_claim,
        get_policy,
        get_claim_history,
        list_sections,
        read_section,
        search_documents,
        record_decision,
        pay_claim,
    ]


def steps_of(message: BaseMessage) -> list[tuple[str, str]]:
    """Turn one message from the agent's run into the steps the dashboard shows.

    Parameters
    ----------
    message : BaseMessage
        A message the model wrote, or a tool's result.

    Returns
    -------
    list[tuple[str, str]]
        Each step's kind and detail: the model's words as a ``reply``, each tool
        call with its inputs, each section it read as a ``read`` naming the
        section, and each other tool result, shortened.
    """
    if isinstance(message, ToolMessage):
        if message.name == "read_section" and _found(message):
            section = json.loads(message.text)
            return [("read", f"{section['title']} {section['heading']}")]
        result = f"{message.name}: {message.text}"
        if len(result) > RESULT_LIMIT:
            result = result[:RESULT_LIMIT] + " ..."
        return [("tool_result", result)]
    if isinstance(message, AIMessage):
        steps = [("reply", message.text)] if message.text else []
        steps += [
            ("tool_call", f"{call['name']} {json.dumps(call['args'])}")
            for call in message.tool_calls
        ]
        return steps
    return []


def failure(error: BaseException) -> str:
    """Say what stopped a run, naming the error or the interruption.

    Parameters
    ----------
    error : BaseException
        What stopped the run: an error, or an interruption such as Ctrl-C.

    Returns
    -------
    str
        The reason, for a failed run or a run's summary.

    Examples
    --------
    >>> failure(RuntimeError("The model is unavailable"))
    'The run failed with RuntimeError: The model is unavailable'
    >>> failure(KeyboardInterrupt())
    'The run was stopped by KeyboardInterrupt'
    """
    name = type(error).__name__
    if not isinstance(error, Exception):
        return f"The run was stopped by {name}"
    return f"The run failed with {name}: {error}"


def released(reason: str, status: str) -> str:
    """Say why a run failed and where that leaves its claim.

    Parameters
    ----------
    reason : str
        Why the run failed.
    status : str
        The claim's status after its release: ``waiting`` or ``left_for_handler``.

    Returns
    -------
    str
        The note recorded on the claim.

    Examples
    --------
    >>> released("The run ended without a decision", "waiting")
    'The run ended without a decision. The claim is back in the queue.'
    """
    if status == "left_for_handler":
        return f"{reason}. The claim has failed twice, so it is left for a handler."
    return f"{reason}. The claim is back in the queue."


def report(claim: dict[str, Any]) -> str:
    """Describe where a claim stands after its run, in one line.

    Parameters
    ----------
    claim : dict[str, Any]
        The claim in full, as the backend's ``get_claim`` returns it.

    Returns
    -------
    str
        The claim ID and its status, then its decision, payout and payment, or
        why its latest run failed and what happens to it next.

    Examples
    --------
    >>> report({
    ...     "claim_id": "CLM-1001",
    ...     "status": "decided",
    ...     "decision": {"decision": "approve", "payout": 420.0},
    ...     "payment_state": "paid",
    ... })
    'CLM-1001  decided  approve $420.00  paid'
    """
    line = f"{claim['claim_id']}  {claim['status']}"
    decision = claim["decision"]
    if decision is None:
        failed = claim["failed_runs"]
        reason = failed[-1]["reason"] if failed else "No decision"
        if claim["status"] == "left_for_handler":
            return f"{line}  {reason}. It has failed twice, so it is left for a handler"
        return f"{line}  {reason}. It is back in the queue for one more try"
    line = f"{line}  {decision['decision']}"
    if decision["decision"] == "approve":
        payment = claim["payment_state"] or "not paid"
        line = f"{line} ${decision['payout']:,.2f}  {payment}"
    return line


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


def harness() -> list[AgentMiddleware[Any, Any, Any]]:
    """Build the middleware that puts the claim agent's problems right.

    Returns
    -------
    list[AgentMiddleware[Any, Any, Any]]
        A retry of a call to the backend that fails, from ``tool_retry()``; and a
        stop after ``MODEL_CALL_LIMIT`` model calls, which ends the run without
        a decision.
    """
    return [
        tool_retry(),
        ModelCallLimitMiddleware(run_limit=MODEL_CALL_LIMIT, exit_behavior="end"),
    ]


def run(
    claim_id: str, thread_id: str, llm: BaseChatModel | None = None
) -> dict[str, Any]:
    """Work one claim: start it, let the agent decide it, and record every step.

    The agent starts with only its instructions and the claim's ID. Its harness
    retries a failed call to the backend twice, and stops it after
    ``MODEL_CALL_LIMIT`` model calls. If the run ends without a decision, or
    fails, the backend records the failed run and releases the claim: back to the
    queue after its first failed run, or left for a handler after its second.
    An interruption such as Ctrl-C counts as a failed run, and still stops the
    program. Either way, its last step is a note saying the run ended, which
    tells the dashboard to stop refreshing the claim.

    Parameters
    ----------
    claim_id : str
        The claim to work, such as ``CLM-1001``.
    thread_id : str
        This run's ID, stored with each step.
    llm : BaseChatModel or None
        The model to use. None means the model from ``model()``; tests pass a stub.

    Returns
    -------
    dict[str, Any]
        The claim in full, as it stands at the end of the run.

    Raises
    ------
    ClaimUnavailableError
        If the claim isn't waiting, or there is no such claim.
    """
    start = time.perf_counter()
    logger.info("agent.run.start claim_id=%s thread_id=%s", claim_id, thread_id)
    api = Api(thread_id)
    path = f"/api/claims/{segment(claim_id)}"
    started = api.call("POST", f"{path}/start")
    if started.is_client_error:
        raise ClaimUnavailableError(started.json()["detail"])
    reason = "The run ended without a decision"
    try:
        instructions = api.call("GET", "/api/instructions").json()["claim"]
        agent = create_agent(
            llm or model(),
            tools=claim_tools(api, claim_id),
            system_prompt=instructions,
            middleware=harness(),
        )
        _record(api, claim_id, "note", f"Run {thread_id} started")
        for kind, detail in _steps(agent, claim_id, thread_id):
            _record(api, claim_id, kind, detail)
    except BaseException as error:
        # Ctrl-C too, so the failed run says what stopped it.
        reason = failure(error)
        raise
    finally:
        claim = api.call("GET", path).json()
        if claim["status"] == "in_progress":
            body = {"thread_id": thread_id, "reason": reason}
            claim = api.call("POST", f"{path}/release", body).json()
            _record(api, claim_id, "note", released(reason, claim["status"]))
        _record(api, claim_id, "note", f"Run {thread_id} ended")
    logger.info(
        "agent.run.end claim_id=%s thread_id=%s status=%s decision=%s duration_ms=%.1f",
        claim_id,
        thread_id,
        claim["status"],
        (claim["decision"] or {}).get("decision"),
        (time.perf_counter() - start) * 1000,
    )
    return claim


def _steps(agent: Any, claim_id: str, thread_id: str) -> Iterator[tuple[str, str]]:
    """Stream the agent's run on a claim, yielding each step as it happens."""
    for chunk in agent.stream(
        {"messages": [{"role": "user", "content": f"Work claim {claim_id}."}]},
        config={"configurable": {"thread_id": thread_id}},
        stream_mode="updates",
    ):
        for update in chunk.values():
            for message in (update or {}).get("messages", []):
                yield from steps_of(message)


def _found(message: ToolMessage) -> bool:
    """Whether a tool's result is a successful answer, not an error or a refusal."""
    return message.status == "success" and not message.text.startswith("Refused")


def _record(api: Api, claim_id: str, kind: str, detail: str) -> None:
    """Record one step of the run on the claim."""
    body = {"thread_id": api.thread_id, "kind": kind, "detail": detail}
    api.call("POST", f"/api/claims/{segment(claim_id)}/steps", body)
