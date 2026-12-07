"""Stub models, builders and API helpers shared by the agent's tests.

No test calls a model.
"""

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from backend.main import app

# The claims seeded from data/, every one waiting when a test starts.
SEEDED_CLAIMS = 25
REASON = "The flight was canceled for a crew problem, and every cost has a receipt."
REFER = {
    "decision": "refer",
    "payout": 0,
    "reason": "The wording and the manual don't settle this claim.",
    "policy_section": "Claims manual 2. The three decisions",
}
FAILED = "The run failed with RuntimeError: The model is unavailable"
FAILED_ONCE = f"{FAILED}. It is back in the queue for one more try"
FAILED_TWICE = f"{FAILED}. It has failed twice, so it is left for a handler"


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


def scripted(*turns):
    """Script a model: each turn is a (tool, args) call, a list of calls made at
    once, or the final reply."""
    messages = []
    for number, turn in enumerate(turns):
        if isinstance(turn, str):
            messages.append(AIMessage(content=turn))
        else:
            calls = turn if isinstance(turn, list) else [turn]
            tool_calls = [
                {"name": name, "args": args, "id": f"call-{number}-{index}"}
                for index, (name, args) in enumerate(calls)
            ]
            messages.append(AIMessage(content="", tool_calls=tool_calls))
    return StubModel(messages=iter(messages))


def failing(error=None):
    """A model that reads the claim, then fails as an unavailable provider would,
    or with the error given, such as a Ctrl-C."""

    def replies():
        yield AIMessage(
            content="", tool_calls=[{"name": "get_claim", "args": {}, "id": "1"}]
        )
        raise error or RuntimeError("The model is unavailable")

    return StubModel(messages=replies())


def decision(verdict, payout):
    """A call to record_decision, with a reason and a section."""
    return (
        "record_decision",
        {
            "decision": verdict,
            "payout": payout,
            "reason": REASON,
            "policy_section": "3. Trip Delay",
        },
    )


def referring():
    """A claim agent that refers its claim."""
    return scripted(("record_decision", REFER), "Referred.")


def agents(tries=None):
    """Give each claim a claim agent per try: from ``tries``, else one that refers."""
    queued = {claim_id: iter(models) for claim_id, models in (tries or {}).items()}

    def claim_llm(claim_id):
        if claim_id in queued:
            return next(queued[claim_id])
        return referring()

    return claim_llm


def api(method, path, body=None):
    """Call the backend in-process and return the response's JSON."""
    with TestClient(app) as client:
        return client.request(method, path, json=body).json()


def steps(claim_id):
    """The steps recorded on a claim."""
    return api("GET", f"/api/claims/{claim_id}/steps")


def status(claim_id):
    """A claim's status."""
    return api("GET", f"/api/claims/{claim_id}")["status"]


def waiting():
    """The IDs of the waiting claims, oldest first."""
    claims = api("GET", "/api/claims")
    return [claim["claim_id"] for claim in claims if claim["status"] == "waiting"]
