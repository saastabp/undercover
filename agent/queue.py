"""The queue agent: it plans a run of the queue and hands each claim to an agent."""

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, AgentState, hook_config
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import BaseTool, tool
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from agent.main import (
    Api,
    ClaimUnavailableError,
    answer,
    failure,
    model,
    report,
    run,
    segment,
    tool_retry,
)

logger = logging.getLogger("undercover.agent")

# How many times the check for missed claims sends the queue agent back to work.
MAX_REMINDERS = 3
# A claim that ends a run in one of these states has a decision.
DECIDED = ("decided", "waiting_for_signoff")

ClaimModel = Callable[[str], BaseChatModel | None]
Reporter = Callable[[str], None]


class Todo(BaseModel):
    """One item on the run's to-do list."""

    content: str = Field(
        description="The claim ID, its type and the amount claimed, such as "
        '"CLM-1001: trip delay, $420.00 claimed".'
    )
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


@dataclass(frozen=True)
class QueueOutcome:
    """How a run of the queue ended.

    Parameters
    ----------
    summary : str
        The queue agent's summary for the handlers.
    started : list[str]
        The claims the run started, in the order it first started them.
    undecided : list[str]
        The claims the run started that ended it with no decision: back in the
        queue, or left for a handler.
    missed : list[str]
        The claims still waiting that the run should have worked: a claim it
        started that's back for its second try, or a claim within its cap.
    """

    summary: str
    started: list[str]
    undecided: list[str]
    missed: list[str]


@dataclass
class QueueRun:
    """One run of the queue: its cap, and the claims it has started.

    The queue tools and the check for missed claims share it, so the cap is
    enforced in code, not left to the model. Claims are worked one at a time,
    even when the model asks for several in one turn and their tool calls run
    at once, so the cap check sees every claim started before it.

    Parameters
    ----------
    api : Api
        The backend's API for this run.
    run_id : str
        The run's ID.
    cap : int
        The most distinct claims the run may start.
    claim_llm : Callable[[str], BaseChatModel or None]
        Gives the model for a claim's agent, from its claim ID. None means the
        model from ``model()``; tests give each claim its own stub.
    on_report : Callable[[str], None]
        Called with each claim's one-line report as it comes back.
    started : list[str]
        The claims the run has started.
    """

    api: Api
    run_id: str
    cap: int
    claim_llm: ClaimModel
    on_report: Reporter
    started: list[str] = field(default_factory=list)
    _one_at_a_time: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False, compare=False
    )

    def work(self, claim_id: str) -> str:
        """Work one claim with a fresh claim agent, and report how it ended.

        A claim started earlier in the run is tried again without counting
        against the cap. Any failure of the claim's run becomes its report, so
        one bad claim never stops the run. Claims are worked one at a time.

        Parameters
        ----------
        claim_id : str
            The claim to work.

        Returns
        -------
        str
            The claim's one-line report, built from its record.
        """
        with self._one_at_a_time:
            return self._work(claim_id)

    def _work(self, claim_id: str) -> str:
        """Work one claim, within the cap, and report how it ended."""
        if claim_id not in self.started and len(self.started) >= self.cap:
            logger.info(
                "queue.claim.refused run_id=%s claim_id=%s reason=cap cap=%s",
                self.run_id,
                claim_id,
                self.cap,
            )
            claims = "claim" if self.cap == 1 else "claims"
            reason = f"this run's cap of {self.cap} {claims} is reached"
            line = f"{claim_id}  not worked: {reason}"
            self.on_report(line)
            return line
        thread_id = f"{claim_id}-{uuid.uuid4().hex[:8]}"
        start = time.perf_counter()
        logger.info(
            "queue.claim.start run_id=%s claim_id=%s thread_id=%s",
            self.run_id,
            claim_id,
            thread_id,
        )
        try:
            claim = run(claim_id, thread_id, self.claim_llm(claim_id))
        except ClaimUnavailableError as error:
            line = f"{claim_id}  not worked: {error}"
        except Exception:
            # The runner has already released the claim, so the run goes on.
            logger.exception(
                "queue.claim.failed run_id=%s claim_id=%s thread_id=%s",
                self.run_id,
                claim_id,
                thread_id,
            )
            self._started(claim_id)
            line = report(self._claim(claim_id))
        else:
            self._started(claim_id)
            line = report(claim)
        logger.info(
            "queue.claim.end run_id=%s claim_id=%s thread_id=%s report=%r "
            "duration_ms=%.1f",
            self.run_id,
            claim_id,
            thread_id,
            line,
            (time.perf_counter() - start) * 1000,
        )
        self.on_report(line)
        return line

    def missed(self) -> list[str]:
        """List the waiting claims the run should still work.

        Returns
        -------
        list[str]
            The claims the run started that are back in the queue for a second
            try, then the oldest waiting claims that fit in the places left
            under the cap.
        """
        waiting = [
            claim["claim_id"] for claim in self._queue() if claim["status"] == "waiting"
        ]
        retries = [claim_id for claim_id in waiting if claim_id in self.started]
        places = max(self.cap - len(self.started), 0)
        fresh = [claim_id for claim_id in waiting if claim_id not in self.started]
        return retries + fresh[:places]

    def undecided(self) -> list[str]:
        """List the claims the run started that have no decision.

        Returns
        -------
        list[str]
            The claims back in the queue or left for a handler.
        """
        statuses = {claim["claim_id"]: claim["status"] for claim in self._queue()}
        return [
            claim_id for claim_id in self.started if statuses[claim_id] not in DECIDED
        ]

    def _started(self, claim_id: str) -> None:
        """Count a claim as started by this run, once."""
        if claim_id not in self.started:
            self.started.append(claim_id)

    def _claim(self, claim_id: str) -> dict[str, Any]:
        """Get a claim in full."""
        return self.api.call("GET", f"/api/claims/{segment(claim_id)}").json()

    def _queue(self) -> list[dict[str, Any]]:
        """Get the claims queue."""
        return self.api.call("GET", "/api/claims").json()


