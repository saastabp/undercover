"""Stub models and API helpers shared by the agent's tests. No test calls a model."""

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from backend.main import app


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


def scripted(*turns):
    """Script a model: each turn is a (tool, args) call, or the final reply."""
    messages = []
    for number, turn in enumerate(turns):
        if isinstance(turn, str):
            messages.append(AIMessage(content=turn))
        else:
            name, args = turn
            call = {"name": name, "args": args, "id": f"call-{number}"}
            messages.append(AIMessage(content="", tool_calls=[call]))
    return StubModel(messages=iter(messages))


def failing():
    """A model that reads the claim, then fails as an unavailable provider would."""

    def replies():
        yield AIMessage(
            content="", tool_calls=[{"name": "get_claim", "args": {}, "id": "1"}]
        )
        raise RuntimeError("The model is unavailable")

    return StubModel(messages=replies())


def api(method, path, body=None):
    """Call the backend in-process and return the response's JSON."""
    with TestClient(app) as client:
        return client.request(method, path, json=body).json()


def steps(claim_id):
    """The steps recorded on a claim."""
    return api("GET", f"/api/claims/{claim_id}/steps")
