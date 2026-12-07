"""The claim agent: it works one claim through the backend's API."""

import json
import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware
from langchain.agents.middleware.types import (
    AgentState,
    InputAgentState,
    OutputAgentState,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool, tool
from langgraph.graph.state import CompiledStateGraph

from agent.api import (
    IN_PROGRESS,
    NOTE,
    READ,
    REFUSAL,
    REPLY,
    TOOL_CALL,
    TOOL_RESULT,
    Api,
    Claim,
    DecisionKind,
    DocumentName,
    StepKind,
    answer,
    new_id,
    segment,
    tool_retry,
)
from agent.llm import model
from agent.report import (
    NO_DECISION,
    closing_note,
    failure,
    not_worked,
    opening_note,
    released,
    report,
)

logger = logging.getLogger("undercover.agent.claim")

# A claim takes about 10 model calls; one that takes 30 is going round in circles.
MODEL_CALL_LIMIT = 30
# The most characters of a tool's result kept in its step.
RESULT_LIMIT = 500

# The claim agent, as create_agent builds it: no structured response, no context.
ClaimAgent = CompiledStateGraph[
    AgentState[None], None, InputAgentState, OutputAgentState[None]
]
Step = tuple[StepKind, str]


class ClaimUnavailableError(Exception):
    """The claim can't be worked, because it isn't waiting or doesn't exist."""


@dataclass(frozen=True)
class ClaimOutcome:
    """How one claim's run ended.

    Parameters
    ----------
    thread_id : str
        The run's thread ID.
    claim : Claim or None
        The claim as the run left it, or None if it couldn't be worked.
    report : str
        The claim's one-line report, from ``report()`` or ``not_worked()``.
    """

    thread_id: str
    claim: Claim | None
    report: str

    @property
    def decided(self) -> bool:
        """Whether the run decided the claim.

        Returns
        -------
        bool
            True if the claim has a decision.
        """
        return self.claim is not None and self.claim["decision"] is not None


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
    path = _claim_path(claim_id)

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
    def list_sections(document: DocumentName) -> str:
        """List the numbered sections of the policy wording or the claims manual."""
        return answer(api.call("GET", f"/api/documents/{document}/sections"))

    @tool
    def read_section(document: DocumentName, section: int) -> str:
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
        decision: DecisionKind,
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


def steps_of(message: BaseMessage) -> list[Step]:
    """Turn one message from the agent's run into the steps the dashboard shows.

    Parameters
    ----------
    message : BaseMessage
        A message the model wrote, or a tool's result.

    Returns
    -------
    list[tuple[StepKind, str]]
        Each step's kind and detail: the model's words as a ``reply``, each tool
        call with its inputs, each section it read as a ``read`` naming the
        section, and each other tool result, shortened.
    """
    if isinstance(message, ToolMessage):
        if message.name == "read_section" and _found(message):
            section = json.loads(message.text)
            return [(READ, f"{section['title']} {section['heading']}")]
        result = f"{message.name}: {message.text}"
        if len(result) > RESULT_LIMIT:
            result = result[:RESULT_LIMIT] + " ..."
        return [(TOOL_RESULT, result)]
    if isinstance(message, AIMessage):
        steps: list[Step] = []
        if message.text:
            steps.append((REPLY, message.text))
        steps.extend(
            (TOOL_CALL, f"{call['name']} {json.dumps(call['args'])}")
            for call in message.tool_calls
        )
        return steps
    return []


def claim_middleware() -> list[AgentMiddleware[Any, Any, Any]]:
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


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> Claim:
    """Work one claim: start it, let the agent decide it, and record every step.

    The agent starts with only its instructions and the claim's ID. Its middleware
    retries a failed call to the backend twice, and stops it after
    ``MODEL_CALL_LIMIT`` model calls. If the run ends without a decision, or
    fails, the backend records the failed run and releases the claim: back to the
    queue after its first failed run, or left for a handler after its second. A
    failure is logged with its traceback, and the claim is returned as it stands.
    An interruption such as Ctrl-C counts as a failed run too, and still stops the
    program. However the run ends, its last step is the closing note, which tells
    the dashboard to stop refreshing the claim.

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
    Claim
        The claim as it stands at the end of the run.

    Raises
    ------
    ClaimUnavailableError
        If the claim isn't waiting, or there is no such claim.
    """
    start = time.perf_counter()
    logger.info("agent.run.start claim_id=%s thread_id=%s", claim_id, thread_id)
    api = Api(thread_id)
    started = api.call("POST", f"{_claim_path(claim_id)}/start")
    if started.is_client_error:
        raise ClaimUnavailableError(started.json()["detail"])
    reason = NO_DECISION
    try:
        instructions = api.call("GET", "/api/instructions").json()["claim"]
        agent = create_agent(
            llm or model(),
            tools=claim_tools(api, claim_id),
            system_prompt=instructions,
            middleware=claim_middleware(),
        )
        _record(api, claim_id, NOTE, opening_note(thread_id))
        for kind, detail in _steps(agent, claim_id, thread_id):
            _record(api, claim_id, kind, detail)
    except Exception as error:
        # One claim's failure is recorded on the claim and ends its run, nothing more.
        reason = failure(error)
        logger.exception(
            "agent.run.failed claim_id=%s thread_id=%s", claim_id, thread_id
        )
    except BaseException as error:
        # Ctrl-C too, so the failed run says what stopped it; it still stops.
        reason = failure(error)
        raise
    finally:
        claim = _close(api, claim_id, reason)
    logger.info(
        "agent.run.end claim_id=%s thread_id=%s status=%s decision=%s duration_ms=%.1f",
        claim_id,
        thread_id,
        claim["status"],
        (claim["decision"] or {}).get("decision"),
        (time.perf_counter() - start) * 1000,
    )
    return claim


def work_one(claim_id: str, llm: BaseChatModel | None = None) -> ClaimOutcome:
    """Work one claim with a fresh claim agent, and report how it ended.

    The queue agent's ``work_claim`` and the command line both work claims
    through it.

    Parameters
    ----------
    claim_id : str
        The claim to work.
    llm : BaseChatModel or None
        The model to use. None means the model from ``model()``; tests pass a stub.

    Returns
    -------
    ClaimOutcome
        The run's thread ID, the claim as the run left it, and its one-line
        report. A claim that isn't waiting, or doesn't exist, is reported as not
        worked, with no claim.
    """
    thread_id = new_id(claim_id)
    try:
        claim = run(claim_id, thread_id, llm)
    except ClaimUnavailableError as error:
        return ClaimOutcome(thread_id, None, not_worked(claim_id, str(error)))
    return ClaimOutcome(thread_id, claim, report(claim))


def _steps(agent: ClaimAgent, claim_id: str, thread_id: str) -> Iterator[Step]:
    """Stream the agent's run on a claim, yielding each step as it happens."""
    for chunk in agent.stream(
        {"messages": [{"role": "user", "content": f"Work claim {claim_id}."}]},
        config={"configurable": {"thread_id": thread_id}},
        stream_mode="updates",
    ):
        for update in chunk.values():
            for message in (update or {}).get("messages", []):
                yield from steps_of(message)


def _close(api: Api, claim_id: str, reason: str) -> Claim:
    """Release the claim if the run left it in progress, then add the closing note."""
    path = _claim_path(claim_id)
    claim: Claim = api.call("GET", path).json()
    if claim["status"] == IN_PROGRESS:
        body = {"thread_id": api.trace_id, "reason": reason}
        claim = api.call("POST", f"{path}/release", body).json()
        _record(api, claim_id, NOTE, released(reason, claim))
    _record(api, claim_id, NOTE, closing_note(api.trace_id))
    return claim


def _found(message: ToolMessage) -> bool:
    """Whether a tool's result is a successful answer, not an error or a refusal."""
    return message.status == "success" and not message.text.startswith(REFUSAL)


def _record(api: Api, claim_id: str, kind: StepKind, detail: str) -> None:
    """Record one step of the run on the claim."""
    body = {"thread_id": api.trace_id, "kind": kind, "detail": detail}
    api.call("POST", f"{_claim_path(claim_id)}/steps", body)


def _claim_path(claim_id: str) -> str:
    """The path of a claim in the API."""
    return f"/api/claims/{segment(claim_id)}"
