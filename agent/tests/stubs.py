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


def api(method, path, body=None):
    """Call the backend in-process and return the response's JSON."""
    with TestClient(app) as client:
        return client.request(method, path, json=body).json()


def steps(claim_id):
    """The steps recorded on a claim."""
    return api("GET", f"/api/claims/{claim_id}/steps")