def queue_tools(queue: QueueRun) -> list[BaseTool]:
    """Build the queue agent's three tools.

    Parameters
    ----------
    queue : QueueRun
        The run the tools act on.

    Returns
    -------
    list[BaseTool]
        ``list_waiting_claims``, ``write_todos`` and ``work_claim``.
    """

    @tool
    def list_waiting_claims() -> str:
        """List the claims waiting to be worked, oldest first, with each one's ID,
        date submitted, type and amount claimed, such as "$2,440.00"."""
        waiting = [
            {
                "claim_id": claim["claim_id"],
                "submitted_on": claim["submitted_on"],
                "claim_type": claim["claim_type"],
                "amount_claimed": f"${claim['amount_claimed']:,.2f}",
            }
            for claim in queue.api.call("GET", "/api/claims").json()
            if claim["status"] == "waiting"
        ]
        return json.dumps(waiting)

    @tool
    def write_todos(todos: list[Todo]) -> str:
        """Replace this run's to-do list. Send every item, in order, each with its
        current status: to_do, in_progress, done or left_for_handler."""
        body = {"todos": [todo.model_dump() for todo in todos]}
        path = f"/api/runs/{segment(queue.run_id)}/todos"
        response = queue.api.call("PUT", path, body)
        if response.is_client_error:
            return answer(response)
        return "Saved the to-do list."

    @tool
    def work_claim(claim_id: str) -> str:
        """Hand one claim to a claim agent, which works it from a clean start, and
        get back its one-line report: the decision and payout, or what went wrong."""
        return queue.work(claim_id)

    return [list_waiting_claims, write_todos, work_claim]


class MissedClaimsCheck(AgentMiddleware[AgentState[Any], Any, Any]):
    """Send the queue agent back to work if it tries to finish with claims missed.

    The check runs after each model call that ends without a tool call, which
    means the agent is about to finish. It sends the agent back at most
    ``MAX_REMINDERS`` times, so a model that won't comply can't loop forever.

    Parameters
    ----------
    queue : QueueRun
        The run to check.
    """

    def __init__(self, queue: QueueRun) -> None:
        super().__init__()
        self.queue = queue
        self.reminders = 0

    @hook_config(can_jump_to=["model"])
    def after_model(
        self, state: AgentState[Any], runtime: Runtime[Any]
    ) -> dict[str, Any] | None:
        """Check for missed claims when the agent is about to finish.

        Parameters
        ----------
        state : AgentState
            The agent's state, ending with the model's latest message.
        runtime : Runtime
            The agent's runtime. Unused.

        Returns
        -------
        dict[str, Any] or None
            A reminder naming the missed claims, and a jump back to the model;
            or None to let the agent finish.
        """
        last = state["messages"][-1]
        if not isinstance(last, AIMessage) or last.tool_calls:
            return None
        if self.reminders >= MAX_REMINDERS:
            return None
        missed = self.queue.missed()
        if not missed:
            return None
        self.reminders += 1
        logger.info(
            "queue.reminder run_id=%s reminder=%s missed=%s",
            self.queue.run_id,
            self.reminders,
            ",".join(missed),
        )
        reminder = (
            f"Not finished yet. These claims are still waiting within this run's cap: "
            f"{', '.join(missed)}. A claim you started that is back in the queue gets "
            "one more try. Work each with work_claim, keep the to-do list up to date, "
            "then finish with your summary."
        )
        return {"messages": [HumanMessage(content=reminder)], "jump_to": "model"}


def run_queue(
    run_id: str,
    cap: int,
    llm: BaseChatModel | None = None,
    claim_llm: ClaimModel | None = None,
    on_report: Reporter | None = None,
) -> QueueOutcome:
    """Run the queue agent: plan the run, work up to ``cap`` claims, then summarize.

    The run is recorded in the backend, with its to-do list and, at the end, its
    summary. If the queue agent fails, or is interrupted, the run still ends,
    with what stopped it as its summary.

    Parameters
    ----------
    run_id : str
        The run's ID.
    cap : int
        The most distinct claims the run may start.
    llm : BaseChatModel or None
        The queue agent's model. None means the model from ``model()``; tests
        pass a stub.
    claim_llm : Callable[[str], BaseChatModel or None] or None
        Gives the model for a claim's agent, from its claim ID. None means each
        claim agent uses the model from ``model()``.
    on_report : Callable[[str], None] or None
        Called with each claim's one-line report as it comes back.

    Returns
    -------
    QueueOutcome
        The summary, and the claims the run started, left undecided and missed.

    Raises
    ------
    httpx.HTTPStatusError
        If the backend refuses to start the run.
    """
    start = time.perf_counter()
    logger.info("queue.run.start run_id=%s cap=%s", run_id, cap)
    api = Api(run_id)
    queue = QueueRun(
        api,
        run_id,
        cap,
        claim_llm or (lambda claim_id: None),
        on_report or (lambda line: None),
    )
    api.call("POST", "/api/runs", {"run_id": run_id, "cap": cap}).raise_for_status()
    summary = "The queue agent finished without a summary."
    try:
        agent = create_agent(
            llm or model(),
            tools=queue_tools(queue),
            system_prompt=api.call("GET", "/api/instructions").json()["queue"],
            middleware=[
                MissedClaimsCheck(queue),
                tool_retry(["list_waiting_claims", "write_todos"]),
            ],
        )
        start_message = f"Work the claims queue. This run's cap is {cap} claims."
        result = agent.invoke(
            {"messages": [{"role": "user", "content": start_message}]},
            config={"configurable": {"thread_id": run_id}},
        )
        summary = result["messages"][-1].text or summary
    except BaseException as error:
        # Ctrl-C too, so the run's summary says what stopped it.
        summary = failure(error)
        raise
    finally:
        api.call("POST", f"/api/runs/{segment(run_id)}/end", {"summary": summary})
    outcome = QueueOutcome(
        summary, list(queue.started), queue.undecided(), queue.missed()
    )
    logger.info(
        "queue.run.end run_id=%s started=%s undecided=%s missed=%s duration_ms=%.1f",
        run_id,
        len(outcome.started),
        len(outcome.undecided),
        len(outcome.missed),
        (time.perf_counter() - start) * 1000,
    )
    return outcome
